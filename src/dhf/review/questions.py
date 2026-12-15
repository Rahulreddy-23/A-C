"""Questions a person answers (ADR-054): rule questions from data, model questions from
claims.v2, and answers turned into cited `review` evidence. Pure functions only."""

import hashlib
import json
from pathlib import Path

import yaml

from dhf.models.values import cut_at_word


def question_rules() -> dict:
    return yaml.safe_load(Path("specs/rules/questions.yaml").read_text(encoding="utf-8"))


def question_key(question: dict) -> str:
    """One row per question however often it is found again."""
    parts = [question.get(k) for k in ("document", "section", "origin", "rule", "text")]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:32]


def asked(
    rules: dict, rule: str, document: str | None, section: str | None, about: list, values: dict
) -> dict:
    spec = rules[rule]
    return {
        "document": document,
        "section": section,
        "origin": "rule",
        "rule": rule,
        "text": spec["text"].format(**values),
        "why": spec["why"].format(**values),
        "about": about,
        "options": spec.get("options", []),
    }


def unclassified(graph: dict) -> list[dict]:
    """Units with no class of their own or from their component (as the sFMEA reads them)."""
    classes = {
        a["id"]: a["attributes"].get("safety_class")
        for a in graph["artifacts"]
        if a["type"] == "component"
    }
    return [
        a
        for a in sorted(graph["artifacts"], key=lambda a: a["id"])
        if a["type"] == "software_unit"
        and not (
            a["attributes"].get("safety_class") or classes.get(a["attributes"].get("component"))
        )
    ]


def rule_questions(
    rules: dict,
    documents: list[dict],
    sfmea: dict | None,
    unknown: list[dict],
    candidates: list[dict],
    findings: list[dict],
) -> list[dict]:
    found = []
    for entry in documents:
        titles = {
            s["id"]: s.get("title", s["id"]) for s in (entry["manifest"] or {}).get("sections", [])
        }
        for blocker in entry["blockers"]:
            if blocker.get("reason") == "human_input_required":
                section = blocker["section"]
                found.append(
                    asked(
                        rules,
                        "Q01",
                        entry["doc"],
                        section,
                        [],
                        {"section": titles.get(section, section)},
                    )
                )
    for unit in unclassified(sfmea or {"artifacts": []}):
        found.append(
            asked(
                rules,
                "Q02",
                "sfmea",
                None,
                [unit["id"]],
                {"unit": f"{unit['title']} ({unit['id']})"},
            )
        )
    for c in candidates[: rules["Q03"].get("max", 25)]:
        found.append(asked(rules, "Q03", None, None, [c["requirement"], c["artifact"]], c))
    for f in findings:
        found.append(asked(rules, "Q04", f["document"], None, f.get("evidence", []), f))
    for u in unknown:
        found.append(
            asked(
                rules,
                "Q05",
                None,
                None,
                [],
                {"token": u["token"], "where": u["where"].split(": ", 1)[0]},
            )
        )
    return found


def model_questions(doc: str, manifest: dict) -> list[dict]:
    """What the model asked in each section (claims.v2), already validated."""
    return [
        {"document": doc, "section": s["id"], "origin": "ai", "rule": None, **q}
        for s in manifest["sections"]
        for q in s.get("questions", [])
    ]


def answer_artifact(question: dict) -> dict:
    """An answer as evidence a claim can cite: ANS-<n>, derived, revision = content hash."""
    body = f"Question: {question['text']}\nAnswer: {question['answer']}"
    n = question["id"]
    return {
        "id": f"ANS-{n}",
        "type": "review",
        "title": "Answer: " + cut_at_word(question["text"], 120),
        "body": body,
        "attributes": {
            "document": question["document"],
            "answers_section": question["section"],
            "question": n,
            "rule": question.get("rule"),
            "answered_by": question["answered_by"],
            "answered_at": question["answered_at"],
        },
        "source": {
            "system": "derived",
            "url": f"workspace://answers/{n}",
            "native_id": str(n),
            "revision": hashlib.sha256(body.encode()).hexdigest()[:12],
            "retrieved_at": question["answered_at"],
        },
    }
