"""Repositories as project evidence: read with GET only, pinned, linked at graph build."""

import json
import sqlite3
from contextlib import closing

import pytest
import respx
import test_workspace
from cryptography.fernet import Fernet
from test_knowledge import COMMITS, FILES, PULLS, SHA, tarball
from test_workspace import WIT, client_for, connection_input, item, login

from dhf.generate.knowledge import KNOWLEDGE_PARAM
from dhf.workspace import Workspace, knowledge_mapping
from dhf.workspace.insights import requirement_trace
from dhf.workspace.sources import (
    ConnectionInput,
    GitHubTokenInput,
    ProjectInput,
    RepoInput,
    WorkspaceError,
)

server, key = test_workspace.server, test_workspace.key  # shared fixtures
TOKEN = "github_pat_KNOWLEDGE0000abcd"
REPO = "kestrel-dev/pump"
GH = "https://api.github.com/repos/" + REPO
CODELOAD = f"https://codeload.github.com/{REPO}/legacy.tar.gz/{SHA}?token=short-lived"
SOURCE = {
    **FILES,
    "kestrel/settings.py": f'# Implements: AB#1\nTOKEN = "{TOKEN}"\n'.encode(),
}
GITHUB_COMMITS = [
    {
        "sha": c["sha"],
        "html_url": c["url"],
        "commit": {
            "message": c["message"].replace("AB#1013", "AB#1"),
            "committer": {"date": "2026-12-01T00:00:00Z"},
        },
    }
    for c in COMMITS
]


@pytest.fixture
def workspace(tmp_path, monkeypatch) -> Workspace:
    monkeypatch.setenv("APP_ENCRYPTION_KEY", Fernet.generate_key().decode())
    ws = Workspace(tmp_path / "w", "w", "owner", ["peer"])
    ws.save_github("owner", GitHubTokenInput(slot="repositories", token=TOKEN))
    return ws


def github(wire: respx.MockRouter, files: dict[str, bytes] = SOURCE) -> dict:
    """GitHub as the reader sees it: repo, branch head, tarball redirect, commits and PRs."""
    wire.get(GH).respond(
        json={"full_name": REPO, "html_url": "https://github.com/" + REPO, "default_branch": "main"}
    )
    wire.get(GH + "/commits/main").respond(json={"sha": SHA})
    wire.get(GH + f"/tarball/{SHA}").respond(302, headers={"Location": CODELOAD})
    download = wire.get(CODELOAD).respond(200, content=tarball(files))
    wire.get(url__regex=GH + r"/commits\?.*").respond(
        json=GITHUB_COMMITS, headers={"X-RateLimit-Remaining": "4870"}
    )
    wire.get(GH + "/commits/" + COMMITS[0]["sha"]).respond(
        json={"files": [{"filename": "kestrel/alarm_latch.py"}]}
    )
    wire.get(GH + "/commits/" + COMMITS[2]["sha"]).respond(json={"files": []})
    wire.get(url__regex=GH + r"/pulls\?.*").respond(
        json=[
            {
                "number": p["number"],
                "title": p["title"],
                "body": p["body"],
                "head": {"ref": p["head"], "sha": p["revision"]},
                "state": "closed" if p["state"] != "open" else "open",
                "merged_at": "2026-12-02T00:00:00Z" if p["state"] == "merged" else None,
                "html_url": p["url"],
                "merge_commit_sha": p["revision"],
            }
            for p in PULLS
        ]
    )
    wire.get(url__regex=GH + r"/pulls/7/files.*").respond(json=[{"filename": "web/status.ts"}])
    return {"download": download}


def requirements(ws: Workspace, wire: respx.MockRouter) -> None:
    """Azure DevOps item 1 (ADO-1), which records a GitHub commit link of its own."""
    wire.get(WIT + "/workitemtypes").respond(json={"value": []})
    linked = item(1, "User Story", "<p>Alarms latch.</p>")
    linked["relations"] = [
        {"rel": "ArtifactLink", "url": "vstfs:///GitHub/Commit/9f1c%2F" + COMMITS[1]["sha"]}
    ]
    wire.post(WIT + "/workitemsbatch").respond(json={"value": [linked]})
    saved = ws.save_connection("owner", ConnectionInput(**connection_input(query_value="1")))
    ws.fetch_or_test("owner", saved["id"], "sad", fetch=True)


