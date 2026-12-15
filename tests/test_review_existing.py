"""Existing-document review mode: encrypted originals, outline and deterministic findings."""

from io import BytesIO

import pytest
from cryptography.fernet import Fernet
from docx import Document

from dhf.ingest.fixtures import ingest_fixtures
from dhf.workspace import Workspace
from dhf.workspace.sources import ProjectInput, WorkspaceError


def make_sad_docx(
    extra_heading: str | None = None,
    body_lines: list[str] | None = None,
    secret_marker: str = "KESTREL-UNIQUE-PLAINTEXT-MARKER-9876",
) -> bytes:
    """Build a small synthetic Kestrel SAD .docx entirely in memory."""
    doc = Document()
    doc.add_heading("Software Architecture Document", level=1)
    doc.add_heading("Purpose, scope and definitions", level=2)
    doc.add_paragraph(
        f"This document describes the Kestrel Infusion Controller ({secret_marker}). "
        "It covers SRS-001 occlusion detection and cites SRS-999 as a stale reference."
    )
    doc.add_heading("Component responsibilities", level=2)
    doc.add_paragraph("Alarm Manager handling details are TBD pending verification.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Component"
    table.cell(0, 1).text = "Notes"
    table.cell(1, 0).text = "COMP-01"
    table.cell(1, 1).text = "Core control loop (TODO confirm timing)"
    if extra_heading:
        doc.add_heading(extra_heading, level=2)
    for line in body_lines or []:
        doc.add_paragraph(line)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


@pytest.fixture
def review_ws(tmp_path, monkeypatch) -> tuple[Workspace, bytes]:
    enc_key = Fernet.generate_key()
    monkeypatch.setenv("APP_ENCRYPTION_KEY", enc_key.decode())
    monkeypatch.setenv("DHF_CACHE_ROOT", str(tmp_path / "llm"))
    ws = Workspace(tmp_path / "w", "w", "owner", ["peer"])
    ws.save_details("owner", ProjectInput(name="Kestrel Pump", release="1.1"))
    graph = ingest_fixtures()
    for item in graph["artifacts"]:
        item["attributes"]["synthetic"] = True
    monkeypatch.setattr(Workspace, "evidence_graph", lambda self, actor, doc: graph)
    return ws, enc_key


def test_original_is_encrypted_at_rest(review_ws) -> None:
    ws, enc_key = review_ws
    marker = "KESTREL-UNIQUE-PLAINTEXT-MARKER-4321"
    raw = make_sad_docx(secret_marker=marker)
    ws.upload("owner", "sad", "existing_sad", "kestrel_sad_v1.docx", raw)
    # Neither the database nor any file under the workspace holds the raw .docx bytes.
    assert raw[:64] not in (ws.root / "workspace.sqlite").read_bytes()
    for path in ws.root.rglob("*"):
        if path.is_file() and path.name != "workspace.sqlite":
            assert marker.encode() not in path.read_bytes()
    with ws.database() as db:
        row = db.execute(
            "SELECT * FROM original_documents WHERE project_id='w' AND document_type='sad'"
        ).fetchone()
    assert row is not None and row["kind"] == "original"
    assert row["filename"] == "kestrel_sad_v1.docx"
    assert Fernet(enc_key).decrypt(row["encrypted"]) == raw


def test_findings_cover_sections_coverage_ids_placeholders(review_ws) -> None:
    ws, _ = review_ws
    raw = make_sad_docx()
    ws.upload("owner", "sad", "existing_sad", "kestrel_sad.docx", raw)
    state = ws.existing_state("owner", "sad")
    assert len(state["originals"]) == 1
    orig_id = state["originals"][0]["id"]
    ws.select_existing("owner", "sad", orig_id)
    result = ws.existing_findings("owner", "sad")
    assert result["outline"]["tables"] == 1
    assert "SRS-001" in result["outline"]["ids"] and "SRS-999" in result["outline"]["ids"]
    cats = {f["finding"]["category"] for f in result["findings"]}
    assert {
        "missing_section",
        "requirement_coverage",
        "unknown_id",
        "placeholder",
        "missing_component",
    } <= cats
    unknown = [f for f in result["findings"] if f["finding"]["category"] == "unknown_id"]
    assert any("SRS-999" in f["finding"]["comment"] for f in unknown)
    placeholders = [f for f in result["findings"] if f["finding"]["category"] == "placeholder"]
    assert any(
        "TBD" in f["finding"]["anchor"]["text"] or "TODO" in f["finding"]["anchor"]["text"]
        for f in placeholders
    )
    cov_status = {r["status"] for r in result["coverage"]}
    assert "Missing" in cov_status


def test_bulk_decision_needs_rationale(review_ws) -> None:
    ws, _ = review_ws
    ws.upload("owner", "sad", "existing_sad", "kestrel_sad.docx", make_sad_docx())
    orig_id = ws.existing_state("owner", "sad")["originals"][0]["id"]
    ws.select_existing("owner", "sad", orig_id)
    findings = ws.existing_findings("owner", "sad")["findings"]
    ids = [findings[0]["id"], findings[1]["id"]]
    with pytest.raises(WorkspaceError, match="rationale"):
        ws.decide_findings("owner", "sad", {"ids": ids, "status": "approved", "rationale": "   "})
    updated = ws.decide_findings(
        "peer",
        "sad",
        {"ids": ids, "status": "approved", "rationale": "Confirmed against SRS baseline."},
    )
    by_id = {f["id"]: f for f in updated["findings"]}
    assert all(
        by_id[fid]["status"] == "approved" and by_id[fid]["decided_by"] == "peer" for fid in ids
    )
    added = ws.add_manual_replace(
        "owner", "sad", {"find": "TBD pending verification", "replace": "Verified in RUN-2"}
    )
    assert added["finding"]["action"] == "replace" and added["status"] == "approved"


def test_changing_target_resets_findings(review_ws) -> None:
    ws, _ = review_ws
    ws.upload("owner", "sad", "existing_sad", "sad_a.docx", make_sad_docx(body_lines=["Version A"]))
    ws.upload("owner", "sad", "existing_sad", "sad_b.docx", make_sad_docx(body_lines=["Version B"]))
    originals = ws.existing_state("owner", "sad")["originals"]
    assert len(originals) == 2
    ws.select_existing("owner", "sad", originals[0]["id"])
    first = ws.existing_findings("owner", "sad")["findings"]
    ws.decide_findings(
        "owner",
        "sad",
        {"ids": [first[0]["id"]], "status": "approved", "rationale": "Apply to A"},
    )
    ws.select_existing("owner", "sad", originals[1]["id"])
    second = ws.existing_findings("owner", "sad")["findings"]
    assert all(f["status"] == "proposed" for f in second)


def test_needs_clarification_creates_question(review_ws) -> None:
    ws, _ = review_ws
    ws.upload("owner", "sad", "existing_sad", "kestrel_sad.docx", make_sad_docx())
    orig_id = ws.existing_state("owner", "sad")["originals"][0]["id"]
    ws.select_existing("owner", "sad", orig_id)
    findings = ws.existing_findings("owner", "sad")["findings"]
    target_id = findings[0]["id"]
    ws.decide_findings(
        "peer",
        "sad",
        {
            "ids": [target_id],
            "status": "needs_clarification",
            "rationale": "Confirm with systems team.",
        },
    )
    qs = ws.questions("owner")["questions"]
    q04 = [q for q in qs if q["rule"] == "Q04"]
    assert len(q04) == 1
    assert target_id in q04[0]["text"] and q04[0]["document"] == "sad"
