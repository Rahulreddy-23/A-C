"""GitHub token slots: encrypted at rest, masked in every response, read-only on the wire."""

import json
import sqlite3
import threading

import httpx
import pytest
import respx
import test_workspace
from cryptography.fernet import Fernet
from test_workspace import client_for, login, sdd_document

from dhf.ingest.github import GitHubError, GitHubReader, token_type
from dhf.llm.adapters import copilot
from dhf.workspace import Workspace
from dhf.workspace.sources import GitHubTokenInput, WorkspaceError

server, key = test_workspace.server, test_workspace.key  # shared fixtures
API = "/api/projects/design"
USER = "https://api.github.com/user"
TOKEN = "github_pat_ABCDEFGH1234"
CLASSIC = "ghp_" + "a" * 36


@pytest.fixture
def workspace(tmp_path, monkeypatch) -> Workspace:
    monkeypatch.setenv("APP_ENCRYPTION_KEY", Fernet.generate_key().decode())
    return Workspace(tmp_path / "w", "w", "owner", ["peer"])


def save(ws: Workspace, slot: str = "copilot", token: str | None = TOKEN, **more) -> dict:
    return ws.save_github("owner", GitHubTokenInput(slot=slot, token=token, **more))


def test_saved_github_token_is_encrypted_masked_and_never_returned(workspace) -> None:
    row = save(workspace, token="  " + TOKEN + "  \n")
    assert row["mask"] == "…1234" and row["token_type"] == "fine_grained"
    assert row["checked"] == {} and not row["same_as_copilot"]
    shown = json.dumps(row) + json.dumps(workspace.github_public("owner"))
    assert "ABCDEFGH" not in shown
    with workspace.database() as db:
        (stored,) = db.execute("SELECT encrypted_token FROM github_connections").fetchone()
    assert TOKEN.encode() not in stored
    assert workspace.github_token("copilot") == TOKEN
    assert [e["action"] for e in workspace.github_activity("owner")] == ["saved"]
    with pytest.raises(WorkspaceError):
        workspace.github_public("stranger")


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"token": "   "}, "Paste a token."),
        ({"token": None}, "Paste a token."),
        ({"token": "abcd"}, "Paste a GitHub token"),
        ({"api_url": "http://github.example.com/api/v3"}, "HTTPS"),
        ({"api_url": "ftp://api.github.com"}, "HTTPS"),
    ],
)
def test_blank_token_and_non_https_url_are_refused(workspace, change, message) -> None:
    with pytest.raises(WorkspaceError, match=message) as caught:
        save(workspace, **{"slot": "repositories", "token": TOKEN, **change})
    assert caught.value.status == 400
    local = GitHubTokenInput(slot="repositories", token=TOKEN, api_url="http://127.0.0.1:9/")
    assert local.validated()["api_url"] == "http://127.0.0.1:9"


def test_copilot_slot_refuses_classic_tokens(workspace) -> None:
    with pytest.raises(WorkspaceError, match=r"classic tokens \(ghp_\)") as caught:
        save(workspace, token=CLASSIC)
    assert caught.value.status == 422 and caught.value.action == "Replace token"
    assert save(workspace, slot="repositories", token=CLASSIC)["token_type"] == "classic"
    assert [token_type(t) for t in (TOKEN, CLASSIC, "gho_x", "ghu_x", "x")] == [
        "fine_grained",
        "classic",
        "oauth",
        "app_user",
        "unknown",
    ]


def test_token_test_records_login_expiry_and_scopes(workspace) -> None:
    save(workspace)
    headers = {
        "github-authentication-token-expiration": "2027-01-10 12:00:00 UTC",
        "X-OAuth-Scopes": "repo, read:org",
    }
    with respx.mock(assert_all_called=True) as wire:
        route = wire.get(USER).respond(200, json={"login": "pump-dev"}, headers=headers)
        row = workspace.test_github("owner", "copilot")
    assert route.calls.last.request.headers["Authorization"] == "Bearer " + TOKEN
    checked = row["checked"]
    # GET /user is not an organisation resource, so it cannot show SSO either way.
    assert checked["ok"] and checked["login"] == "pump-dev" and checked["sso"] is None
    assert checked["scopes"] == ["repo", "read:org"]
    assert checked["expiry"].startswith("2027-01-10") and row["expiry"].startswith("2027-01-10")
    assert [e["action"] for e in workspace.github_activity("owner")] == ["tested", "saved"]


