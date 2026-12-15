import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from dhf.generate import finish_section
from dhf.generate.validator import validate_claims
from dhf.llm.adapters.mock import MockAdapter
from dhf.models import Claims, output_model, strict_output_schema

PACK = {"facts": {}, "evidence": [{"id": "SRS-021"}, {"id": "UNIT-alarm"}]}


def question(about: list[str], text: str = "Which limit applies?") -> dict:
    return {"text": text, "about": about, "why": "Two documents disagree.", "options": []}


def test_v2_schema_accepts_questions_and_v1_still_validates() -> None:
    v2 = output_model("claims.v2")
    parsed = v2.model_validate({"claims": [], "questions": [question(["SRS-021"])]})
    assert parsed.model_dump(mode="json")["questions"][0]["about"] == ["SRS-021"]
    assert v2.model_validate({"claims": []}).model_dump(mode="json")["questions"] == []
    with pytest.raises(ValidationError):
        Claims.model_validate({"claims": [], "questions": []})
    assert (
        json.loads(Path("specs/schemas/claims.v2.json").read_text(encoding="utf-8"))
        == v2.model_json_schema()
    )
    assert "questions" in strict_output_schema("claims.v2")["properties"]


def test_question_with_unknown_id_is_dropped() -> None:
    output = {
        "claims": [],
        "questions": [
            question(["SRS-999"]),
            question([], "Does SRS-999 still apply?"),
            question(["SRS-021"]),
        ],
    }
    result = validate_claims(output, PACK, ["sourced"])
    assert [q["about"] for q in result["questions"]] == [["SRS-021"]]
    assert result["dropped_questions"] == 2
    assert result["validation"]["rejected"] == []  # a dropped question never blocks readiness


def test_more_than_three_questions_are_cut() -> None:
    output = {"claims": [], "questions": [question(["SRS-021"], f"Q{n}?") for n in range(4)]}
    result = validate_claims(output, PACK, ["sourced"])
    assert [q["text"] for q in result["questions"]] == ["Q0?", "Q1?", "Q2?"]
    assert result["dropped_questions"] == 1


def test_section_without_questions_unchanged() -> None:
    claim = {"text": "The unit latches alarms.", "kind": "sourced", "citations": ["SRS-021"]}
    v1 = validate_claims({"claims": [claim]}, PACK, ["sourced"])
    assert v1["questions"] == [] and v1["dropped_questions"] == 0
    section = {"id": "s", "title": "Runtime", "mode": "ai", "allowed_kinds": ["sourced"]}
    source = {"system": "ado", "url": "https://dev.azure.com/k/_workitems/edit/21", "revision": "1"}
    pack = {"facts": {}, "evidence": [{"id": "SRS-021", "title": "Latch", "source": source}]}
    plain = finish_section(section, pack, [v1], [])
    assert "questions" not in plain
    asked = finish_section(section, pack, [{**v1, "questions": [question(["SRS-021"])]}], [])
    assert asked["markdown"] == plain["markdown"] and asked["claims"] == plain["claims"]
    assert asked["questions"][0]["text"] == "Which limit applies?"


def test_mock_asks_when_no_evidence() -> None:
    schema = strict_output_schema("claims.v2")
    pack = {"facts": {}, "evidence": [], "section_title": "Runtime view"}
    out = MockAdapter().complete("mock", "p", pack, 1000, schema=schema)
    assert out["claims"] == []
    assert len(out["questions"]) == 1 and "Runtime view" in out["questions"][0]["text"]
    assert "questions" not in MockAdapter().complete("mock", "p", pack, 1000)  # v1 unchanged
    with_evidence = {**pack, "evidence": [{"id": "SRS-021", "title": "t", "body": "Latches."}]}
    assert (
        MockAdapter().complete("mock", "p", with_evidence, 1000, schema=schema)["questions"] == []
    )


# --- rule questions and answers as evidence ----------------------------------------------------


def unit(id: str, **attributes) -> dict:
    source = {"system": "ado", "url": "https://x/" + id, "native_id": id, "revision": "1"}
    return {
        "id": id,
        "type": "software_unit",
        "title": id,
        "body": "",
        "attributes": attributes,
        "source": {**source, "retrieved_at": "2026-12-15T00:00:00+00:00"},
    }


