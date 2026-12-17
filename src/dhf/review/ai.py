"""AI review of an existing Word document (ADR-055).

The model reads one part of the document next to the evidence that concerns it and proposes
edits on the document's own sentences. Code accepts an edit only when its quoted text occurs
exactly once in the document, every cited ID is in the evidence it was given, every
number it writes already appears in the quoted text, the part or the cited evidence, and
(ADR-057) a text change cites evidence, changes more than case or punctuation and keeps
most of the sentence it corrects. Uncited observations stay comments.
Accepted edits become proposed findings; a person approves them before any redline.
"""

import re

from dhf.llm.errors import DraftingUnavailable
from dhf.models import Edits
from dhf.models.values import ID_PATTERN, numbers
from dhf.review.existing import review_rules

WORD_RE = re.compile(r"[a-z][a-z0-9]{3,}")
STOP = frozenset(
    "this that with from have will shall should which their there these those when where "
    "into than then they them been also each other such must only more most some used "
    "using user system data document section table".split()
)
ACTIONS = {"replace": "replace", "insert_after": "insert_paragraph", "comment": "comment"}
MIN_FIND = 12  # shorter quotes are rarely unique and place badly in Word
MIN_KEPT = 0.5  # a replace keeping fewer of the quote's words is a rewrite, not a correction


def skip_sections() -> re.Pattern[str]:
    return re.compile(review_rules()["ai_review"]["skip_sections"])


def paragraphs(blocks: list[dict]) -> list[dict]:
    """Body text in order, one entry per paragraph or table cell, with its heading.

    Headings are context only: the model is never asked to edit them. Administrative
    sections (version history, approvals) are left out.
    """
    skip = skip_sections()
    found: list[dict] = []
    heading = None
    for block in blocks:
        kind = block.get("kind")
        if kind == "heading":
            heading = (block.get("text") or "").strip() or heading
        elif heading and skip.search(heading):
            continue
        elif kind == "para":
            text = (block.get("text") or "").strip()
            if text:
                found.append({"heading": heading, "text": text})
        elif kind == "table":
            for row in block.get("rows", []):
                for cell in dict.fromkeys(row):  # merged cells repeat their text
                    for line in (cell or "").split("\n"):
                        if line.strip():
                            found.append({"heading": heading, "text": line.strip()})
    return found


def parts(items: list[dict], max_chars: int) -> list[list[dict]]:
    """Consecutive paragraphs, at most `max_chars` of text per part (one long paragraph
    stands alone)."""
    chunks: list[list[dict]] = []
    current: list[dict] = []
    size = 0
    for item in items:
        if current and size + len(item["text"]) > max_chars:
            chunks.append(current)
            current, size = [], 0
        current.append(item)
        size += len(item["text"])
    if current:
        chunks.append(current)
    return chunks


def _words(text: str) -> set[str]:
    return {w for w in WORD_RE.findall(text.lower()) if w not in STOP}


def _plain(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.casefold())


def _kept(find: str, text: str) -> float:
    """Share of the quote's words the replacement keeps (1.0 when the quote has none)."""
    old = _words(find)
    return len(old & _words(text)) / len(old) if old else 1.0


def relevant_evidence(
    part: list[dict], graph: dict, limit: int = 12, body_chars: int = 1200
) -> list[dict]:
    """The artifacts sharing the most words with this part, trimmed for the prompt."""
    text = " ".join(f"{p['heading'] or ''} {p['text']}" for p in part)
    seen = _words(text)
    skip = skip_sections()
    scored = []
    for artifact in graph.get("artifacts", []):
        if skip.search(artifact.get("title", "")):
            continue
        title = _words(artifact.get("title", ""))
        body = _words(artifact.get("body", "")) - title
        score = 2 * len(title & seen) + len(body & seen)
        if score >= 2:
            scored.append((-score, artifact["id"], artifact))
    return [
        {
            "id": artifact["id"],
            "type": artifact["type"],
            "title": artifact.get("title", ""),
            "body": (artifact.get("body") or "")[:body_chars],
            "attributes": {"synthetic": artifact.get("attributes", {}).get("synthetic")},
        }
        for _, _, artifact in sorted(scored, key=lambda s: s[:2])[:limit]
    ]


