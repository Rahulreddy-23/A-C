"""Questions a person answers in the workspace, and answers as cited evidence (ADR-054)."""

import json

import pytest
from test_workspace import client_for, login

from dhf.ingest.fixtures import ingest_fixtures
from dhf.workspace import Workspace
from dhf.workspace.sources import ProjectInput, WorkspaceError

server = __import__("test_workspace").server
key = __import__("test_workspace").key


@pytest.fixture
def drafted(tmp_path, monkeypatch) -> Workspace:
    monkeypatch.setenv("DHF_CACHE_ROOT", str(tmp_path / "llm"))
    ws = Workspace(tmp_path / "w", "w", "owner", ["peer"])
    ws.save_details("owner", ProjectInput(name="Pump", release="1.1"))
    graph = ingest_fixtures()
    for item in graph["artifacts"]:
        item["attributes"]["synthetic"] = True
    monkeypatch.setattr(Workspace, "evidence_graph", lambda self, actor, doc: graph)
    ws.draft("owner", "sad", "mock")
    return ws


def ask(ws: Workspace, section: str, text: str = "Which limit applies?") -> None:
    """The model asked a question in this section (as claims.v2 returns it)."""
    path = ws.drafts_dir("sad") / "sad.manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for s in manifest["sections"]:
        if s["id"] == section:
            s["questions"] = [{"text": text, "about": [], "why": "No evidence", "options": []}]
    path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")


def ai_section(ws: Workspace) -> str:
    return next(s["id"] for s in ws.manifest("sad")["sections"] if s["mode"] == "ai")


def test_refresh_does_not_duplicate(drafted) -> None:
    ask(drafted, ai_section(drafted))
    first = drafted.questions("owner")["questions"]
    again = drafted.questions("owner")["questions"]
    assert [q["id"] for q in first] == [q["id"] for q in again]
    model = [q for q in again if q["origin"] == "ai"]
    assert len(model) == 1 and model[0]["status"] == "open"
    ask(drafted, ai_section(drafted), "A different question?")  # the old open one is obsolete
    texts = [q["text"] for q in drafted.questions("owner")["questions"] if q["origin"] == "ai"]
    assert texts == ["A different question?"]


def test_apply_redrafts_only_answered_section(drafted) -> None:
    section = ai_section(drafted)
    ask(drafted, section)
    asked = next(q for q in drafted.questions("owner")["questions"] if q["origin"] == "ai")
    before = (drafted.drafts_dir("sad") / "sad.md").read_text(encoding="utf-8")
    drafted.answer("peer", asked["id"], {"answer": "The 999 mL/h limit in PRD 4.2."})
    plan = drafted.apply_answers("owner", "sad")
    assert plan == {"authored": 0, "redraft": True}
    result = drafted.draft("owner", "sad", "mock")
    assert result["stale"] == [section] and result["version"] == 2
    after = (drafted.drafts_dir("sad") / "sad.md").read_text(encoding="utf-8")
    from dhf.impact import read_sections

    old, new = read_sections(before), read_sections(after)
    assert {s for s in new if new[s] != old[s]} == {section}
    assert "ANS-" in new[section]
    done = next(q for q in drafted.questions("owner")["questions"] if q["id"] == asked["id"])
    assert done["status"] == "applied" and done["applied_version"] == 2
    assert drafted.apply_answers("owner", "sad") == {"authored": 0, "redraft": False}


def test_answering_a_human_section_writes_it(drafted) -> None:
    human = next((s for s in drafted.manifest("sad")["sections"] if s["mode"] == "human"), None)
    if human is None:
        pytest.skip("the SAD template has no human section")
    q = next(q for q in drafted.questions("owner")["questions"] if q["rule"] == "Q01")
    drafted.answer("owner", q["id"], {"answer": "Approved by the design review board."})
    assert drafted.apply_answers("owner", "sad") == {"authored": 1, "redraft": False}
    text = (drafted.drafts_dir("sad") / "sad.md").read_text(encoding="utf-8")
    assert "Approved by the design review board." in text
    assert (
        next(x for x in drafted.questions("owner")["questions"] if x["id"] == q["id"])["status"]
        == "applied"
    )


def test_yes_to_code_candidate_adds_confirmed_link(drafted, monkeypatch) -> None:
    candidate = {
        "requirement": "SRS-012",
        "title": "Latch",
        "artifact": "UNIT-alarm_latch",
        "path": "kestrel/alarm_latch.py",
        "lines": "1-20",
    }
    monkeypatch.setattr(Workspace, "code_candidates", lambda self, graph: [candidate])
    q = next(q for q in drafted.questions("owner")["questions"] if q["rule"] == "Q03")
    drafted.answer("owner", q["id"], {"answer": q["options"][0]})
    links = drafted.graph("owner", "sad")["links"]
    confirmed = [e for e in links if e["origin"] == "human_confirmed"]
    assert [(e["src"], e["dst"], e["type"]) for e in confirmed] == [
        ("UNIT-alarm_latch", "SRS-012", "implements")
    ]
    assert confirmed[0]["evidence"] == f"Confirmed by owner in ANS-{q['id']}"


def test_answers_are_validated(drafted) -> None:
    ask(drafted, ai_section(drafted))
    q = next(q for q in drafted.questions("owner")["questions"] if q["origin"] == "ai")
    with pytest.raises(WorkspaceError, match="4,000"):
        drafted.answer("owner", q["id"], {"answer": "x" * 4001})
    with pytest.raises(WorkspaceError, match="Write an answer"):
        drafted.answer("owner", q["id"], {"answer": "   "})
    with pytest.raises(WorkspaceError, match="not found"):
        drafted.answer("owner", 9999, {"answer": "yes"})
    with pytest.raises(WorkspaceError):
        drafted.answer("stranger", q["id"], {"answer": "yes"})
    skipped = drafted.answer("owner", q["id"], {"not_applicable": True})
    assert skipped["status"] == "not_applicable"


def test_question_routes(server) -> None:
    base, links, _ = server
    api = "/api/projects/design"
    with client_for(base) as client:
        login(client, links["owner"])
        listed = client.get(api + "/questions")
        assert listed.status_code == 200, listed.text
        assert set(listed.json()) == {"questions", "counts"}
        assert client.post(api + "/questions/77", json={"answer": "x"}).status_code == 404
        applied = client.post(api + "/questions/apply", json={"document": "sad"})
        assert applied.status_code == 404  # no draft yet