def test_unreachable_github_keeps_the_saved_state(workspace) -> None:
    save(workspace)
    with respx.mock() as wire:
        wire.get(USER).mock(side_effect=httpx.ConnectError("down"))
        with pytest.raises(WorkspaceError) as caught:
            workspace.test_github("owner", "copilot")
    assert caught.value.status == 502
    assert (
        str(caught.value)
        == "Could not reach GitHub at https://api.github.com. Check the address and your network."
    )
    assert workspace.github_public("owner")[0]["checked"] == {}


@pytest.mark.parametrize(
    ("authorize", "kept"),
    [
        ("https://github.com/orgs/pump/sso?authorization_request=x", True),
        ("https://phish.example/orgs/pump/sso", False),
    ],
)
def test_sso_required_names_sso_and_authorize_url(workspace, authorize, kept) -> None:
    save(workspace, slot="repositories")
    with respx.mock() as wire:
        wire.get(USER).respond(403, headers={"X-GitHub-SSO": "required; url=" + authorize})
        with pytest.raises(WorkspaceError, match="needs SSO authorization") as caught:
            workspace.test_github("owner", "repositories")
    assert caught.value.status == 403 and caught.value.action == "Authorize SSO"
    assert caught.value.url == (authorize if kept else None)


def test_sso_host_check_rejects_two_label_public_suffix_collision(workspace) -> None:
    from dhf.ingest.github import site

    assert site("co.uk") == ""
    assert site("github.corp.co.uk") != site("evil.co.uk")
    save(workspace, slot="repositories", api_url="https://github.corp.co.uk/api/v3")
    with respx.mock() as wire:
        wire.get("https://github.corp.co.uk/api/v3/user").respond(
            403, headers={"X-GitHub-SSO": "required; url=https://evil.co.uk/orgs/pump/sso"}
        )
        with pytest.raises(WorkspaceError, match="needs SSO authorization") as caught:
            workspace.test_github("owner", "repositories")
    assert caught.value.url is None


def test_rate_limit_and_revoked_token_explain_themselves(workspace) -> None:
    save(workspace)
    limited = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1800000000"}
    with respx.mock() as wire:
        wire.get(USER).respond(403, headers=limited)
        with pytest.raises(WorkspaceError, match="rate limit reached; try again after") as caught:
            workspace.test_github("owner", "copilot")
        assert caught.value.status == 429
        wire.get(USER).respond(401)
        with pytest.raises(WorkspaceError, match="invalid, expired or revoked") as caught:
            workspace.test_github("owner", "copilot")
    assert caught.value.status == 401 and caught.value.action == "Replace token"


def test_github_reader_refuses_writes() -> None:
    reader = GitHubReader("https://api.github.com", TOKEN)
    with respx.mock(assert_all_called=False) as wire:
        route = wire.post(USER).respond(200)
        with pytest.raises(GitHubError, match="read-only"):
            reader.client.post(USER)
    assert not route.called


def test_reused_copilot_token_only_goes_to_the_copilot_api(workspace) -> None:
    save(workspace)
    row = save(
        workspace,
        slot="repositories",
        token=None,
        same_as_copilot=True,
        api_url="https://collector.example",
    )
    assert row["api_url"] == "https://api.github.com"
    with respx.mock(assert_all_called=True) as wire:  # an unmatched host fails the test
        route = wire.get(USER).respond(200, json={"login": "pump-dev"})
        workspace.test_github("owner", "repositories")
    assert route.called


def test_undecryptable_token_never_blocks_drafting(server, monkeypatch) -> None:
    base, links, _ = server
    monkeypatch.setattr(Workspace, "draft", lambda *args, **kwargs: {"updated": True, "version": 1})
    with client_for(base) as client:
        login(client, links["owner"])
        assert client.post(API + "/github/copilot", json={"token": TOKEN}).status_code == 200
        assert client.post(API + "/ai", json={"provider": "copilot"}).status_code == 200
        monkeypatch.setenv("APP_ENCRYPTION_KEY", Fernet.generate_key().decode())
        assert client.post(f"{API}/documents/sad/draft", json={}).status_code == 503
        assert client.post(API + "/ai", json={"provider": "mock"}).status_code == 200
        started = client.post(f"{API}/documents/sad/draft", json={})  # offline rules need no token
        assert started.status_code == 202, started.text


