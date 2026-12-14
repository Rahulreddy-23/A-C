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