def check_edits(raw: dict, part: list[dict], all_text: list[str], evidence: list[dict]) -> dict:
    """Keep only edits a reviewer can trust and Word can place; say why the rest went."""
    edits = Edits.model_validate(raw).model_dump(mode="json")["edits"]
    ids = {a["id"] for a in evidence}
    part_text = "\n".join(p["text"] for p in part)
    accepted, rejected = [], []
    for index, edit in enumerate(edits):
        find, text = edit["find"], edit["text"].strip()
        cited = {a["id"]: a for a in evidence if a["id"] in edit["citations"]}
        known = part_text + "\n" + "\n".join(f"{a['title']}\n{a['body']}" for a in cited.values())
        reason = None
        if len(find) < MIN_FIND or "\n" in find:
            reason = "quote_too_short"
        elif find not in part_text:
            reason = "quote_not_in_document"
        elif sum(t.count(find) for t in all_text) != 1:
            reason = "quote_not_unique"
        elif edit["action"] != "comment" and (not text or _plain(text) == _plain(find)):
            reason = "no_change"  # also case, spacing or punctuation alone
        elif set(edit["citations"]) - ids:
            reason = "unknown_citation"
        elif edit["action"] != "comment" and (not cited or edit["kind"] == "suggested"):
            reason = "no_evidence"  # only evidence may change the text; the rest is a comment
        elif edit["action"] == "replace" and _kept(find, text) < MIN_KEPT:
            reason = "rewrite"
        elif (
            {i.rstrip(".") for i in ID_PATTERN.findall(text)}
            - ids
            - set(i.rstrip(".") for i in ID_PATTERN.findall(part_text))
        ):
            reason = "unknown_id_in_text"
        elif numbers(text) - numbers(known):
            reason = "number_not_in_evidence"
        if reason:
            rejected.append({"index": index, "reason": reason})
            continue
        if edit["kind"] == "sourced" and not cited:
            edit["kind"] = "inferred"
        if edit["kind"] != "sourced" and edit["confidence"] is None:
            edit["confidence"] = 0.5
        edit["heading"] = next(p["heading"] for p in part if find in p["text"])
        accepted.append(edit)
    return {"edits": accepted, "rejected": rejected}


def as_finding(edit: dict, fid: str, model: str | None) -> dict:
    """An accepted edit in the review-findings shape the redline step applies."""
    action = ACTIONS[edit["action"]]
    anchor = (
        {"heading": None, "after": edit["find"]}
        if action == "insert_paragraph"
        else {"heading": None, "text": edit["find"]}
    )
    return {
        "id": fid,
        "severity": edit["severity"],
        "category": edit["category"],
        "anchor": anchor,
        "section": edit["heading"],
        "evidence": edit["citations"],
        "action": action,
        "proposed_text": "" if action == "comment" else edit["text"].strip(),
        "comment": edit["reason"],
        "source": "ai",
        "kind": edit["kind"],
        "confidence": edit["confidence"],
        "model": model,
    }


def review_document(
    doc: str,
    title: str,
    blocks: list[dict],
    graph: dict,
    llm: object,
    *,
    max_calls: int = 8,
    part_chars: int = 14000,
) -> dict:
    """Run the AI over the document part by part. Returns accepted edits as findings
    (without IDs), what was rejected and which parts were not reached."""
    from dhf.generate import load_prompt

    prompt = load_prompt("review.edits@2")
    items = paragraphs(blocks)
    all_text = [p["text"] for p in items]
    chunks = parts(items, part_chars)
    edits: list[dict] = []
    rejected: list[dict] = []
    failed: list[dict] = []
    reviewed = 0
    for number, part in enumerate(chunks[:max_calls], start=1):
        evidence = relevant_evidence(part, graph)
        pack = {
            "facts": {"document_type": doc.upper(), "document_title": title},
            "document": [{"heading": p["heading"], "text": p["text"]} for p in part],
            "evidence": evidence,
        }
        try:
            raw = llm.generate(  # type: ignore[attr-defined]
                prompt["id"],
                prompt["version"],
                prompt["body"],
                pack,
                prompt["max_output_tokens"],
                output_schema=prompt["output_schema"],
            )
        except DraftingUnavailable as error:
            failed.append({"part": number, "reason": error.details["reason"]})
            continue
        checked = check_edits(raw, part, all_text, evidence)
        edits.extend(checked["edits"])
        rejected.extend({"part": number, **r} for r in checked["rejected"])
        reviewed += 1
    headings = [next((p["heading"] for p in c if p["heading"]), None) for c in chunks]
    return {
        "edits": edits,
        "rejected": rejected,
        "failed": failed,
        "parts": len(chunks),
        "reviewed_parts": reviewed,
        "not_reached": [h or "(document start)" for h in headings[max_calls:]],
        "model": getattr(llm, "last_model", None),
    }