def test_fetch_reads_pinned_commit_and_reports(workspace) -> None:
    workspace.add_repo("owner", RepoInput(repo=f"https://github.com/{REPO}.git"))
    with respx.mock(assert_all_called=True) as wire:
        calls = github(wire)
        fetched = workspace.fetch_repo("owner", REPO)
    assert (fetched["repo"], fetched["branch"], fetched["sha"]) == (REPO, "", SHA)
    assert fetched["fetched"]["branch"] == "main"  # no branch set: the default was read
    report = fetched["report"]
    assert report["files_read"] == 6 and report["skipped"]["too_large"] == 1
    assert report["rate_remaining"] == 4870 and report["caps"] == []
    assert report["redactions"] >= 1
    # The download address carries its own grant: the token never goes to codeload.
    assert "authorization" not in calls["download"].calls.last.request.headers
    with closing(sqlite3.connect(workspace.root / "workspace.sqlite")) as db:
        stored = json.dumps(db.execute("SELECT * FROM knowledge_fetches").fetchall())
    with closing(sqlite3.connect(workspace.root / "knowledge.sqlite")) as db:
        indexed = json.dumps(db.execute("SELECT * FROM chunks").fetchall())
        hits = db.execute("SELECT artifact FROM chunks WHERE chunks MATCH 'latched'").fetchall()
    assert "KNOWLEDGE0000" not in stored + indexed
    assert ("CODE:kestrel-dev/pump/kestrel/alarm_latch.py",) in hits
    assert [r["repo"] for r in workspace.repos("owner")] == [REPO]


def test_links_resolve_against_later_requirements(workspace) -> None:
    workspace.add_repo("owner", RepoInput(repo=REPO))
    before = workspace.graph("owner", "sad")
    assert before == {"artifacts": [], "links": []}  # nothing read yet: nothing changes
    with respx.mock() as wire:
        github(wire)
        workspace.fetch_repo("owner", REPO)
    alone = workspace.graph("owner", "sad")
    assert any(a["type"] == "code_file" for a in alone["artifacts"])
    assert not [e for e in alone["links"] if e["type"] == "implements"]
    with respx.mock() as wire:
        requirements(workspace, wire)
    graph = workspace.graph("owner", "sad")
    found = {(e["src"], e["dst"]): e["evidence"] for e in graph["links"]}
    assert found[("CODE:kestrel-dev/pump/kestrel/settings.py", "ADO-1")].startswith(
        "kestrel/settings.py:1"
    )
    assert (
        found[("COMMIT:kestrel-dev/pump@c1aaaaa", "ADO-1")]
        == "commit message: " + (GITHUB_COMMITS[0]["commit"]["message"])
    )
    assert found[("COMMIT:kestrel-dev/pump@c2bbbbb", "ADO-1")] == "Azure DevOps link on ADO-1"
    requirement = next(a for a in graph["artifacts"] if a["id"] == "ADO-1")
    assert "implements:code_file" in requirement["attributes"]["link_classes"]
    code = next(c for c in requirement_trace(graph)["coverage"] if c["id"] == "code")
    assert code["assessable"] and code["covered"] == 1
    listed = workspace.repos("owner")[0]
    assert listed["links"] >= 3 and "AB#4040" in [u["token"] for u in listed["unknown"]]


def test_no_repos_leaves_graph_unchanged(workspace) -> None:
    with respx.mock() as wire:
        requirements(workspace, wire)
    graph = workspace.graph("owner", "sad")
    requirement = next(a for a in graph["artifacts"] if a["id"] == "ADO-1")
    assert "implements:code_file" not in requirement["attributes"]["link_classes"]
    code = next(c for c in requirement_trace(graph)["coverage"] if c["id"] == "code")
    assert not code["assessable"]


def test_tarball_over_cap_and_missing_repo_are_explained(workspace, monkeypatch) -> None:
    workspace.add_repo("owner", RepoInput(repo=REPO))
    small = {**knowledge_mapping(), "max_tarball_bytes": 100}
    monkeypatch.setattr("dhf.workspace.knowledge_mapping", lambda: small)
    with (
        respx.mock(assert_all_called=False) as wire,
        pytest.raises(WorkspaceError, match="larger than"),
    ):
        github(wire)
        workspace.fetch_repo("owner", REPO)
    with respx.mock() as wire, pytest.raises(WorkspaceError, match="not found, or this token"):
        wire.get(GH).respond(404)
        workspace.fetch_repo("owner", REPO)
    assert workspace.repos("owner")[0]["fetched"] is None


def test_repo_input_is_validated(workspace) -> None:
    for bad in ("pump", "a/b/c", "../x/y"):
        with pytest.raises(WorkspaceError, match="owner/name"):
            workspace.add_repo("owner", RepoInput(repo=bad))
    with pytest.raises(WorkspaceError, match="branch"):
        workspace.add_repo("owner", RepoInput(repo=REPO, branch="main..evil"))
    saved = workspace.add_repo("owner", RepoInput(repo=REPO, paths=["/kestrel/", "web"]))
    assert saved["paths"] == ["kestrel", "web"]


def test_repo_routes_never_return_tokens(server) -> None:
    base, links, _ = server
    api = "/api/projects/design"
    with respx.mock() as wire, client_for(base) as client:
        wire.route(host="127.0.0.1").pass_through()
        github(wire)
        login(client, links["owner"])
        client.post(api + "/github/repositories", json={"token": TOKEN})
        assert client.post(api + "/github/repos", json={"repo": "pump"}).status_code == 400
        added = client.post(api + "/github/repos", json={"repo": REPO})
        assert added.status_code == 200, added.text
        fetched = client.post(f"{api}/github/repos/{REPO}/fetch")
        assert fetched.status_code == 200, fetched.text
        listed = client.get(api + "/github/repos").json()
        assert listed["repos"][0]["sha"] == SHA
        graph = client.get(api + "/traceability/graph")
        assert graph.status_code == 200
        shown = graph.json()
        assert any(n["type"] == "code_file" for n in shown["nodes"]) and set(shown) == {
            "nodes",
            "links",
            "chains",
        }
        assert client.delete(f"{api}/github/repos/{REPO}").status_code == 200
        assert client.get(api + "/github/repos").json()["repos"] == []
    assert "KNOWLEDGE0000" not in added.text + fetched.text + json.dumps(listed) + graph.text


