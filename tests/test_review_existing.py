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


def test_no_plaintext_left_on_disk(review_ws) -> None:
    ws, _ = review_ws
    marker = "KESTREL-REDLINE-SECRET-MARKER-5555"
    ws.upload(
        "owner", "sad", "existing_sad", "kestrel_sad.docx", make_sad_docx(secret_marker=marker)
    )
    orig_id = ws.existing_state("owner", "sad")["originals"][0]["id"]
    ws.select_existing("owner", "sad", orig_id)
    ws.existing_findings("owner", "sad")
    # Rule findings only comment (ADR-055); a text edit is what puts insertions in the copy.
    ws.add_manual_replace(
        "owner", "sad", {"find": "TBD pending verification", "replace": "verified in RUN-2"}
    )
    redline = ws.generate_existing_redline("owner", "sad")
    assert redline["version"] == 1 and redline["stats"]["placed"] == 1
    fname, downloaded = ws.download_existing_file("owner", "sad", redline["file_id"])
    assert fname.endswith(".docx") and downloaded[:2] == b"PK"
    # Upload an unrelated document and confirm finalize refuses without explicit unrelated confirm.
    unrelated = Document()
    unrelated.add_heading("Completely Unrelated Spec", level=1)
    unrelated.add_paragraph("Nothing in common with Kestrel.")
    ubuf = BytesIO()
    unrelated.save(ubuf)
    uploaded_bad = ws.upload_reviewed_copy("owner", "sad", "other.docx", ubuf.getvalue())
    assert uploaded_bad["unrelated"] is True
    with pytest.raises(WorkspaceError, match="does not match"):
        ws.finalize_existing("owner", "sad", {"confirm": True})
    # Now upload the actual redline copy as reviewed and finalize cleanly.
    uploaded_ok = ws.upload_reviewed_copy("owner", "sad", "kestrel_reviewed.docx", downloaded)
    assert uploaded_ok["unrelated"] is False and uploaded_ok["revisions"]["insertions"] > 0
    finalized = ws.finalize_existing("owner", "sad", {"confirm": True})
    assert finalized["filename"] == "sad_FINAL_v1.docx"
    assert finalized["revisions"]["insertions"] == 0
    assert finalized["revisions"]["deletions"] == 0
    assert finalized["revisions"]["comments"] == 0
    # Verify zero plaintext .docx or marker bytes remain anywhere under the workspace root.
    for path in ws.root.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            assert path.suffix != ".docx"
            if path.name != "workspace.sqlite":
                assert marker.encode() not in data
            assert downloaded[:64] not in data


def test_deleting_existing_upload_removes_encrypted_original(review_ws) -> None:
    ws, _ = review_ws
    uploaded = ws.upload("owner", "sad", "existing_sad", "removable_sad.docx", make_sad_docx())
    assert len(ws.existing_state("owner", "sad")["originals"]) == 1
    ws.delete_upload("owner", "sad", uploaded["id"])
    assert ws.existing_state("owner", "sad")["originals"] == []


# --- AI review (ADR-055) ---------------------------------------------------------------------

from dhf.review.ai import check_edits  # noqa: E402
from dhf.workspace.sources import WorkspaceADO  # noqa: E402


def edit(find: str, text: str = "", **extra: object) -> dict:
    return {
        "action": "replace",
        "find": find,
        "text": text,
        "reason": "Checked against the evidence.",
        "category": "consistency",
        "severity": "minor",
        "kind": "suggested",
        "citations": [],
        "confidence": 0.7,
        **extra,
    }


class FakeLLM:
    """Stands in for Copilot: returns the edits it was given and records what it was sent."""

    last_model = "fake-model"

    def __init__(self, edits: list[dict]) -> None:
        self.edits = edits
        self.packs: list[dict] = []

    def generate(self, prompt_id, version, prompt, pack, max_tokens, output_schema=None) -> dict:
        self.packs.append(pack)
        return {"edits": self.edits}


