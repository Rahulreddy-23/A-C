"""GitHub Copilot SDK transport: one tool-less session per request."""

import asyncio
import hashlib
import json
import os
import tempfile
from collections.abc import Awaitable, Callable
from typing import Any

from copilot import CopilotClient, RuntimeConnection
from copilot.session_events import AssistantUsageData

from dhf.config import setting
from dhf.llm.errors import DraftingUnavailable, provider_error
from dhf.models import strict_claims_schema


def _with_client(work: Callable[[CopilotClient], Awaitable[Any]]) -> Any:
    """Run `work` on a client with nothing switched on and nothing kept afterwards.

    mode="empty" gives no tools, custom instructions, environment context or stored
    history; the session folder is temporary.
    """
    os.environ.setdefault("COPILOT_TELEMETRY_DISABLED", "true")
    token = setting("COPILOT_GITHUB_TOKEN")

    async def run() -> Any:
        # ignore_cleanup_errors: Windows can keep the runtime's files locked briefly.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
            async with CopilotClient(
                mode="empty",
                runtime=RuntimeConnection.for_default(base_directory=home),
                github={"token": token} if token else None,
            ) as client:
                return await work(client)

    return asyncio.run(run())


async def _fingerprint(client: CopilotClient) -> str:
    status = await client.get_auth_status()
    if not status.is_authenticated or not status.login:
        raise ValueError("Sign in to GitHub Copilot first (gh auth login)")
    return hashlib.sha256(f"copilot\0{status.host}\0{status.login}".encode()).hexdigest()


def destination_fingerprint() -> str:
    """Identify the signed-in GitHub account without naming it."""
    try:
        return _with_client(_fingerprint)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Could not reach GitHub Copilot ({type(exc).__name__})") from None


class CopilotAdapter:
    def complete(
        self,
        model: str,
        prompt: str,
        pack: dict,
        limit: int,
        schema: dict | None = None,
        account: str | None = None,
    ) -> dict:
        """`account`: required sign-in fingerprint, checked on the client that sends.

        The SDK has no temperature or output-limit setting, so `limit` only sizes the
        credit reservation made by the caller.
        """
        usage: list[AssistantUsageData] = []

        async def work(client: CopilotClient) -> str | None:
            if account and await _fingerprint(client) != account:
                raise DraftingUnavailable("account_not_cleared", "copilot")
            async with await client.create_session(
                model=None if model == "auto" else model,
                system_message={"mode": "replace", "content": prompt},
                tools={"available_tools": []},
                github={"telemetry_enabled": False},
            ) as session:
                session.on(
                    lambda event: (
                        usage.append(event.data)
                        if isinstance(event.data, AssistantUsageData)
                        else None
                    )
                )
                reply = await session.send_and_wait(
                    json.dumps(pack),
                    response_schema=schema or strict_claims_schema(),
                    timeout=float(setting("DHF_COPILOT_TIMEOUT_S", "180")),
                )
                return reply.data.content if reply else None

        try:
            content = _with_client(work)
        except DraftingUnavailable:
            raise
        except TimeoutError:
            raise DraftingUnavailable("timeout", "copilot") from None
        except Exception as exc:
            raise provider_error(exc, "copilot") from None
        if any(call.finish_reason == "length" for call in usage):
            raise DraftingUnavailable("truncated", "copilot")
        if not content:
            raise DraftingUnavailable("empty_output", "copilot")
        try:
            output = json.loads(content)
        except ValueError:
            raise DraftingUnavailable("unparseable", "copilot") from None
        if not isinstance(output, dict):
            raise DraftingUnavailable("invalid_schema", "copilot")
        # Credits stay unknown (and stay reserved) unless every model call reported them.
        billed = usage and all(call.copilot_usage for call in usage)
        output["_credits"] = (
            sum(call.copilot_usage.total_nano_aiu for call in usage) / 1e9 if billed else None
        )
        output["_usage"] = {
            "input_tokens": sum(call.input_tokens or 0 for call in usage),
            "output_tokens": sum(call.output_tokens or 0 for call in usage),
        }
        output["_model"] = usage[-1].model if usage else model
        return output
