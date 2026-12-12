"""Offline contract tests for the GitHub Copilot SDK transport."""

import json
from types import SimpleNamespace

import pytest
from copilot.session_events import AssistantUsageData

from dhf.llm import LLM, BudgetExceeded
from dhf.llm.adapters import copilot
from dhf.llm.errors import DraftingUnavailable

PACK = {
    "facts": {"passed": 39},
    "evidence": [{"id": "SRS-021", "body": "Occlusion", "attributes": {"synthetic": True}}],
    "max_claims": 2,
}


def fake_client(
    monkeypatch, content='{"claims": []}', nano: float | None = 3_000_000.0, login="cleared"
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


def test_request_is_tool_less_and_settles_reported_credits(tmp_path, monkeypatch):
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
    status = llm.budget_status()
    assert status["actual_credits"] == pytest.approx(0.003)
    assert status["reserved_credits"] == pytest.approx(0)
    assert llm.run_spend == pytest.approx(0.003)
    assert LLM.credit_month() in json.loads((tmp_path / "ledger.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(("content", "reason"), [("", "empty_output"), ("{", "unparseable")])
def test_bad_replies_keep_the_reservation(tmp_path, monkeypatch, content, reason):
    fake_client(monkeypatch, content=content)
    llm = LLM("copilot", tmp_path)
    with pytest.raises(DraftingUnavailable) as error:
        llm.generate("test", 1, "Write claims", PACK, 100)
    assert error.value.details["reason"] == reason
    assert llm.budget_status()["reserved_credits"] > 0


def test_unreported_credits_stay_reserved(tmp_path, monkeypatch):
    fake_client(monkeypatch, nano=None)
    llm = LLM("copilot", tmp_path)
    llm.generate("test", 1, "Write claims", PACK, 100)
    status = llm.budget_status()
    assert status["actual_credits"] == 0
    assert status["reserved_credits"] > 0


def test_credit_cap_stops_before_sending_and_cannot_exceed_one_seat(tmp_path, monkeypatch):
    seen = fake_client(monkeypatch)
    monkeypatch.setenv("DHF_COPILOT_CREDIT_CAP", "0.001")
    with pytest.raises(BudgetExceeded):
        LLM("copilot", tmp_path).generate("test", 1, "Write claims", PACK, 100)
    assert not seen["sent"]
    monkeypatch.setenv("DHF_COPILOT_CREDIT_CAP", "99999")
    assert LLM("copilot", tmp_path).budget_status()["hard_cap_credits"] == 1900


def test_adapter_refuses_an_uncleared_account_before_sending(monkeypatch):
    seen = fake_client(monkeypatch, login="someone-else")
    with pytest.raises(DraftingUnavailable) as error:
        copilot.CopilotAdapter().complete("auto", "p", PACK, 100, account="0" * 64)
    assert error.value.details["reason"] == "account_not_cleared"
    assert not seen["sessions"] and not seen["sent"]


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
