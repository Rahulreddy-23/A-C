"""'Sign in with GitHub' against a faked GitHub: allow-list, state check, per-user token."""

import threading
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from dhf.workspace import Workspace, github
from dhf.workspace.server import make_workspace_server
from dhf.workspace.sources import WorkspaceError

APP = {"DHF_GITHUB_CLIENT_ID": "id", "DHF_GITHUB_CLIENT_SECRET": "shh"}


def test_sign_in_admits_listed_users_and_drafts_with_their_token(tmp_path, monkeypatch) -> None:
    for name, value in {**APP, "DHF_GITHUB_ALLOWED": "Alice, bob"}.items():
        monkeypatch.setenv(name, value)
    who = {"login": "alice"}
    monkeypatch.setattr(github, "sign_in", lambda app, code, url: (who["login"], "token-" + code))
    drafted: list[tuple] = []

    def draft(self, actor, doc, provider, fresh=False, github_token=None):
        drafted.append((actor, github_token))
        return {"updated": False, "version": 0, "stale": []}

    monkeypatch.setattr(Workspace, "draft", draft)
    server, links = make_workspace_server(tmp_path / "design", "design", "owner", [], port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    assert links == {"owner": base + "/"}  # no access links once GitHub sign-in is on

    def sign_in(client: httpx.Client, code: str, state: str | None = None) -> httpx.Response:
        sent = client.get("/api/github/login")
        query = parse_qs(urlsplit(sent.headers["Location"]).query)
        assert query["redirect_uri"] == [base + "/api/github/callback"]
        params = {"code": code, "state": state or query["state"][0]}
        return client.get("/api/github/callback", params=params)

    try:
        with httpx.Client(base_url=base, headers={"Origin": base}) as client:
            assert client.get("/api/session").json()["github"] is True
            assert sign_in(client, "c1", state="forged").status_code == 401
            who["login"] = "mallory"
            assert sign_in(client, "c2").status_code == 403
            assert client.get("/api/session").status_code == 401
            who["login"] = "alice"
            assert sign_in(client, "c3").headers["Location"] == "/"
            assert client.get("/api/session").json()["actor"] == "alice"
            assert client.post("/api/projects/design/documents/sdd/draft").status_code == 202
            for _ in range(100):
                if drafted:
                    break
                threading.Event().wait(0.02)
            assert drafted == [("alice", "token-c3")]
            assert client.delete("/api/session").status_code == 200
            assert client.get("/api/session").status_code == 401
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_half_configured_sign_in_refuses_to_start(monkeypatch) -> None:
    for name, value in APP.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("DHF_GITHUB_ALLOWED", "")  # never open to every GitHub account
    with pytest.raises(WorkspaceError, match="DHF_GITHUB_ALLOWED"):
        github.config()