def test_check_edits_keeps_only_placeable_cited_edits() -> None:
    part = [
        {
            "heading": "Alarms",
            "text": "The Alarm Manager raises an audible alarm within 2 seconds.",
        },
        {"heading": "Alarms", "text": "The pump stops on occlusion."},
    ]
    all_text = [p["text"] for p in part] + ["The pump stops on occlusion."]
    evidence = [
        {"id": "SRS-001", "type": "software_req", "title": "Occlusion alarm", "body": "Within 3 s."}
    ]
    cited = {"kind": "sourced", "citations": ["SRS-001"], "confidence": None}
    raw = {
        "edits": [
            edit(
                "audible alarm within 2 seconds",
                "audible alarm within 3 seconds",
                kind="sourced",
                citations=["SRS-001"],
                confidence=None,
            ),
            edit("The Alarm Manager raises", "The Alarm Manager raises 5 alarms", **cited),
            edit("The pump stops on occlusion.", "The pump stops at once on occlusion."),
            edit("this sentence is not in the document", "anything"),
            edit(
                "raises an audible alarm",
                "raises an audible occlusion alarm",
                citations=["SRS-404"],
            ),
            edit("Alarm", "Alert"),
            edit("The Alarm Manager raises an", "The Alarm Manager raises an"),
            edit(
                "Manager raises an audible", "Manager raises an audible alarm per SRS-777", **cited
            ),
            edit(
                "The Alarm Manager raises an audible",
                action="comment",
                kind="sourced",
                confidence=None,
            ),
            # ADR-057: case or punctuation alone is no change.
            edit("audible alarm within 2 seconds", "Audible Alarm within 2 seconds.", **cited),
            # Text changes need evidence; an uncited or "suggested" one is dropped.
            edit("The Alarm Manager raises an audible alarm", "The Alarm Manager sounds an alarm"),
            edit(
                "raises an audible alarm within",
                "raises a clear audible alarm within",
                citations=["SRS-001"],
            ),
            # A replace that throws the sentence away is a rewrite, not a correction.
            edit("The Alarm Manager raises an audible alarm", "Occlusion stops delivery", **cited),
            # An uncited observation may still be a comment for a person to resolve.
            edit("The Alarm Manager raises an audible alarm", action="comment"),
        ]
    }
    checked = check_edits(raw, part, all_text, evidence)
    assert [r["reason"] for r in checked["rejected"]] == [
        "number_not_in_evidence",
        "quote_not_unique",
        "quote_not_in_document",
        "unknown_citation",
        "quote_too_short",
        "no_change",
        "unknown_id_in_text",
        "no_change",
        "no_evidence",
        "no_evidence",
        "rewrite",
    ]
    sourced, comment, note = checked["edits"]
    assert sourced["kind"] == "sourced" and sourced["heading"] == "Alarms"
    # Sourced with no citation becomes inferred and gets a default confidence.
    assert comment["kind"] == "inferred" and comment["confidence"] == 0.5
    assert note["action"] == "comment" and note["citations"] == []


def test_ai_review_findings_reach_the_redline_and_reruns_keep_decisions(review_ws) -> None:
    ws, _ = review_ws
    ws.upload("owner", "sad", "existing_sad", "kestrel_sad.docx", make_sad_docx())
    ws.select_existing("owner", "sad", ws.existing_state("owner", "sad")["originals"][0]["id"])
    llm = FakeLLM(
        [
            edit(
                "handling details are TBD pending verification",
                "handling details follow the alarm priority table",
                kind="inferred",
                citations=["COMP-04"],
            ),
            edit(
                "It covers SRS-001 occlusion detection",
                action="insert_after",
                text="The Alarm Manager reports each occlusion alarm to the operator.",
                kind="inferred",
                citations=["COMP-04"],
            ),
            edit("nothing like this is in the document", "anything"),
        ]
    )
    first = ws.ai_review("owner", "sad", llm)
    assert first["proposed"] == 2 and first["reviewed_parts"] == 1
    assert [r["reason"] for r in first["rejected"]] == ["quote_not_in_document"]
    # The reviewed document is never its own evidence.
    sent = {e["id"] for pack in llm.packs for e in pack["evidence"]}
    assert not any(i.startswith("DOC-") for i in sent)
    ai = {
        f["id"]: f for f in ws.existing_findings("owner", "sad")["findings"] if f["id"][:3] == "AI-"
    }
    assert (
        set(ai) == {"AI-001", "AI-002"} and ai["AI-002"]["finding"]["action"] == "insert_paragraph"
    )
    ws.decide_findings(
        "peer", "sad", {"ids": ["AI-001", "AI-002"], "status": "approved", "rationale": "Agreed"}
    )
    redline = ws.generate_existing_redline("owner", "sad")
    assert redline["stats"]["placed"] == 2, redline["stats"]
    _, copy = ws.download_existing_file("owner", "sad", redline["file_id"])
    from zipfile import ZipFile

    xml = ZipFile(BytesIO(copy)).read("word/document.xml").decode()
    assert "alarm priority table" in xml and "reports each occlusion alarm" in xml
    assert "<w:ins " in xml
    # A rerun replaces only undecided AI findings and numbers new ones after the old.
    ws.ai_review(
        "owner", "sad", FakeLLM([edit("Core control loop (TODO confirm timing)", action="comment")])
    )
    ws.ai_review(
        "owner", "sad", FakeLLM([edit("Core control loop (TODO confirm timing)", action="comment")])
    )
    ids = {f["id"]: f["status"] for f in ws.existing_findings("owner", "sad")["findings"]}
    assert {k: v for k, v in ids.items() if k[:3] == "AI-"} == {
        "AI-001": "approved",
        "AI-002": "approved",
        "AI-003": "proposed",
    }


