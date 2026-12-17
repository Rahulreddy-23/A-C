"""Offline contract tests for the GitHub Copilot SDK transport."""

import json
from types import SimpleNamespace

import pytest
from copilot.session_events import AssistantUsageData

from dhf.llm import LLM
from dhf.llm.adapters import copilot
from dhf.llm.errors import DraftingUnavailable

PACK = {
    "facts": {"passed": 39},
    "evidence": [{"id": "SRS-021", "body": "Occlusion", "attributes": {"synthetic": True}}],
    "max_claims": 2,
}


def fake_client(
    monkeypatch, content='{"claims": []}', nano: float | None = 3_000_000.0, login="pump-dev"
):
    """Stand in for the SDK client; returns what each session was asked to do."""
    seen: dict = {"sessions": [], "sent": []}

    class Session:
        def on(self, handler):
            self.handler = handler

        async def send_and_wait(self, prompt, **options):
            seen["sent"].append((prompt, options))
            usage = AssistantUsageData(model="gpt-test", input_tokens=150, output_tokens=40)
            usage.copilot_usage = SimpleNamespace(total_nano_aiu=nano) if nano else None
            self.handler(SimpleNamespace(data=usage))
            return SimpleNamespace(data=SimpleNamespace(content=content))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

    class Client:
        def __init__(self, **options):
            seen["client"] = options

        async def get_auth_status(self):
            return SimpleNamespace(is_authenticated=True, host="https://github.com", login=login)

        async def create_session(self, **options):
            seen["sessions"].append(options)
            return Session()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

    monkeypatch.setattr(copilot, "CopilotClient", Client)
    return seen


def test_request_is_tool_less_and_counts_reported_credits(tmp_path, monkeypatch):
    seen = fake_client(monkeypatch)
    llm = LLM("copilot", tmp_path)
    assert llm.generate("test", 1, "Write claims", PACK, 100) == {"claims": []}
    assert seen["client"]["mode"] == "empty"
    session = seen["sessions"][0]
    assert session["tools"] == {"available_tools": []}
    assert session["system_message"] == {"mode": "replace", "content": "Write claims"}
    assert session["model"] == "fusion"  # Copilot picks the model
    assert json.loads(seen["sent"][0][0]) == PACK
    assert llm.last_model == "gpt-test (fusion:standard)"
    assert llm.generate("test", 1, "Write claims", PACK, 100) == {"claims": []}
    assert (llm.calls, llm.hits, llm.last_model) == (1, 1, "gpt-test (fusion:standard)")
    assert llm.run_spend == pytest.approx(0.003)
    assert not (tmp_path / "ledger.json").exists()


@pytest.mark.parametrize(("content", "reason"), [("", "empty_output"), ("{", "unparseable")])
def test_bad_replies_fail_with_a_named_reason(tmp_path, monkeypatch, content, reason):
    fake_client(monkeypatch, content=content)
    llm = LLM("copilot", tmp_path)
    with pytest.raises(DraftingUnavailable) as error:
        llm.generate("test", 1, "Write claims", PACK, 100)
    assert error.value.details["reason"] == reason


def test_company_evidence_needs_no_extra_settings(tmp_path, monkeypatch):
    seen = fake_client(monkeypatch)
    pack = {**PACK, "evidence": [{"id": "SRS-021", "body": "Occlusion", "attributes": {}}]}
    assert LLM("copilot", tmp_path).generate("test", 1, "Write claims", pack, 100)
    assert seen["sent"]


def test_copilot_login_names_the_signed_in_account(monkeypatch):
    fake_client(monkeypatch)
    assert copilot.copilot_login("user-token") == "pump-dev"


