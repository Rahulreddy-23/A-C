"""Version history, Changes timeline and per-section redline reasons (ADR-054)."""

import copy
import json

import pytest
from test_workspace import client_for, login

from dhf.ingest.fixtures import ingest_fixtures
from dhf.models.evidence import validate_graph
from dhf.workspace import Workspace
from dhf.workspace.page import assemble_page
from dhf.workspace.sources import ProjectInput, WorkspaceError

server = __import__("test_workspace").server
key = __import__("test_workspace").key


@pytest.fixture
def project(tmp_path, monkeypatch) -> tuple[Workspace, dict]:
    monkeypatch.setenv("DHF_CACHE_ROOT", str(tmp_path / "llm"))
    ws = Workspace(tmp_path / "w", "w", "owner", ["peer"])
    ws.save_details("owner", ProjectInput(name="Kestrel Pump", release="1.1"))
    graph = ingest_fixtures()
    for item in graph["artifacts"]:
        item["attributes"]["synthetic"] = True
    state = {"graph": graph}
    monkeypatch.setattr(Workspace, "evidence_graph", lambda self, actor, doc: state["graph"])
    return ws, state


def test_each_draft_is_archived_and_logged(project) -> None:
    ws, state = project
    first = ws.draft("owner", "sad", "mock")
    assert first["version"] == 1
    history = ws.drafts_dir("sad") / "history"
    assert (history / "v1.md").is_file() and (history / "v1.manifest.json").is_file()
    # Bump one cited artifact revision so update creates v2 selectively.
    updated = copy.deepcopy(state["graph"])
    for item in updated["artifacts"]:
        if item["id"] == "SRS-001":
            item["body"] = item["body"] + " Updated occlusion tolerance."
            item["source"]["revision"] = "9"
            item.pop("content_hash", None)
    state["graph"] = validate_graph(updated)
    second = ws.draft("peer", "sad", "mock")
    assert second["version"] == 2 and second["updated"]
    assert (history / "v2.md").is_file() and (history / "v2.manifest.json").is_file()
    events = [e for e in ws.timeline("owner") if e["kind"] == "draft" and e["document"] == "sad"]
    assert [(e["version"], e["actor"]) for e in events] == [(2, "peer"), (1, "owner")]
    assert events[0]["detail"]["changed_sections"] == second["stale"]
    assert events[0]["detail"]["causes"]


def test_timeline_merges_sources_newest_first(project) -> None:
    ws, _ = project
    ws.draft("owner", "sad", "mock")
    # Insert events across all four sources with explicit ordering timestamps.
    with ws.database() as db:
        db.execute(
            """INSERT INTO azure_connections (
                   id, project_id, document_type, org_url, project_name,
                   query_type, query_value, test_plan_ids, test_run_ids,
                   created_by, updated_at
               ) VALUES (
                   'c1', 'w', NULL, 'https://dev.azure.com/kestrel', 'Kestrel',
                   'work_item_ids', '1', '[]', '[]', 'owner', '2026-12-10T09:00:00+00:00'
               )"""
        )
        db.execute(
            """INSERT INTO project_audit (project_id, connection_id, actor, action, at)
               VALUES ('w', 'c1', 'owner', 'requirements_fetched', '2026-12-11T10:00:00+00:00')"""
        )
        db.execute(
            """INSERT INTO github_audit (project_id, slot, actor, action, at)
               VALUES ('w', 'repositories', 'peer', 'fetched', '2026-12-12T10:00:00+00:00')"""
        )
        db.execute(
            """INSERT INTO document_approvals (
                   project_id, document_type, version, reference, approver,
                   comment, document_sha256, approved_at
               ) VALUES (
                   'w', 'sad', 1, 'DCR-42', 'owner', 'Approved', 'abc',
                   '2026-12-13T10:00:00+00:00'
               )"""
        )
    events = ws.timeline("owner")
    times = [e["at"] for e in events]
    assert times == sorted(times, reverse=True)
    kinds = {e["kind"] for e in events}
    assert {"draft", "azure_fetch", "github_fetch", "approved"} <= kinds
    for event in events:
        assert set(event) == {"at", "actor", "kind", "document", "version", "summary", "detail"}


def test_version_redline_reasons_name_answer_and_revision(project) -> None:
    ws, state = project
    ws.draft("owner", "sad", "mock")
    manifest = ws.manifest("sad")
    assert manifest is not None
    ai_sec = next(s["id"] for s in manifest["sections"] if s["mode"] == "ai")
    # Ask a model question in ai_sec and answer it as peer -> ANS-1.
    path = ws.drafts_dir("sad") / "sad.manifest.json"
    for s in manifest["sections"]:
        if s["id"] == ai_sec:
            s["questions"] = [
                {"text": "Which limit applies?", "about": [], "why": "Missing", "options": []}
            ]
    path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    asked = next(q for q in ws.questions("owner")["questions"] if q["origin"] == "ai")
    ws.answer("peer", asked["id"], {"answer": "Use the 999 mL/h maximum flow limit."})
    # Also bump a cited requirement revision so we see both answer and revision causes.
    cited_id = next(
        aid
        for s in manifest["sections"]
        if s["id"] != ai_sec
        for aid in s["cited_revisions"]
        if aid.startswith("SRS-")
    )
    updated = copy.deepcopy(state["graph"])
    for item in updated["artifacts"]:
        if item["id"] == cited_id:
            old_rev = item["source"]["revision"]
            item["body"] = item["body"] + " Clarified threshold."
            item["source"]["revision"] = str(int(old_rev) + 1) if old_rev.isdigit() else "rev-2"
            item.pop("content_hash", None)
    state["graph"] = validate_graph(updated)
    second = ws.draft("owner", "sad", "mock")
    assert second["version"] == 2
    redline = ws.version_redline("owner", "sad", 2)
    assert redline["version"] == 2 and redline["has_base"] is True
    assert "reasons" in redline
    assert any(f"ANS-{asked['id']}" in r and "peer" in r for r in redline["reasons"][ai_sec])
    all_reasons = [r for items in redline["reasons"].values() for r in items]
    assert any(cited_id in r and "→" in r for r in all_reasons)
    with pytest.raises(WorkspaceError, match="not found"):
        ws.version_redline("owner", "sad", 99)


def test_changes_routes_and_page_contract(server) -> None:
    base, links, _ = server
    api = "/api/projects/design"
    with client_for(base) as client:
        login(client, links["owner"])
        listed = client.get(api + "/changes")
        assert listed.status_code == 200 and listed.json() == {"events": []}
        assert client.get(api + "/documents/sad/redline/1").status_code == 404
    page = assemble_page().decode("utf-8")
    assert "changes:" in page and "changesPage" in page
