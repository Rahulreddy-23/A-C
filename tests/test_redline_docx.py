"""Tracked-change DOCX engine tests (Redliner adapted from the reference app)."""

from pathlib import Path

from docx import Document

from dhf.render.redline_docx import (
    DEFAULT_AUTHOR,
    accept_all,
    generate_redline,
    inspect_revisions,
    preview,
)


def build_kestrel_sad(path: Path) -> Path:
    doc = Document()
    doc.add_heading("Software Architecture Document", level=1)
    doc.add_heading("Overview", level=2)
    # Deliberately split "TBD pending" across two XML runs to test split-run replacement.
    p = doc.add_paragraph()
    p.add_run("Alarm latency is ")
    p.add_run("TBD ")
    p.add_run("pending verification.")
    doc.add_heading("Details", level=2)
    doc.add_paragraph("First details section.")
    doc.add_heading("Details", level=2)  # duplicate heading: must land deterministically
    doc.add_paragraph("Second details section.")
    doc.save(str(path))
    return path


def test_redline_round_trip_counts_match_approved(tmp_path: Path) -> None:
    src = build_kestrel_sad(tmp_path / "kestrel_sad.docx")
    out = tmp_path / "kestrel_sad_redline.docx"
    findings = [
        {
            "id": "F-001",
            "severity": "major",
            "category": "missing_section",
            "anchor": {"heading": "Details", "text": None},
            "evidence": ["SRS-001"],
            "action": "insert_section",
            "new_heading": "SOUP inventory",
            "proposed_text": "All third-party libraries are pinned by version.",
            "comment": "Added missing SOUP section.",
        },
        {
            "id": "F-002",
            "severity": "major",
            "category": "requirement_coverage",
            "anchor": {"heading": "Overview", "text": None},
            "evidence": ["SRS-012"],
            "action": "insert_paragraph",
            "proposed_text": "SRS-012: Latch occlusion alarms until cleared.",
            "comment": "Added missing requirement.",
        },
        {
            "id": "F-003",
            "severity": "minor",
            "category": "manual_edit",
            "anchor": {"heading": None, "text": "TBD pending"},
            "evidence": [],
            "action": "replace",
            "proposed_text": "under 500 ms",
            "comment": "Replaced placeholder split across runs.",
        },
        {
            "id": "F-004",
            "severity": "minor",
            "category": "unknown_id",
            "anchor": {"heading": "Details", "text": "First details"},
            "evidence": [],
            "action": "comment",
            "proposed_text": "",
            "comment": "Verify first details text.",
        },
    ]
    result = generate_redline(src, out, findings, author=DEFAULT_AUTHOR)
    assert result["placed"] == 4 and result["not_placed"] == []
    assert result["insertions"] >= 4  # section heading + body + paragraph + replacement ins
    assert result["deletions"] == 1  # replaced "TBD pending"
    assert result["comments"] == 4
    # python-docx must round-trip the generated file cleanly.
    reopened = Document(str(out))
    assert reopened.paragraphs
    assert (
        reopened.settings.element.find(
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}trackRevisions"
        )
        is not None
    )
    items = preview(out)
    assert any(i["change"] in ("insert", "edit") for i in items)


def test_unplaceable_finding_is_reported(tmp_path: Path) -> None:
    src = build_kestrel_sad(tmp_path / "kestrel_sad.docx")
    out = tmp_path / "out.docx"
    findings = [
        {
            "id": "F-010",
            "severity": "minor",
            "category": "manual_edit",
            "anchor": {"heading": None, "text": "text that does not exist anywhere"},
            "evidence": [],
            "action": "replace",
            "proposed_text": "replacement",
            "comment": "Should not silently drop.",
        },
        {
            "id": "F-011",
            "severity": "major",
            "category": "missing_section",
            "anchor": {"heading": "Nonexistent Heading", "text": None},
            "evidence": [],
            "action": "insert_paragraph",
            "proposed_text": "New text.",
            "comment": "Heading missing.",
        },
    ]
    result = generate_redline(src, out, findings, author=DEFAULT_AUTHOR)
    assert result["placed"] == 0
    assert result["not_placed"] == ["F-010", "F-011"]


def test_accept_all_leaves_no_revisions_or_comments(tmp_path: Path) -> None:
    src = build_kestrel_sad(tmp_path / "kestrel_sad.docx")
    red = tmp_path / "redline.docx"
    final = tmp_path / "final.docx"
    findings = [
        {
            "id": "F-001",
            "severity": "minor",
            "category": "manual_edit",
            "anchor": {"heading": None, "text": "TBD pending"},
            "evidence": [],
            "action": "replace",
            "proposed_text": "verified at 250 ms",
            "comment": "Replace placeholder.",
        }
    ]
    generate_redline(src, red, findings, author=DEFAULT_AUTHOR)
    before = inspect_revisions(red)
    assert before["insertions"] > 0 and before["deletions"] > 0 and before["comments"] > 0
    accepted = accept_all(red, final)
    assert accepted["accepted"] >= 3
    after = inspect_revisions(final)
    assert after["insertions"] == 0 and after["deletions"] == 0 and after["comments"] == 0
    reopened = Document(str(final))
    full = "\n".join(p.text for p in reopened.paragraphs)
    assert "verified at 250 ms" in full and "TBD pending" not in full


def test_quotes_match_word_text_with_no_break_and_repeated_spaces(tmp_path: Path) -> None:
    """Extraction reads every whitespace run as one space; Word keeps no-break spaces."""
    doc = Document()
    doc.add_heading("Alarm Manager", level=1)
    p = doc.add_paragraph()
    p.add_run("Secrets load at start. If a secret is missing,  the ")
    p.add_run("Pump Service stops.\xa0")
    doc.add_paragraph("The pump stops on occlusion.")
    src, out = tmp_path / "in.docx", tmp_path / "out.docx"
    doc.save(str(src))
    findings = [
        {
            "id": "AI-001",
            "severity": "minor",
            "category": "consistency",
            "anchor": {
                "heading": None,
                "text": "start. If a secret is missing, the Pump Service",
            },
            "evidence": [],
            "action": "replace",
            "proposed_text": "start. If a secret is missing, the Alarm Manager",
            "comment": "Names the wrong service.",
        },
        {
            "id": "AI-002",
            "severity": "minor",
            "category": "missing_requirement",
            "anchor": {"heading": None, "after": "The pump stops on occlusion."},
            "evidence": [],
            "action": "insert_paragraph",
            "proposed_text": "The occlusion alarm latches until cleared.",
            "comment": "Requirement not covered.",
        },
    ]
    result = generate_redline(src, out, findings, author=DEFAULT_AUTHOR)
    assert result["placed"] == 2 and result["not_placed"] == []
    accepted = tmp_path / "accepted.docx"
    accept_all(out, accepted)
    text = [p.text for p in Document(str(accepted)).paragraphs]
    assert "Alarm Manager stops." in text[1] and "Pump Service" not in text[1]
    assert text[2:4] == [
        "The pump stops on occlusion.",
        "The occlusion alarm latches until cleared.",
    ]
