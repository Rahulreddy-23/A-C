"""Deterministic outline and findings for reviewing an existing Word document (ADR-054)."""

import re
from pathlib import Path

import yaml

from dhf.models.values import ID_PATTERN
from dhf.trace import results_summary

WORD_RE = re.compile(r"[a-z0-9]{3,}")
STOP_WORDS = frozenset(
    {"the", "and", "for", "with", "from", "that", "this", "are", "was", "not", "all", "per"}
)


def review_rules() -> dict:
    return yaml.safe_load(Path("specs/rules/review_existing.yaml").read_text(encoding="utf-8"))


def block_strings(blocks: list[dict]) -> list[tuple[str | None, str]]:
    """Return (current_heading, text) pairs in body order across headings, paragraphs and tables."""
    current: str | None = None
    pairs: list[tuple[str | None, str]] = []
    for block in blocks:
        kind = block.get("kind")
        if kind == "heading":
            current = block.get("text", "").strip() or current
            pairs.append((current, block.get("text", "")))
        elif kind == "para":
            pairs.append((current, block.get("text", "")))
        elif kind == "table":
            for row in block.get("rows", []):
                row_text = " | ".join(cell for cell in row if cell)
                if row_text:
                    pairs.append((current, row_text))
    return pairs


def outline(blocks: list[dict]) -> dict:
    """Headings with levels, table count, and sorted unique artifact IDs found in the document."""
    headings: list[dict] = []
    tables = 0
    found_ids: set[str] = set()
    for block in blocks:
        kind = block.get("kind")
        if kind == "heading":
            text = block.get("text", "").strip()
            if text:
                headings.append({"text": text, "level": int(block.get("level", 1))})
            found_ids.update(m.rstrip(".") for m in ID_PATTERN.findall(text))
        elif kind == "para":
            found_ids.update(m.rstrip(".") for m in ID_PATTERN.findall(block.get("text", "")))
        elif kind == "table":
            tables += 1
            for row in block.get("rows", []):
                for cell in row:
                    found_ids.update(m.rstrip(".") for m in ID_PATTERN.findall(cell))
    return {"headings": headings, "tables": tables, "ids": sorted(found_ids)}


def _words(text: str) -> set[str]:
    return {w for w in WORD_RE.findall(text.lower()) if w not in STOP_WORDS}


def _heading_matches(title: str, headings: list[dict]) -> bool:
    target = title.strip().lower()
    t_words = _words(target)
    for h in headings:
        htext = h["text"].strip().lower()
        if target in htext or htext in target:
            return True
        h_words = _words(htext)
        if t_words and len(t_words & h_words) / len(t_words) >= 0.5:
            return True
    return False


def requirement_coverage(blocks: list[dict], graph: dict) -> list[dict]:
    """Covered / Partial / Missing matrix for project requirements against document text."""
    pairs = block_strings(blocks)
    full = "\n".join(text for _, text in pairs)
    full_lower = full.lower()
    reqs = [a for a in graph["artifacts"] if a["type"] == "software_req"]
    if not reqs:
        reqs = [a for a in graph["artifacts"] if a["type"] in ("system_req", "user_need")]
    # The work items picked in Azure DevOps are the scope; IDs parsed from uploaded files
    # (a whole specification) are supporting evidence, not requirements of this document.
    reqs = sorted(
        [a for a in reqs if a["source"]["system"] == "ado"] or reqs, key=lambda a: a["id"]
    )
    rows: list[dict] = []
    for req in reqs:
        rid = req["id"]
        title = req.get("title", "")
        t_words = _words(title)
        id_blocks = [text for _, text in pairs if rid in text]
        if id_blocks:
            joined = " ".join(id_blocks).lower()
            if not t_words or any(w in joined for w in t_words) or len(joined) >= len(rid) + 30:
                status = "Covered"
            else:
                status = "Partial"
        elif t_words and len(t_words) >= 2:
            matched = sum(1 for w in t_words if w in full_lower)
            status = "Partial" if matched / len(t_words) >= 0.6 else "Missing"
        else:
            status = "Missing"
        rows.append({"id": rid, "title": title, "status": status})
    return rows