def test_rule_questions_from_blockers_units_unknown_ids() -> None:
    from dhf.review.questions import question_rules, rule_questions

    manifest = {"sections": [{"id": "approvals", "title": "Approvals", "mode": "human"}]}
    documents = [
        {
            "doc": "sad",
            "manifest": manifest,
            "blockers": [
                {"section": "approvals", "reason": "human_input_required"},
                {"section": "x", "reason": "stale"},
            ],
        },
    ]
    sfmea = {"artifacts": [unit("UNIT-a"), unit("UNIT-b", safety_class="B")], "links": []}
    unknown = [{"token": "SRS-999", "where": "kestrel/x.py:3: # Implements: SRS-999"}]
    candidates = [
        {
            "requirement": "SRS-012",
            "title": "Latch",
            "artifact": "CODE:o/r/a.py",
            "path": "a.py",
            "lines": "1-9",
        }
    ]
    found = rule_questions(question_rules(), documents, sfmea, unknown, candidates, [])
    by_rule = {q["rule"]: q for q in found}
    assert set(by_rule) == {"Q01", "Q02", "Q03", "Q05"}
    assert by_rule["Q01"]["document"] == "sad" and by_rule["Q01"]["section"] == "approvals"
    assert "Approvals" in by_rule["Q01"]["text"]
    assert by_rule["Q02"]["about"] == ["UNIT-a"] and by_rule["Q02"]["options"] == ["A", "B", "C"]
    assert by_rule["Q03"]["about"] == ["SRS-012", "CODE:o/r/a.py"]
    assert by_rule["Q03"]["options"][0].startswith("Yes")
    assert "SRS-999" in by_rule["Q05"]["text"] and by_rule["Q05"]["document"] is None
    assert all(q["origin"] == "rule" and q["why"] for q in found)


def test_model_questions_and_keys_are_stable() -> None:
    from dhf.review.questions import model_questions, question_key

    manifest = {"sections": [{"id": "runtime", "questions": [question(["SRS-021"])]}, {"id": "s"}]}
    asked = model_questions("sad", manifest)
    assert [(q["document"], q["section"], q["origin"]) for q in asked] == [("sad", "runtime", "ai")]
    assert question_key(asked[0]) == question_key(dict(asked[0]))
    assert question_key(asked[0]) != question_key({**asked[0], "section": "other"})


def test_answer_becomes_cited_evidence() -> None:
    from dhf.models.evidence import validate_graph
    from dhf.review.questions import answer_artifact

    asked = {
        "id": 3,
        "document": "sad",
        "section": "runtime",
        "origin": "ai",
        "rule": None,
        "text": "Which limit applies?",
        "answer": "The 999 mL/h limit in PRD 4.2.",
        "answered_by": "reviewer",
        "answered_at": "2026-12-15T10:00:00+00:00",
    }
    ans = validate_graph({"artifacts": [answer_artifact(asked)], "links": []})["artifacts"][0]
    assert ans["id"] == "ANS-3" and ans["type"] == "review"
    assert ans["source"]["system"] == "derived"
    assert ans["source"]["url"] == "workspace://answers/3"
    assert ans["attributes"]["answers_section"] == "runtime"
    claim = {
        "text": "The pump uses the documented limit.",
        "kind": "sourced",
        "citations": ["ANS-3"],
    }
    checked = validate_claims({"claims": [claim]}, {"facts": {}, "evidence": [ans]}, ["sourced"])
    assert checked["claims"][0]["kind"] == "sourced" and not checked["validation"]["rejected"]


def test_new_answer_makes_only_its_section_stale(tmp_path) -> None:
    from dhf.generate import generate_document
    from dhf.impact import impact
    from dhf.ingest.fixtures import ingest_fixtures
    from dhf.llm import LLM
    from dhf.models.evidence import validate_graph
    from dhf.review.questions import answer_artifact

    graph = ingest_fixtures()
    llm = LLM(root=tmp_path / "llm")
    sad = generate_document("sad", graph, {"release": "1.1"}, out=tmp_path / "out", llm=llm)
    section = next(s["id"] for s in sad["manifest"]["sections"] if s["mode"] == "ai")
    asked = {
        "id": 1,
        "document": "sad",
        "section": section,
        "origin": "ai",
        "rule": None,
        "text": "Which?",
        "answer": "This one.",
        "answered_by": "a",
        "answered_at": "2026-12-15T10:00:00+00:00",
    }
    answered = validate_graph(
        {"artifacts": [*graph["artifacts"], answer_artifact(asked)], "links": graph["links"]}
    )
    report = impact(answered, sad["manifest"])
    stale = [s for s in report["sections"] if s["status"] == "stale"]
    assert [s["id"] for s in stale] == [section]
    assert stale[0]["causes"] == [{"artifact": "ANS-1", "reason": "section_input"}]