def test_rule_findings_comment_only_and_follow_the_evidence(review_ws, monkeypatch) -> None:
    ws, _ = review_ws
    ws.upload("owner", "sad", "existing_sad", "kestrel_sad.docx", make_sad_docx())
    ws.select_existing("owner", "sad", ws.existing_state("owner", "sad")["originals"][0]["id"])
    findings = [f["finding"] for f in ws.existing_findings("owner", "sad")["findings"]]
    missing = [f for f in findings if "not referenced" in f["comment"]]
    assert len(missing) == 1 and missing[0]["action"] == "comment"  # one summary, no prose
    assert all(f["action"] == "comment" or f["proposed_text"] for f in findings)
    # With no evidence left, the coverage finding goes; a decided finding would have stayed.
    monkeypatch.setattr(
        Workspace, "evidence_graph", lambda self, actor, doc: {"artifacts": [], "links": []}
    )
    again = [f["finding"] for f in ws.existing_findings("owner", "sad")["findings"]]
    assert not [f for f in again if "not referenced" in f["comment"]]


def test_workitem_fetch_never_reads_ado_git_and_uses_document_ids(monkeypatch) -> None:
    monkeypatch.setenv("ADO_DEVICE_REPO", "kestrel-device-sw")
    connection = {
        "org_url": "http://127.0.0.1:9/kestrel-org",
        "project_name": "Kestrel",
        "query_type": "ids",
        "query_value": "1",
    }
    ado = WorkspaceADO(connection, "pat", "sdd")
    assert ado.scope["repository"] == ""
    items = [
        {"id": n, "fields": {"System.WorkItemType": "Requirement", "Custom.DocId": f"SRS-K-{n}"}}
        for n in (1, 2)
    ]
    ado.use_document_ids(items)
    assert ado.mapping["id_fields"]["software_req"] == "Custom.DocId"


def test_ai_review_skips_version_history_on_both_sides() -> None:
    from dhf.review.ai import paragraphs, relevant_evidence

    blocks = [
        {"kind": "heading", "text": "Version History"},
        {"kind": "table", "rows": [["1.0", "Initial release of the alarm manager"]]},
        {"kind": "heading", "text": "Alarm Manager"},
        {"kind": "para", "text": "The alarm manager raises the occlusion alarm."},
    ]
    assert [p["heading"] for p in paragraphs(blocks)] == ["Alarm Manager"]
    graph = {
        "artifacts": [
            {
                "id": f"DOC-{n}",
                "type": "document_section",
                "title": title,
                "body": "alarm manager occlusion alarm release",
                "attributes": {},
            }
            for n, title in enumerate(["Revision history", "Occlusion alarm"])
        ]
    }
    assert [a["id"] for a in relevant_evidence(paragraphs(blocks), graph)] == ["DOC-1"]