def test_fusion_levels_follow_the_section_tier_and_fall_back(tmp_path, monkeypatch):
    seen = fake_client(monkeypatch)
    llm = LLM("copilot", tmp_path)
    llm.generate("test", 1, "Easy", PACK, 100)
    llm.generate("test", 1, "Hard", PACK, 100, model_tier="analytical")
    levels = [s["github"]["capi"]["fusion_tier"] for s in seen["sessions"]]
    assert levels == ["standard", "high"]
    assert [s["model"] for s in seen["sessions"]] == ["fusion", "fusion"]
    assert llm.last_model == "gpt-test (fusion:high)"

    create = copilot.CopilotClient.create_session

    async def plan_without_high(self, **options):
        if options["github"]["capi"]["fusion_tier"] == "high":
            raise RuntimeError('Auto preference "hydrafusion" is disabled')
        return await create(self, **options)

    monkeypatch.setattr(copilot.CopilotClient, "create_session", plan_without_high)
    llm.generate("test", 1, "Hard too", PACK, 100, model_tier="analytical")
    assert llm.last_model == "gpt-test (fusion:standard)"


def test_signed_in_token_is_the_only_identity(monkeypatch):
    seen = fake_client(monkeypatch)
    copilot.CopilotAdapter("user-token").complete("auto", "p", PACK, 100)
    assert seen["client"]["github"] == {"token": "user-token", "use_logged_in_user": False}


def test_a_section_answered_by_several_fusion_models_still_drafts(tmp_path, monkeypatch):
    import dhf.generate as generate
    from dhf.generate import expand_sections, generate_section, load_spec
    from dhf.ingest.fixtures import ingest_fixtures

    graph = ingest_fixtures()
    section = next(s for s in expand_sections(load_spec("sstr"), graph) if s["mode"] == "ai")
    real = generate.prepare_ai

    def two_chunks(section, pack):
        prompt, chunks, reduction = real(section, pack)
        return prompt, [chunks[0], {**chunks[0], "max_claims": 1}], reduction

    models = iter(["model-a", "model-b"])

    class Fusion:
        def complete(self, *args, **kwargs):
            usage = {"input_tokens": 1, "output_tokens": 1}
            return {"claims": [], "_credits": 0.0, "_usage": usage, "_model": next(models)}

    monkeypatch.setattr(generate, "prepare_ai", two_chunks)
    result = generate_section(
        section, graph, {"release": "1.1"}, LLM("copilot", tmp_path, Fusion())
    )
    assert result["status"] != "ai_unavailable"
    assert result["model"]["name"] == "model-a + model-b"


def test_models_lists_auto_tiers_then_allowed_models() -> None:
    import asyncio

    status = SimpleNamespace(enabled=False, message="Not in this plan.")
    tiers = [
        SimpleNamespace(
            fusion_tier="standard",
            display_name="Standard",
            description="Everyday",
            status=SimpleNamespace(enabled=True, message=None),
        ),
        SimpleNamespace(
            fusion_tier="high", display_name="High", description="Deeper", status=status
        ),
        SimpleNamespace(fusion_tier=None, display_name="Other", description="", status=status),
    ]
    policy = SimpleNamespace(state=SimpleNamespace(value="enabled"), terms=None)
    models = [
        SimpleNamespace(id="model-a", name="Model A", utility=False, policy=policy),
        SimpleNamespace(id="helper", name="Helper", utility=True, policy=policy),
        SimpleNamespace(
            id="model-b",
            name="Model B",
            utility=None,
            policy=SimpleNamespace(state=SimpleNamespace(value="disabled"), terms="Ask"),
        ),
    ]

    async def listing(request, timeout=None):
        return SimpleNamespace(auto=SimpleNamespace(tiers=tiers), models=models)

    client = SimpleNamespace(rpc=SimpleNamespace(models=SimpleNamespace(list=listing)))
    assert asyncio.run(copilot._models(client)) == [
        {"id": "fusion:standard", "name": "Auto · Standard", "enabled": True, "note": "Everyday"},
        {"id": "fusion:high", "name": "Auto · High", "enabled": False, "note": "Not in this plan."},
        {"id": "model-a", "name": "Model A", "enabled": True, "note": ""},
        {"id": "model-b", "name": "Model B", "enabled": False, "note": "Ask"},
    ]


def test_a_chosen_model_is_used_for_every_tier(tmp_path) -> None:
    assert LLM("mock", root=tmp_path, model="model-a").model_for("analytical") == "model-a"
    assert LLM("copilot", root=tmp_path, adapter=object()).model_for("analytical") == (
        "fusion:high"
    )
