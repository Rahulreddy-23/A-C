"""GitHub Copilot SDK transport: one tool-less session per request."""

import asyncio
import json
import os
import re
import tempfile
from collections.abc import Awaitable, Callable
from typing import Any

from copilot import CopilotClient, RuntimeConnection
from copilot.session_events import AssistantUsageData

from dhf.config import setting
from dhf.llm.errors import DraftingUnavailable, provider_error
from dhf.models import strict_claims_schema


def _with_client(work: Callable[[CopilotClient], Awaitable[Any]], token: str | None = None) -> Any:
    """Run `work` on a client with nothing switched on and nothing kept afterwards.

    mode="empty" gives no tools, custom instructions, environment context or stored
    history; the session folder is temporary.
    """
    os.environ.setdefault("COPILOT_TELEMETRY_DISABLED", "true")
    token = token or setting("COPILOT_GITHUB_TOKEN")

    async def run() -> Any:
        # ignore_cleanup_errors: Windows can keep the runtime's files locked briefly.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
            async with CopilotClient(
                mode="empty",
                runtime=RuntimeConnection.for_default(base_directory=home),
                # A given token is the only identity: never fall back to this machine's.
                github={"token": token, "use_logged_in_user": False} if token else None,
            ) as client:
                return await work(client)

    return asyncio.run(run())


async def _login(client: CopilotClient) -> str:
    status = await client.get_auth_status()
    if not status.is_authenticated or not status.login:
        raise ValueError("Sign in to GitHub Copilot first (gh auth login)")
    return status.login


def copilot_login(token: str | None = None) -> str:
    """The GitHub account Copilot signs in as with this token."""
    try:
        return _with_client(_login, token)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Could not reach GitHub Copilot ({type(exc).__name__})") from None


async def _allowance(client: CopilotClient) -> dict:
    from copilot.rpc import AccountGetQuotaRequest

    # The account the client signed in with; experimental in the SDK, so callers treat a
    # failure as "unknown", never as zero.
    result = await client.rpc.account.get_quota(AccountGetQuotaRequest(), timeout=30)
    snapshots = {}
    for name, snap in result.quota_snapshots.items():
        snapshots[name] = {
            "included": snap.entitlement_requests,
            "used": snap.used_requests,
            "remaining_percent": snap.remaining_percentage,
            "unlimited": snap.is_unlimited_entitlement,
            "overage": snap.overage,
            "reset": snap.reset_date,
        }
    return snapshots


def copilot_allowance(token: str | None = None) -> dict:
    """GitHub's own count of this account's Copilot requests this month. Spends none."""
    try:
        return _with_client(_allowance, token)
    except Exception as exc:
        raise ValueError(f"Could not read the Copilot allowance ({type(exc).__name__})") from None


async def _models(client: CopilotClient) -> list[dict]:
    from copilot.rpc import ModelsListRequest

    listed = await client.rpc.models.list(ModelsListRequest(), timeout=30)
    # Auto tiers first: Copilot picks and combines models at that level ("fusion:<tier>").
    tiers = [
        {
            "id": f"fusion:{tier.fusion_tier}",
            "name": f"Auto · {tier.display_name}",
            "enabled": tier.status.enabled,
            "note": tier.status.message or tier.description,
        }
        for tier in (listed.auto.tiers if listed.auto else [])
        if tier.fusion_tier
    ]
    models = [
        {
            "id": model.id,
            "name": model.name,
            "enabled": not model.policy or model.policy.state.value != "disabled",
            "note": model.policy.terms if model.policy and model.policy.terms else "",
        }
        for model in listed.models
        if not model.utility
    ]
    return tiers + models


def copilot_models(token: str | None = None) -> list[dict]:
    """The models and Auto tiers this account's Copilot plan offers. Spends none."""
    try:
        return _with_client(_models, token)
    except Exception as exc:
        raise ValueError(f"Could not list Copilot models ({type(exc).__name__})") from None


class CopilotAdapter:
    def __init__(self, github_token: str | None = None) -> None:
        self.github_token = github_token

    def complete(
        self,
        model: str,
        prompt: str,
        pack: dict,
        limit: int,
        schema: dict | None = None,
    ) -> dict:
        """The SDK has no temperature or output-limit setting, so `limit` is unused."""
        usage: list[AssistantUsageData] = []

        async def ask(client: CopilotClient, mode: str) -> str | None:
            # "fusion:<tier>" lets Copilot pick and combine models at that level.
            name, _, tier = mode.partition(":")
            github: dict = {"telemetry_enabled": False}
            if tier:
                github["capi"] = {"fusion_tier": tier}
            async with await client.create_session(
                model=None if name == "auto" else name,
                system_message={"mode": "replace", "content": prompt},
                tools={"available_tools": []},
                github=github,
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

        used = model

        async def work(client: CopilotClient) -> str | None:
            nonlocal used
            try:
                return await ask(client, used)
            except Exception as exc:
                # Some plans lack the higher Fusion levels; standard is the floor.
                refused = re.search(r"disabled|unavailable|not available", str(exc))
                if usage or not refused or used not in ("fusion:high", "fusion:max"):
                    raise
                used = "fusion:standard"
                return await ask(client, used)

        try:
            content = _with_client(work, self.github_token)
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
        # Credits stay unknown unless every model call reported them.
        billed = usage and all(call.copilot_usage for call in usage)
        output["_credits"] = (
            sum(call.copilot_usage.total_nano_aiu for call in usage) / 1e9 if billed else None
        )
        output["_usage"] = {
            "input_tokens": sum(call.input_tokens or 0 for call in usage),
            "output_tokens": sum(call.output_tokens or 0 for call in usage),
        }
        answered = usage[-1].model if usage else "unknown"
        output["_model"] = f"{answered} ({used})"  # the manifest shows the level that really ran
        return output