def test_repositories_slot_can_reuse_the_copilot_token(workspace) -> None:
    with pytest.raises(WorkspaceError, match="Save the Copilot token first"):
        save(workspace, slot="repositories", token=None, same_as_copilot=True)
    save(workspace)
    row = save(workspace, slot="repositories", token=None, same_as_copilot=True)
    assert row["same_as_copilot"] and row["mask"] == "…1234"
    assert workspace.github_token("repositories") == TOKEN
    with pytest.raises(WorkspaceError, match="Only the repositories token"):
        save(workspace, token=None, same_as_copilot=True)
    workspace.remove_github("owner", "copilot")
    assert workspace.github_token("repositories") is None
    assert workspace.github_token("copilot") is None


def test_check_copilot_reports_login_and_allowance(workspace, monkeypatch) -> None:
    allowance = {
        "premium_interactions": {
            "included": 300,
            "used": 12,
            "remaining_percent": 96.0,
            "unlimited": False,
            "overage": 0,
            "reset": "2027-01-01",
        }
    }
    monkeypatch.setattr(copilot, "copilot_login", lambda token: "pump-dev")
    monkeypatch.setattr(copilot, "copilot_allowance", lambda token: allowance)
    with pytest.raises(WorkspaceError, match="Save the Copilot token first"):
        workspace.check_copilot("owner")
    save(workspace)
    result = workspace.check_copilot("owner")["checked"]["copilot"]
    assert result["ok"] and result["login"] == "pump-dev"
    assert result["allowance"] == allowance
    assert set(result["allowance"]["premium_interactions"]) == {
        "included",
        "used",
        "remaining_percent",
        "unlimited",
        "overage",
        "reset",
    }

    def offline(token: str) -> dict:
        raise ValueError("Could not reach GitHub Copilot (ConnectError)")

    monkeypatch.setattr(copilot, "copilot_allowance", offline)
    result = workspace.check_copilot("owner")["checked"]["copilot"]
    assert result["ok"] and result["allowance"] is None  # an allowance read never blocks
    monkeypatch.setattr(copilot, "copilot_login", offline)
    with pytest.raises(WorkspaceError, match="Could not reach GitHub Copilot") as caught:
        workspace.check_copilot("owner")
    assert caught.value.status == 422


def test_uploads_redact_saved_github_tokens(workspace) -> None:
    save(workspace)
    upload = workspace.upload("owner", "sdd", "existing_sdd", "unit.docx", sdd_document("u", TOKEN))
    assert upload["redactions"] >= 1
    assert "ABCDEFGH" not in json.dumps(workspace.state("owner", "sdd"))


def test_github_routes_never_return_the_token(server) -> None:
    base, links, _ = server
    with respx.mock() as wire, client_for(base) as client:
        wire.route(host="127.0.0.1").pass_through()
        wire.get(USER).respond(200, json={"login": "pump-dev"})
        login(client, links["owner"])
        assert client.post(API + "/github/copilot", json={"token": " "}).status_code == 400
        saved = client.post(API + "/github/copilot", json={"token": TOKEN})
        assert saved.status_code == 200 and saved.json()["mask"] == "…1234"
        tested = client.post(API + "/github/copilot/test")
        assert tested.status_code == 200 and tested.json()["checked"]["login"] == "pump-dev"
        project = client.get(API).json()["provenance"]  # feeds the AI chip and the sidebar
        assert project["ai_login"] == "pump-dev"
        assert [(g["slot"], g["mask"]) for g in project["github"]] == [("copilot", "…1234")]
        settings = client.get(API + "/settings").json()
        assert [row["slot"] for row in settings["github"]] == ["copilot"]
        assert [e["action"] for e in settings["github_audit"]] == ["tested", "saved"]
        assert client.post(API + "/github/repositories/check").status_code == 404
        assert client.delete(API + "/github/copilot").status_code == 200
        assert client.get(API + "/settings").json()["github"] == []
    assert "ABCDEFGH" not in saved.text + tested.text + json.dumps(settings) + json.dumps(project)


