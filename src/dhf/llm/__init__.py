"""Cached, budget-guarded provider interface. Reserve worst-case cost before calling."""

import contextlib
import hashlib
import json
import re
import sys
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import yaml

from dhf.config import setting
from dhf.models import output_model, strict_output_schema


@contextlib.contextmanager
def exclusive(path: Path) -> Iterator[None]:
    """Exclusive inter-process lock on `path` for the whole block (ledger and cache):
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


class BudgetExceeded(ValueError):
    pass


class LLM:
    def __init__(
        self,
        provider: str = "mock",
        root: Path | None = None,
        adapter: Adapter | None = None,
        run_cap: float | None = None,
        build_cap: float | None = None,
        total_cap: float | None = None,
        github_token: str | None = None,
    ) -> None:
        self.provider = provider
        self.github_token = github_token  # the signed-in person's; None uses this machine's
        defaults = {
            "mock": "mock-v2",
            "openai": "gpt-4.1-mini",
            "anthropic": "claude-haiku-5-5",
            "copilot": "fusion:standard",
        }
        self.model = setting(f"DHF_MODEL_{provider.upper()}", defaults.get(provider, ""))
        root = root or Path(setting("DHF_CACHE_ROOT", "out"))
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.cache = root / "cache"
        self.cache.mkdir(exist_ok=True)
        self.run_cap = float(setting("DHF_MAX_USD_PER_RUN", "0.25")) if run_cap is None else run_cap
        self.build_cap = (
            float(setting("DHF_BUILD_BUDGET_USD", "1.50")) if build_cap is None else build_cap
        )
        owner_cap = {"openai": 4.00, "anthropic": 2.50, "mock": 2.50}.get(provider, 2.50)
        self.total_cap = (
            float(setting("DHF_PROVIDER_BUDGET_USD", str(owner_cap)))
            if total_cap is None
            else total_cap
        )
        self.hard_cap = min(
            owner_cap,
            float(
                setting(
                    "DHF_HARD_CAP_USD_" + provider.upper(),
                    setting("DHF_HARD_CAP_USD", str(owner_cap)),
                )
            ),
        )
        # A recorded clearance reference unlocks company evidence for the cleared Copilot
        # account only; personal model APIs never receive it.
        self.real_data_approval = (
            setting("DHF_REAL_DATA_APPROVAL").strip() if provider == "copilot" else ""
        )
        self.cleared_account = ""
        self.run_spend = 0.0
        self.hits = 0
        self.calls = 0
        self.last_model: str | None = None
        if adapter is None:
            if provider == "mock":
                from dhf.llm.adapters.mock import MockAdapter

                adapter = MockAdapter()
            elif provider == "anthropic":
                from dhf.llm.adapters.anthropic import AnthropicAdapter

                adapter = AnthropicAdapter()
            elif provider == "openai":
                from dhf.llm.adapters.openai import OpenAIAdapter

                adapter = OpenAIAdapter()
            elif provider == "copilot":
                from dhf.llm.adapters.copilot import CopilotAdapter

                adapter = CopilotAdapter(github_token)
            else:
                raise ValueError("Unknown provider")
        self.adapter = adapter

    def require_evidence_access(self, artifacts: list[dict]) -> None:
        if self.provider == "mock" or all(
            artifact.get("attributes", {}).get("synthetic") is True for artifact in artifacts
        ):
            return
        if not self.real_data_approval:
            raise ValueError("External APIs require exclusively synthetic evidence")
        if self.cleared_account:
            return
        from dhf.llm.adapters.copilot import destination_fingerprint

        recorded = setting("DHF_REAL_DATA_DESTINATION_SHA256").lower()
        account = destination_fingerprint(self.github_token)
        if account not in [value.strip() for value in recorded.split(",")]:
            raise ValueError("Copilot account does not match the recorded company-data approval")
        self.cleared_account = account

    def model_for(self, tier: str = "default") -> str:
        if tier not in ("default", "analytical"):
            raise ValueError("Unknown model tier")
        model = self.model
        if tier == "analytical":
            model = setting(
                "DHF_MODEL_" + self.provider.upper() + "_ANALYTICAL",
                {"openai": "gpt-5.4-mini", "copilot": "fusion:high"}.get(self.provider, self.model),
            )
        if self.provider == "openai" and "nano" in model:
            raise ValueError("Nano models are disabled by the review policy")
        return model

    def completion_limit(self, model: str, visible_limit: int) -> int:
        allowance = (
            int(setting("DHF_OPENAI_REASONING_TOKENS", "4000"))
            if self.provider == "openai" and model.startswith("gpt-5")
            else 0
        )
        if allowance < 0 or visible_limit <= 0:
            raise ValueError("Invalid completion token budget")
        return visible_limit + allowance

    def prices(self, model: str) -> tuple[float, float]:
        if self.provider == "mock":
            return 0.0, 0.0
        # Prices are per model; the provider-wide legacy keys price only its default model.
        prefix = "DHF_" + self.provider.upper() + "_"
        defaults = (
            yaml.safe_load(Path("specs/llm/prices.yaml").read_text(encoding="utf-8"))
            .get(self.provider, {})
            .get(model, {})
        )
        key = prefix + re.sub(r"[^A-Za-z0-9]", "_", model).upper()
        legacy = model == {"openai": "gpt-4.1-mini", "anthropic": "claude-haiku-5-5"}.get(
            self.provider
        )
        values = [
            setting(
                key + "_" + direction + "_PER_MILLION",
                setting(prefix + direction + "_PER_MILLION", str(defaults.get(field, "")))
                if legacy
                else str(defaults.get(field, "")),
            )
            for direction, field in (("INPUT", "input"), ("OUTPUT", "output"))
        ]
        try:
            input_price, output_price = map(float, values)
        except ValueError:
            raise ValueError("Positive finite model-specific prices required") from None
        if not (0 < input_price < float("inf") and 0 < output_price < float("inf")):
            raise ValueError("Positive finite model-specific prices required")
        return input_price, output_price

    def budget_status(self) -> dict:
        """Read cumulative headroom without credentials or provider payloads."""
        path = self.root / "ledger.json"
        ledger = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if self.provider == "copilot":
            entry = ledger.get(self.credit_month(), {})
            cap = self.copilot_cap()
            actual = entry.get("actual_credits", 0.0)
            reserved = entry.get("reserved_credits", 0.0)
            return {
                "provider": self.provider,
                "actual_credits": actual,
                "reserved_credits": reserved,
                "hard_cap_credits": cap,
                "remaining_credits": max(0.0, cap - actual - reserved),
            }
        entry = ledger.get(self.provider, {})
        actual = entry.get("actual_usd", 0.0)
        reserved = entry.get("reserved_usd", 0.0)
        return {
            "provider": self.provider,
            "actual_usd": actual,
            "reserved_usd": reserved,
            "hard_cap_usd": self.hard_cap,
            "remaining_usd": max(0.0, self.hard_cap - actual - reserved),
        }

    def copilot_cap(self) -> float:
        """Monthly local cap; never above one Copilot Business seat's 1,900 credits."""
        value = float(setting("DHF_COPILOT_CREDIT_CAP", "500"))
        if value <= 0:
            raise ValueError("Copilot credit cap must be positive")
        return min(value, 1900.0)

    @staticmethod
    def credit_month() -> str:
        """Included credits reset monthly, so the ledger does too."""
        return "copilot:" + datetime.now(UTC).strftime("%Y-%m")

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
                    "reasoning_effort": setting("DHF_OPENAI_REASONING_EFFORT", "low")
                    if self.provider == "openai" and model.startswith("gpt-5")
                    else None,
                    "completion_limit": completion_limit,
                    "output_schema": output_schema,
                    "schema": schema,
                    "pack": pack,
                    **(
                        {
                            "real_data_approval": self.real_data_approval,
                            "real_data_destination": setting("DHF_REAL_DATA_DESTINATION_SHA256"),
                        }
                        if self.real_data_approval
                        else {}
                    ),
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
        self.require_evidence_access(pack.get("evidence", []))
        schema = strict_output_schema(output_schema)
        response_model = output_model(output_schema)
        model = self.model_for(model_tier)
        completion_limit = self.completion_limit(model, max_output_tokens)
        key = self.request_key(
            prompt_id,
            version,
            prompt,
            pack,
            schema,
            model,
            model_tier,
            completion_limit,
            output_schema,
        )
        cached = self.cache / f"{self.provider}-{key}.json"
        lock = self.root / "ledger.lock"
        with exclusive(lock):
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
            # UTF-8 bytes bound input tokens conservatively; reserve all output tokens.
            input_tokens = len((prompt + canonical(pack) + canonical(schema)).encode()) + 512
            if self.provider == "copilot":
                # Once company evidence is cleared, every request re-checks the account:
                # facts-only packs carry company data without any evidence item.
                return self._generate_copilot(
                    model,
                    prompt,
                    pack,
                    schema,
                    completion_limit,
                    cached,
                    input_tokens,
                    response_model,
                    self.cleared_account or None,
                )
            if self.provider != "mock" and input_tokens > 100_000:
                raise ValueError("Input exceeds configured small-prompt pricing tier")
            in_price, out_price = self.prices(model)
            cost = (
                0
                if self.provider == "mock"
                else (input_tokens * in_price + completion_limit * out_price) / 1e6
            )
            ledger_path = self.root / "ledger.json"
            ledger = (
                json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else {}
            )
            entry = ledger.get(self.provider, {})
            outstanding = entry.get("reserved_usd", 0.0)
            actual = entry.get("actual_usd", 0.0)
            spent = outstanding + actual
            if self.run_spend + cost > self.run_cap or spent + cost > min(
                self.build_cap, self.total_cap, self.hard_cap
            ):
                raise BudgetExceeded("LLM budget cap reached")
            self.run_spend += cost
            ledger[self.provider] = {
                **entry,
                "reserved_usd": outstanding + cost,
                "actual_usd": actual,
                "calls": ledger.get(self.provider, {}).get("calls", 0) + 1,
            }
            temp = ledger_path.with_suffix(".tmp")
            temp.write_text(canonical(ledger), encoding="utf-8", newline="\n")
            temp.replace(ledger_path)
            self.calls += 1
            # Failed calls retain the reservation: fail safe rather than overspend.
            raw = (
                self.adapter.complete(model, prompt, pack, completion_limit)
                if output_schema == "claims.v1"
                else self.adapter.complete(model, prompt, pack, completion_limit, schema=schema)
            )
            if not isinstance(raw, dict):
                from dhf.llm.errors import DraftingUnavailable

                raise DraftingUnavailable("invalid_schema", self.provider)
            usage = raw.pop("_usage", None)
            result = response_model.model_validate(raw)
            if usage is not None:
                if any(
                    not isinstance(usage.get(k), int) or usage[k] < 0
                    for k in ("input_tokens", "output_tokens")
                ):
                    raise ValueError("Invalid provider usage")
                billed = (
                    usage["input_tokens"] * in_price + usage["output_tokens"] * out_price
                ) / 1e6
                entry = ledger[self.provider]
                entry["reserved_usd"] -= cost
                entry["actual_usd"] += billed
                entry["input_tokens"] = entry.get("input_tokens", 0) + usage["input_tokens"]
                entry["output_tokens"] = entry.get("output_tokens", 0) + usage["output_tokens"]
                self.run_spend += billed - cost
                temp.write_text(canonical(ledger), encoding="utf-8", newline="\n")
                temp.replace(ledger_path)
            cached.write_text(result.model_dump_json(), encoding="utf-8", newline="\n")
            return result.model_dump(mode="json")

    def _generate_copilot(
        self,
        model: str,
        prompt: str,
        pack: dict,
        schema: dict,
        completion_limit: int,
        cached: Path,
        input_tokens: int,
        response_model: type,
        account: str | None,
    ) -> dict:
        """Reserve estimated credits, then settle what Copilot reports as billed."""
        rate = float(setting("DHF_COPILOT_CREDITS_PER_1K", "2"))
        run_cap = float(setting("DHF_COPILOT_CREDITS_PER_RUN", "200"))
        if rate <= 0 or run_cap < 0:
            raise ValueError("Copilot credit rate must be positive and run cap nonnegative")
        reserve = (input_tokens + completion_limit) * rate / 1000
        path = self.root / "ledger.json"
        ledger = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        month = self.credit_month()
        entry = ledger.setdefault(month, {})
        actual = entry.get("actual_credits", 0.0)
        outstanding = entry.get("reserved_credits", 0.0)
        if (
            self.run_spend + reserve > run_cap
            or actual + outstanding + reserve > self.copilot_cap()
        ):
            raise BudgetExceeded("Copilot credit cap reached")
        entry.update(
            actual_credits=actual,
            reserved_credits=outstanding + reserve,
            calls=entry.get("calls", 0) + 1,
        )
        temp = path.with_suffix(".tmp")

        def save() -> None:
            temp.write_text(canonical(ledger), encoding="utf-8", newline="\n")
            temp.replace(path)

        save()
        self.run_spend += reserve
        self.calls += 1
        # Failed calls retain the reservation: fail safe rather than overspend.
        raw = self.adapter.complete(model, prompt, pack, completion_limit, schema, account)
        usage = raw.pop("_usage")
        credits = raw.pop("_credits")
        self.last_model = raw.pop("_model")
        if credits is not None:
            entry["reserved_credits"] -= reserve
            entry["actual_credits"] += credits
            for field in ("input_tokens", "output_tokens"):
                entry[field] = entry.get(field, 0) + usage[field]
            self.run_spend += credits - reserve
            save()
        result = response_model.model_validate(raw).model_dump(mode="json")
        cached.write_text(
            canonical({"response": result, "model": self.last_model}),
            encoding="utf-8",
            newline="\n",
        )
        return result