def test_drafts_and_redrafts_get_code_context(workspace, monkeypatch) -> None:
    workspace.add_repo("owner", RepoInput(repo=REPO))
    with respx.mock() as wire:
        github(wire)
        workspace.fetch_repo("owner", REPO)
        requirements(workspace, wire)
    workspace.save_details("owner", ProjectInput(name="Pump", release="1.1"))
    seen: list[dict] = []

    def generate(doc, graph, params, provider, out, llm):
        seen.append(params)
        return {"manifest": {"doc_version": 1}, "markdown": ""}

    def regenerate(graph, manifest, markdown, report, out, llm):
        seen.append(manifest["params"])
        return {"manifest": {"doc_version": 2}}

    monkeypatch.setattr("dhf.workspace.generate_document", generate)
    monkeypatch.setattr("dhf.workspace.regenerate", regenerate)
    workspace.draft("owner", "sad", "mock")
    stale = {"sections": [{"id": "purpose", "status": "stale"}]}
    monkeypatch.setattr("dhf.workspace.impact", lambda graph, manifest: stale)
    monkeypatch.setattr(
        Workspace, "manifest", lambda self, doc: {"params": {"release": "1.1"}, "doc_version": 1}
    )
    drafts = workspace.drafts_dir("sad")
    drafts.mkdir(parents=True, exist_ok=True)
    (drafts / "sad.md").write_text("# SAD\n", encoding="utf-8", newline="\n")
    workspace.draft("owner", "sad", "mock")
    index = str(workspace.root / "knowledge.sqlite")
    assert [p.get(KNOWLEDGE_PARAM) for p in seen] == [index, index]


def test_removing_a_repository_while_it_is_read_leaves_nothing(workspace, monkeypatch) -> None:
    import dhf.workspace

    workspace.add_repo("owner", RepoInput(repo=REPO))
    real = dhf.workspace.build_knowledge

    def racing(*args, **kwargs):
        workspace.remove_repo("owner", REPO)  # someone selects Remove during the read
        return real(*args, **kwargs)

    monkeypatch.setattr("dhf.workspace.build_knowledge", racing)
    with respx.mock(assert_all_called=False) as wire:
        github(wire)
        with pytest.raises(WorkspaceError, match="removed"):
            workspace.fetch_repo("owner", REPO)
    assert workspace.repos("owner") == []
    assert workspace.knowledge_params() == {}
    graph = workspace.project_graph("owner")
    assert not [a for a in graph["artifacts"] if a["type"] == "code_file"]


def test_removed_repository_text_is_overwritten(workspace) -> None:
    workspace.add_repo("owner", RepoInput(repo=REPO))
    with workspace.index() as index:  # a repository large enough to span many pages
        index.executemany(
            "INSERT INTO chunks(chunk_id, artifact, repo, lines, text) VALUES (?,?,?,?,?)",
            [
                (f"c{n}", "CODE:x", REPO, "1-60", f"def latched_{n}(): ...\n" * 120)
                for n in range(60)
            ],
        )
    path = workspace.root / "knowledge.sqlite"
    assert b"def latched_7" in path.read_bytes()
    workspace.remove_repo("owner", REPO)
    assert b"def latched_" not in path.read_bytes()


def test_renamed_repository_does_not_collide_or_500(workspace) -> None:
    # Adding different casings updates the existing entry rather than colliding.
    workspace.add_repo("owner", RepoInput(repo="Kestrel-Dev/Pump"))
    workspace.add_repo("owner", RepoInput(repo="kestrel-dev/pump"))
    assert len(workspace.repos("owner")) == 1
    # Adding both old and new names before a transfer/rename must merge cleanly on fetch.
    workspace.add_repo("owner", RepoInput(repo="old-org/pump"))
    with respx.mock(assert_all_called=False) as wire:
        github(wire)
        wire.get("https://api.github.com/repos/old-org/pump").respond(
            200,
            json={
                "full_name": REPO,
                "default_branch": "main",
                "html_url": f"https://github.com/{REPO}",
            },
        )
        fetched = workspace.fetch_repo("owner", "old-org/pump")
    assert fetched["repo"] == REPO
    assert [r["repo"] for r in workspace.repos("owner")] == [REPO]


def test_repository_fetch_activity_names_the_repository(workspace) -> None:
    workspace.add_repo("owner", RepoInput(repo=REPO))
    with respx.mock() as wire:
        github(wire)
        workspace.fetch_repo("owner", REPO)
    actions = [e["action"] for e in workspace.github_activity("owner")]
    assert f"fetched:{REPO}" in actions