def document_findings(
    doc: str,
    doc_outline: dict,
    blocks: list[dict],
    spec: dict,
    graph: dict,
    rules: dict,
) -> list[dict]:
    """Deterministic review findings for an existing Word document."""
    findings: list[dict] = []
    counter = 0

    def add(
        rule_key: str,
        anchor: dict,
        evidence: list[str],
        values: dict,
        extra: dict | None = None,
    ) -> None:
        nonlocal counter
        counter += 1
        tmpl = rules[rule_key]
        item = {
            "id": f"F-{counter:03d}",
            "severity": tmpl["severity"],
            "category": tmpl["category"],
            "anchor": anchor,
            "evidence": evidence,
            "action": tmpl["action"],
            "proposed_text": tmpl.get("proposed_text", "").format(**values),
            "comment": tmpl.get("comment", "").format(**values),
        }
        if extra:
            item.update(extra)
        findings.append(item)

    headings = doc_outline.get("headings", [])
    # Document-wide findings comment on the first heading, never inside the last section
    # (usually the revision history).
    start_heading = headings[0]["text"] if headings else None
    pairs = block_strings(blocks)
    full_text = "\n".join(text for _, text in pairs)
    full_lower = full_text.lower()

    # 1. Missing template sections (top-level non-repeated sections).
    for sec in spec.get("sections", []):
        if sec.get("repeat"):
            continue
        if not _heading_matches(sec["title"], headings):
            add(
                "missing_section",
                {"heading": start_heading, "text": None},
                [],
                {"title": sec["title"], "section_id": sec["id"]},
                {"new_heading": sec["title"]},
            )

    # 2. Requirement coverage (Missing / Partial).
    cov = requirement_coverage(blocks, graph)
    missing_reqs = [r for r in cov if r["status"] == "Missing"]
    partial_reqs = [r for r in cov if r["status"] == "Partial"]
    # One finding per gap kind: a design document covers part of the project's requirements,
    # so a comment per unreferenced requirement would bury the review.
    listed = int(rules["missing_requirement"].get("listed", 15))
    for key, gap in (("missing_requirement", missing_reqs), ("partial_requirement", partial_reqs)):
        if gap:
            shown = ", ".join(r["id"] for r in gap[:listed])
            more = f" and {len(gap) - listed} more" if len(gap) > listed else ""
            add(
                key,
                {"heading": start_heading, "text": None},
                [r["id"] for r in gap],
                {"count": len(gap), "ids": shown + more},
            )

    # 3. Unknown IDs referenced in the document (only when evidence exists).
    known_ids = {a["id"] for a in graph["artifacts"]}
    if known_ids:
        for ref_id in doc_outline.get("ids", []):
            if ref_id not in known_ids:
                where = next((h for h, t in pairs if ref_id in t), start_heading)
                add(
                    "unknown_id",
                    {"heading": where, "text": ref_id},
                    [],
                    {"id": ref_id},
                )

    # 4. Placeholders (TBD / TBC / TODO / TBA / XXX).
    ph_re = re.compile(rules["placeholders"]["pattern"])
    seen_ph: set[tuple[str | None, str]] = set()
    for heading, text in pairs:
        for match in ph_re.finditer(text):
            token = match.group(0)
            key = (heading, token)
            if key in seen_ph:
                continue
            seen_ph.add(key)
            add(
                "placeholders",
                {"heading": heading, "text": token},
                [],
                {"token": token},
            )

    # 5. Components and code files absent (for SAD / SDD).
    if doc in ("sad", "sdd"):
        for comp in sorted(
            (a for a in graph["artifacts"] if a["type"] == "component"), key=lambda a: a["id"]
        ):
            if comp["id"] not in full_text and comp["title"].lower() not in full_lower:
                add(
                    "missing_component",
                    {"heading": start_heading, "text": None},
                    [comp["id"]],
                    {"id": comp["id"], "title": comp["title"]},
                )
        max_code = int(rules["missing_code_file"].get("max", 20))
        code_count = 0
        for cf in sorted(
            (a for a in graph["artifacts"] if a["type"] == "code_file"), key=lambda a: a["id"]
        ):
            if code_count >= max_code:
                break
            path = cf["attributes"].get("path", cf["title"])
            basename = path.rsplit("/", 1)[-1]
            if path not in full_text and basename not in full_text:
                code_count += 1
                add(
                    "missing_code_file",
                    {"heading": start_heading, "text": None},
                    [cf["id"]],
                    {"id": cf["id"], "path": path},
                )

    # 6. SSTR totals against test results.
    if doc == "sstr":
        summary = results_summary(graph)
        if summary["total"] > 0:
            total_s = str(summary["total"])
            failed_s = str(summary["failed"])
            if total_s not in full_text or (summary["failed"] > 0 and failed_s not in full_text):
                add(
                    "sstr_totals_mismatch",
                    {"heading": headings[0]["text"] if headings else None, "text": None},
                    [a["id"] for a in graph["artifacts"] if a["type"] == "test_result"][:5],
                    summary,
                )

    return findings
