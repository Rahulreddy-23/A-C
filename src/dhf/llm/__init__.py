"""Cached provider interface: GitHub Copilot for AI, mock for offline runs and tests."""

import contextlib
import hashlib
import json
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Protocol

from dhf.config import setting
from dhf.models import output_model, strict_output_schema


@contextlib.contextmanager
def exclusive(path: Path) -> Iterator[None]:
    """Exclusive inter-process lock on `path` for the whole block (response cache):
    flock on macOS and Linux, a one-byte msvcrt lock on Windows."""
    with path.open("a+", encoding="utf-8", newline="\n") as handle:
        if sys.platform != "win32":
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX)
            yield
            return
        import msvcrt

        handle.seek(0)
        while True:
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:  # held by another process
                time.sleep(0.05)
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class Adapter(Protocol):
    def complete(
        self, model: str, prompt: str, pack: dict, limit: int, schema: dict | None = None
    ) -> dict: ...


class LLM:
    def __init__(
        self,
        provider: str = "mock",
        root: Path | None = None,
        adapter: Adapter | None = None,
        github_token: str | None = None,
        model: str | None = None,
    ) -> None:
        self.provider = provider
        self.github_token = github_token  # the signed-in person's; None uses this machine's
        defaults = {"mock": "mock-v2", "copilot": "fusion:standard"}
        # A model chosen in the workspace is used for every step; otherwise config decides.
        self.pinned = bool(model)
        self.model = model or setting(f"DHF_MODEL_{provider.upper()}", defaults.get(provider, ""))
        root = root or Path(setting("DHF_CACHE_ROOT", "out"))
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.cache = root / "cache"
        self.cache.mkdir(exist_ok=True)
        self.run_spend = 0.0  # Copilot credits this run, as GitHub reports them
        self.hits = 0
        self.calls = 0
        self.last_model: str | None = None
        if adapter is None:
            if provider == "mock":
                from dhf.llm.adapters.mock import MockAdapter

                adapter = MockAdapter()
            elif provider == "copilot":
                from dhf.llm.adapters.copilot import CopilotAdapter

                adapter = CopilotAdapter(github_token)
            else:
                raise ValueError("Unknown provider: use copilot or mock")
        self.adapter = adapter

    def model_for(self, tier: str = "default") -> str:
        if tier not in ("default", "analytical"):
            raise ValueError("Unknown model tier")
        if tier == "analytical" and not self.pinned:
            fallback = "fusion:high" if self.provider == "copilot" else self.model
            return setting("DHF_MODEL_" + self.provider.upper() + "_ANALYTICAL", fallback)
        return self.model

    def request_key(
        self,
        prompt_id: str,
        version: int,
        prompt: str,
        pack: dict,
        schema: dict,
        model: str,
        model_tier: str,
        completion_limit: int,
        output_schema: str,
    ) -> str:
        return hashlib.sha256(
            canonical(
                {
                    "prompt_id": prompt_id,
                    "version": version,
                    "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
                    "provider": self.provider,
                    "model": model,
                    "model_tier": model_tier,
                    "completion_limit": completion_limit,
                    "output_schema": output_schema,
                    "schema": schema,
                    "pack": pack,
                }
            ).encode()
        ).hexdigest()

    def generate(
        self,
        prompt_id: str,
        version: int,
        prompt: str,
        pack: dict,
        max_output_tokens: int = 4000,
        *,
        model_tier: str = "default",
        output_schema: str = "claims.v1",
    ) -> dict:
        if max_output_tokens <= 0:
            raise ValueError("Invalid completion token budget")
        schema = strict_output_schema(output_schema)
        response_model = output_model(output_schema)
        model = self.model_for(model_tier)
        key = self.request_key(
            prompt_id,
            version,
            prompt,
            pack,
            schema,
            model,
            model_tier,
            max_output_tokens,
            output_schema,
        )
        cached = self.cache / f"{self.provider}-{key}.json"
        with exclusive(self.root / "cache.lock"):
            if cached.exists():
                self.hits += 1
                saved = cached.read_text(encoding="utf-8")
                if self.provider == "copilot":
                    envelope = json.loads(saved)
                    self.last_model = envelope["model"]
                    return response_model.model_validate(envelope["response"]).model_dump(
                        mode="json"
                    )
                return response_model.model_validate_json(saved).model_dump(mode="json")
            self.calls += 1
            # Copilot always gets the schema; mock claims drafts take none.
            extra = (
                {"schema": schema}
                if self.provider == "copilot" or output_schema != "claims.v1"
                else {}
            )
            raw = self.adapter.complete(model, prompt, pack, max_output_tokens, **extra)
            if not isinstance(raw, dict):
                from dhf.llm.errors import DraftingUnavailable

                raise DraftingUnavailable("invalid_schema", self.provider)
            raw.pop("_usage", None)
            credits = raw.pop("_credits", None)
            if self.provider == "copilot":
                self.last_model = raw.pop("_model", None)
                self.run_spend += credits or 0.0
            parsed = response_model.model_validate(raw)
            result = parsed.model_dump(mode="json")
            saved = (
                canonical({"response": result, "model": self.last_model})
                if self.provider == "copilot"
                else parsed.model_dump_json()
            )
            cached.write_text(saved, encoding="utf-8", newline="\n")
            return result