def test_ai_provider_switch_and_token_precedence(server, monkeypatch) -> None:
    base, links, _ = server
    monkeypatch.setenv("DHF_PROVIDER", "mock")  # the server default is Copilot
    seen = []

    def fake_draft(self, actor, doc, provider, fresh=False, github_token=None) -> dict:
        seen.append((provider, github_token))
        return {"updated": True, "version": 1, "stale": [], "redrafted": False}

    monkeypatch.setattr(Workspace, "draft", fake_draft)
    with client_for(base) as client:
        login(client, links["owner"])
        ai = client.get(API + "/settings").json()["ai"]
        assert ai["provider"] == "mock" and ai["source"] == "environment"
        assert ai["identity"] == {"kind": "none", "mask": None, "login": None}
        refused = client.post(API + "/ai", json={"provider": "copilot"})
        assert refused.status_code == 422 and refused.json()["action"] == "Open GitHub"
        assert client.post(API + "/ai", json={"provider": "openai"}).status_code == 400
        assert client.post(API + "/github/copilot", json={"token": TOKEN}).status_code == 200
        assert client.post(API + "/ai", json={"provider": "copilot"}).status_code == 200
        ai = client.get(API + "/settings").json()["ai"]
        assert ai["provider"] == "copilot" and ai["source"] == "project"
        assert ai["choices"] == ["mock", "copilot"]
        assert ai["identity"] == {"kind": "project_token", "mask": "…1234", "login": None}
        assert client.get(API).json()["provenance"]["provider"] == "copilot"
        assert client.post(f"{API}/documents/sad/draft", json={}).status_code == 202
        for _ in range(100):
            if seen:
                break
            threading.Event().wait(0.02)
    assert seen == [("copilot", TOKEN)]
    assert "ABCDEFGH" not in json.dumps(ai)


def test_copilot_model_is_saved_per_project_and_used_for_ai_review(server, monkeypatch) -> None:
    base, links, _ = server
    seen = []
    listed = [{"id": "fusion:standard", "name": "Auto · Standard", "enabled": True, "note": ""}]

    def fake_review(self, actor, doc, llm) -> dict:
        seen.append((llm.model_for(), llm.model_for("analytical")))
        return {"edits": 0}

    monkeypatch.setattr(Workspace, "ai_review", fake_review)
    monkeypatch.setattr(copilot, "copilot_models", lambda token=None: listed)
    with client_for(base) as client:
        login(client, links["owner"])
        assert client.post(API + "/github/copilot", json={"token": TOKEN}).status_code == 200
        chosen = client.post(API + "/ai", json={"provider": "copilot", "model": "fusion:high"})
        assert chosen.status_code == 200 and chosen.json()["model"] == "fusion:high"
        # Switching AI off and on again keeps the chosen model.
        client.post(API + "/ai", json={"provider": "mock"})
        assert client.post(API + "/ai", json={"provider": "copilot"}).json()["model"] == (
            "fusion:high"
        )
        for bad in (
            {"provider": "copilot", "model": "no spaces!"},
            {"provider": "mock", "model": "fusion:high"},
            {"provider": "copilot", "model": 5},
        ):
            assert client.post(API + "/ai", json=bad).status_code == 400
        assert client.get(API + "/ai/models").json() == {"models": listed}
        assert client.post(f"{API}/documents/sdd/existing/ai-review").status_code == 202
        for _ in range(100):
            if seen:
                break
            threading.Event().wait(0.02)
    assert seen == [("fusion:high", "fusion:high")]


def test_model_can_change_on_this_machines_copilot_sign_in(server, monkeypatch) -> None:
    base, links, _ = server
    monkeypatch.delenv("DHF_PROVIDER", raising=False)  # the workspace default: Copilot
    with client_for(base) as client:
        login(client, links["owner"])
        chosen = client.post(API + "/ai", json={"provider": "copilot", "model": "fusion:high"})
        assert chosen.status_code == 200 and chosen.json()["model"] == "fusion:high"
        # Switching Copilot on still needs a token.
        client.post(API + "/ai", json={"provider": "mock"})
        refused = client.post(API + "/ai", json={"provider": "copilot", "model": "fusion:high"})
        assert refused.status_code == 422


def test_workspace_from_before_the_model_picker_gains_the_column(tmp_path) -> None:
    root = tmp_path / "old"
    root.mkdir()
    with sqlite3.connect(root / "workspace.sqlite") as db:
        db.execute(
            "CREATE TABLE project_settings (project_id TEXT PRIMARY KEY, ai_provider TEXT NOT NULL)"
        )
        db.execute("INSERT INTO project_settings VALUES ('old', 'copilot')")
    workspace = Workspace(root, "old", "owner", [])
    assert workspace.ai_provider() == "copilot" and workspace.ai_model() is None
    workspace.set_ai_provider("owner", "copilot", signed_in=True, model="gpt-x.1")
    assert workspace.ai_model() == "gpt-x.1"
