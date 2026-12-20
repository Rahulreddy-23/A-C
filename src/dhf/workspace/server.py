"""Browser workspace and project API served only on the local loopback interface."""

import csv
import hmac
import html
import io
import json
import re
import secrets
import sqlite3
import sys
import threading
import traceback
from contextlib import closing
from http.cookies import CookieError, SimpleCookie
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote, urlsplit

from pydantic import ValidationError

from dhf.config import setting
from dhf.llm import LLM
from dhf.render.explorer import create_explorer, evidence_findings, explorer_payload
from dhf.serve import LocalServer, LoopbackHandler
from dhf.trace import results_summary
from dhf.workspace import Workspace, github
from dhf.workspace.insights import dashboard, review_items
from dhf.workspace.page import assemble_page
from dhf.workspace.sources import (
    ConnectionInput,
    GitHubTokenInput,
    ProjectInput,
    RepoInput,
    WorkspaceError,
    now,
)
from dhf.workspace.uploads import ALLOWED_TYPES, MAX_FILE_BYTES

USED_LINK = (
    "This access link was already used, or the workspace restarted. Open the newest link"
    " shown in the window running dhf serve, or press Ctrl+C there and start it again."
)
NOT_SIGNED_IN = "Open the access link shown in the window running dhf serve to sign in."
GITHUB_SIGN_IN = "Sign in with GitHub to open this workspace."
ROUTE = re.compile(r"/api/projects/([a-zA-Z0-9_-]{1,64})(/[^?#]*)?")
JSON_LIMIT = 96 * 1024
CID = r"[0-9a-f]{32}"
# The workspace reviews with AI unless a project or .env chooses Offline rules (mock).
DEFAULT_PROVIDER = "copilot"
DOWNLOADS = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".md": "text/markdown; charset=utf-8",
}


def project_id_for(name: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48] or "project"
    candidate, n = base, 2
    while candidate in taken:
        candidate, n = f"{base}-{n}", n + 1
    return candidate


def light(document: dict) -> dict:
    """A document row without its section claims and evidence, for lists and the dashboard."""
    draft = document["draft"]
    if draft is None:
        return document
    keep = ("version", "generated_at", "model", "readiness", "docx", "redline", "changed_sections")
    return {
        **document,
        "draft": {**{k: draft[k] for k in keep}, "sections": len(draft["sections"])},
    }


def cell_text(value: object) -> str:
    """Spreadsheet-safe text: source titles must never run as formulas."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def error_page(status: int, message: str) -> bytes:
    """Readable self-contained HTML error page for non-API browser paths (no external assets)."""
    safe = html.escape(message)
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>Error {status} · DHF Automation</title>"
        "<style>body{font:15px/1.5 -apple-system,Segoe UI,system-ui,sans-serif;"
        "max-width:560px;margin:64px auto;padding:0 20px;color:#14212f;background:#f4f6f9}"
        ".card{background:#fff;border:1px solid #d9e0e8;border-radius:8px;padding:24px}"
        "h1{font-size:20px;margin:0 0 8px}p{margin:0 0 16px;color:#56657a}"
        "a{color:#04589c;font-weight:600}</style></head><body><div class='card'>"
        f"<h1>Error {status}</h1><p>{safe}</p>"
        '<a href="/">Return to workspace</a></div></body></html>'
    ).encode()


def make_workspace_server(
    root: Path, project_id: str, owner: str, members: list[str], port: int = 8765
) -> tuple[ThreadingHTTPServer, dict[str, str]]:
    app = github.config()
    if app:  # the username list is who may sign in, so it is also who is a member
        members = list(dict.fromkeys([*members, *app["allowed"]]))
    first = Workspace(root, project_id, owner, members)
    projects: dict[str, Workspace] = {project_id: first}
    # With GitHub sign-in on, there are no access links: everyone is a GitHub account.
    grants = {} if app else {secrets.token_urlsafe(32): actor for actor in (owner, *members)}
    sessions: dict[str, str] = {}
    tokens: dict[str, str] = {}  # GitHub user tokens: memory only, gone on restart
    jobs: dict[tuple[str, str], dict] = {}
    lock, drafting = threading.Lock(), threading.Lock()
    cookie_name = "dhf_session_" + secrets.token_hex(8)
    page = assemble_page()

    def discover() -> dict[str, Path]:
        """Workspaces this owner started, side by side with the first project's folder."""
        found = {}
        for path in sorted(root.parent.glob("*/workspace.sqlite")):
            try:
                with closing(sqlite3.connect(path)) as db:
                    row = db.execute("SELECT id, owner FROM projects").fetchone()
            except sqlite3.Error:
                continue  # not a readable workspace; never let one folder hide the rest
            if row and row[1] == owner:
                found[row[0]] = path.parent
        found[project_id] = root
        return found

    def open_project(pid: str) -> Workspace:
        with lock:
            if pid in projects:
                return projects[pid]
        path = discover().get(pid)
        if path is None:
            raise WorkspaceError(404, "Project route not found.")
        workspace = Workspace(path, pid, owner, members)
        with lock:
            return projects.setdefault(pid, workspace)

    def project_list(actor: str) -> list[dict]:
        """Every project with its documents' stages, for the projects dashboard."""
        rows = []
        for pid in discover():
            workspace = open_project(pid)
            details = workspace.details()
            documents = [
                {
                    "type": d["type"],
                    "stage": d["stage"],
                    "future": d["future"],
                    "version": d["draft"]["version"] if d["draft"] else None,
                    "blockers": len(d["draft"]["readiness"]["blockers"]) if d["draft"] else 0,
                    "approval": d["approvals"][0]["reference"] if d["approvals"] else None,
                }
                for d in workspace.documents(actor)
            ]
            provenance = workspace.provenance()
            rows.append(
                {
                    **details,
                    "name": details.get("name") or pid,
                    "documents": documents,
                    "fetched_at": provenance["fetched_at"],
                    "uploads": provenance["uploads"],
                }
            )
        return rows

    def provider_token(workspace: Workspace, actor: str) -> tuple[str, str | None]:
        provider = workspace.ai_provider() or setting("DHF_PROVIDER") or DEFAULT_PROVIDER
        with lock:
            signed_in = tokens.get(actor)
        # The person's GitHub sign-in, else the project's visible Copilot token, else .env.
        # Decrypted before the lock is taken, so a bad key cannot leave drafting locked.
        token = signed_in or (workspace.github_token("copilot") if provider == "copilot" else None)
        return provider, token

    def start_job(key: tuple[str, str], provider: str, what: str, task) -> dict:
        """One AI job at a time across the workspace; the page polls its state."""
        if not drafting.acquire(blocking=False):
            raise WorkspaceError(409, f"Another {what} is running. Try again when it ends.")
        job = {"state": "running", "provider": provider, "started_at": now()}
        with lock:
            jobs[key] = job

        def work() -> None:
            try:
                outcome = {"state": "done", "result": task()}
            except WorkspaceError as error:
                outcome = {"state": "failed", "error": str(error), "action": error.action}
            except ValidationError:
                error = "The saved evidence did not validate. Fetch or upload the inputs again."
                outcome = {"state": "failed", "error": error}
            except ValueError as error:  # data errors and the AI data guard name the cause
                outcome = {"state": "failed", "error": str(error)}
            except Exception as error:
                # Type and location only: an exception message could carry source text.
                where = traceback.extract_tb(error.__traceback__)[-1]
                place = f"{Path(where.filename).name}:{where.lineno}"
                print(f"{what} failed: {type(error).__name__} at {place}", file=sys.stderr)
                outcome = {"state": "failed", "error": f"The {what} failed. Check inputs and AI."}
            finally:
                drafting.release()
            with lock:
                job.update(outcome, finished_at=now())

        threading.Thread(target=work, daemon=True).start()
        with lock:
            return dict(job)

    def start_draft(pid: str, workspace: Workspace, actor: str, doc: str, fresh: bool) -> dict:
        workspace.document(doc)
        provider, token = provider_token(workspace, actor)
        return start_job(
            (pid, doc),
            provider,
            "draft",
            lambda: workspace.draft(actor, doc, provider, fresh, token),
        )

    def start_ai_review(pid: str, workspace: Workspace, actor: str, doc: str) -> dict:
        workspace.document(doc)
        provider, token = provider_token(workspace, actor)
        if provider == "mock":
            raise WorkspaceError(
                422, "AI is off for this project. Choose GitHub Copilot in Settings.", "Settings"
            )
        return start_job(
            (pid, doc + ":ai-review"),
            provider,
            "AI review",
            lambda: workspace.ai_review(
                actor,
                doc,
                LLM(provider, github_token=token, model=workspace.copilot_model(provider)),
            ),
        )

    def ai_settings(workspace: Workspace, actor: str) -> dict:
        chosen = workspace.ai_provider()
        provider = chosen or setting("DHF_PROVIDER") or DEFAULT_PROVIDER
        llm = LLM(provider, model=workspace.copilot_model(provider))
        with lock:
            signed_in = tokens.get(actor)
        saved = workspace.github_public(actor)
        project = next((r for r in saved if r["slot"] == "copilot"), None)
        environment = setting("COPILOT_GITHUB_TOKEN")
        if signed_in:  # with GitHub sign-in on, the actor is the GitHub login
            identity = {"kind": "github_sign_in", "mask": "…" + signed_in[-4:], "login": actor}
        elif project and project["mask"]:
            login = project["checked"].get("login")
            identity = {"kind": "project_token", "mask": project["mask"], "login": login}
        elif environment:
            identity = {"kind": "environment", "mask": "…" + environment[-4:], "login": None}
        else:
            identity = {"kind": "none", "mask": None, "login": None}
        return {
            "provider": provider,
            "github": [
                {k: row[k] for k in ("slot", "mask", "expiry", "checked", "same_as_copilot")}
                for row in saved
            ],
            "source": "project" if chosen else "environment",
            "choices": ["mock", "copilot"],
            "identity": identity,
            "model": llm.model,
        }

    class Handler(LoopbackHandler):
        def do_GET(self) -> None:
            self.dispatch()

        def do_POST(self) -> None:
            self.dispatch()

        def do_DELETE(self) -> None:
            self.dispatch()

        def fail(
            self,
            status: int,
            message: str,
            action: str | None = None,
            url: str | None = None,
            with_action: bool = False,
        ) -> None:
            req_path = urlsplit(self.path).path
            if self.command == "GET" and (
                not req_path.startswith("/api/") or req_path == "/api/github/callback"
            ):
                return self.reply(status, error_page(status, message), "text/html; charset=utf-8")
            body: dict[str, object] = {"error": message}
            if with_action or action is not None:
                body["action"] = action
            if url:
                body["url"] = url
            self.json(status, body)

        def dispatch(self) -> None:
            host = self.headers.get("Host")
            if host not in self.allowed():
                return self.fail(403, "Unexpected host.")
            if self.command != "GET" and self.headers.get("Origin") != f"http://{host}":
                return self.fail(403, "Request must come from this workspace page.")
            try:
                self.route()
            except WorkspaceError as error:
                self.fail(error.status, str(error), error.action, error.url, with_action=True)
            except ValidationError as error:
                field = next((str(e["loc"][0]) for e in error.errors() if e.get("loc")), "")
                named = f"Check the {field.replace('_', ' ')} field." if field else ""
                self.fail(400, named or "Check the connection or input fields.")
            except (UnicodeError, json.JSONDecodeError):
                self.fail(400, "Check the connection or input fields.")
            except Exception:
                self.fail(500, "Could not process this workspace request.")

        def read_body(self, content_type: str, limit: int) -> bytes:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise WorkspaceError(400, "Invalid request length.") from None
            if length < 0 or self.headers.get("Transfer-Encoding"):
                raise WorkspaceError(400, "Invalid request length.")
            if length > limit:
                raise WorkspaceError(413, "Input exceeds the size limit.")
            if length and self.headers.get_content_type() != content_type:
                raise WorkspaceError(415, "Unsupported request format.")
            return self.rfile.read(length) if length else b""

        def json_body(self) -> dict:
            raw = self.read_body("application/json", JSON_LIMIT)
            result = json.loads(raw) if raw else {}
            if not isinstance(result, dict):
                raise WorkspaceError(400, "Expected a JSON object.")
            return result

        def login(self) -> None:
            grant = self.headers.get("Authorization", "").removeprefix("Bearer ")
            with lock:
                actor = grants.pop(grant, None)
                if actor is None:
                    raise WorkspaceError(401, USED_LINK)
                token = secrets.token_urlsafe(32)
                sessions[token] = actor
            body = json.dumps({"project_id": project_id}).encode()
            self.reply(
                200,
                body,
                "application/json",
                {"Set-Cookie": f"{cookie_name}={token}; Path=/; HttpOnly; SameSite=Strict"},
            )

        def cookie(self, name: str) -> str:
            try:
                value = SimpleCookie(self.headers.get("Cookie", "")).get(name)
            except CookieError:
                return ""
            return value.value if value else ""

        def redirect(self, location: str, *cookies: str) -> None:
            self.send_response(302)
            self.send_header("Location", location)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", "0")
            for value in cookies:
                self.send_header("Set-Cookie", value)
            self.end_headers()

        def callback_url(self) -> str:
            return f"http://127.0.0.1:{self.server.server_address[1]}/api/github/callback"

        def github_login(self) -> None:
            home = f"127.0.0.1:{self.server.server_address[1]}"
            if self.headers.get("Host") != home:  # the state cookie must reach the callback
                return self.redirect(f"http://{home}/api/github/login")
            state = secrets.token_urlsafe(32)
            # Lax, not Strict: the browser arrives back from github.com.
            self.redirect(
                github.authorize_url(app, self.callback_url(), state),
                f"{cookie_name}_state={state}; Path=/api/github; Max-Age=600; HttpOnly;"
                " SameSite=Lax",
            )

        def github_callback(self, query: dict) -> None:
            expected = self.cookie(f"{cookie_name}_state")
            given = query.get("state", "")
            if not expected or not hmac.compare_digest(expected.encode(), given.encode()):
                raise WorkspaceError(401, "This sign-in expired. Start again from the workspace.")
            actor, user_token = github.sign_in(app, query.get("code", ""), self.callback_url())
            if actor not in app["allowed"]:
                raise WorkspaceError(403, f"{actor} is not on this workspace's allowed list.")
            token = secrets.token_urlsafe(32)
            with lock:
                sessions[token] = actor
                tokens[actor] = user_token
            self.redirect(
                "/",
                f"{cookie_name}={token}; Path=/; HttpOnly; SameSite=Strict",
                f"{cookie_name}_state=; Path=/api/github; Max-Age=0; HttpOnly; SameSite=Lax",
            )

        def sign_out(self) -> None:
            with lock:
                actor = sessions.pop(self.cookie(cookie_name), None)
                if actor not in sessions.values():
                    tokens.pop(actor, None)
            self.reply(
                200,
                b"{}",
                "application/json",
                {"Set-Cookie": f"{cookie_name}=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"},
            )

        def actor(self) -> str:
            with lock:
                actor = sessions.get(self.cookie(cookie_name))
            if actor is None:
                raise WorkspaceError(401, NOT_SIGNED_IN)
            first.require_member(actor)
            return actor

        def route(self) -> None:
            if self.command == "GET" and self.path in {"/", "/index.html"}:
                return self.reply(200, page, "text/html; charset=utf-8")
            if self.path == "/api/session" and self.command == "POST":
                return self.login()
            url = urlsplit(self.path)
            if app and self.command == "GET" and url.path == "/api/github/login":
                return self.github_login()
            if app and self.command == "GET" and url.path == "/api/github/callback":
                return self.github_callback(dict(parse_qsl(url.query)))
            if self.path == "/api/session" and self.command == "DELETE":
                return self.sign_out()
            try:
                actor = self.actor()
            except WorkspaceError as error:
                if app and self.path == "/api/session" and error.status == 401:
                    return self.json(401, {"error": GITHUB_SIGN_IN, "github": True})
                raise
            if self.path == "/api/session" and self.command == "GET":
                return self.json(
                    200,
                    {
                        "project_id": project_id,
                        "actor": actor,
                        "github": bool(app),
                        "profile": first.profile,
                        "file_types": sorted(ALLOWED_TYPES),
                    },
                )
            if self.path == "/api/projects":
                if self.command == "GET":
                    return self.json(200, {"projects": project_list(actor)})
                if self.command == "POST":
                    change = ProjectInput.model_validate(self.json_body())
                    # Folder names count too: a new project never opens an existing folder.
                    folders = {p.name for p in root.parent.iterdir() if p.is_dir()}
                    pid = project_id_for(change.name, set(discover()) | folders)
                    workspace = Workspace(root.parent / pid, pid, owner, members)
                    with lock:
                        projects[pid] = workspace
                    return self.json(201, workspace.save_details(actor, change))
            match = ROUTE.fullmatch(self.path)
            if match is None:
                raise WorkspaceError(404, "Project route not found.")
            pid, path = match[1], match[2] or ""
            workspace = open_project(pid)
            workspace.require_member(actor)
            if self.command == "GET" and path in ("", "/"):
                documents = [light(d) for d in workspace.documents(actor)]
                graph = workspace.project_graph(actor)
                ai = ai_settings(workspace, actor)
                provenance = {
                    **workspace.provenance(),
                    "provider": ai["provider"],
                    "ai_login": ai["identity"]["login"],
                    "github": ai["github"],
                    "artifacts": len(graph["artifacts"]),
                    "synthetic": bool(graph["artifacts"])
                    and all(a["attributes"].get("synthetic") for a in graph["artifacts"]),
                }
                return self.json(
                    200,
                    {
                        "details": workspace.details(),
                        "documents": documents,
                        "provenance": provenance,
                    },
                )
            if self.command == "GET" and path == "/traceability/graph":
                graph = workspace.project_graph(actor)
                manifests = [
                    m for d in workspace.documents(actor) if (m := workspace.manifest(d["type"]))
                ]
                findings, blind, _ = evidence_findings(graph, manifests)
                view = explorer_payload(graph, findings, [], [], {"not_assessable": blind})
                return self.json(200, {k: view[k] for k in ("nodes", "links", "chains")})
            if self.command == "GET" and path in ("/dashboard", "/traceability", "/review"):
                return self.json(200, self.view(workspace, actor, path[1:]))
            if self.command == "GET" and path == "/settings":
                with workspace.database() as db:
                    rows = workspace.connections(db)
                return self.json(
                    200,
                    {
                        "ai": ai_settings(workspace, actor),
                        "encryption_configured": bool(setting("APP_ENCRYPTION_KEY")),
                        "connections": [workspace.public_connection(row) for row in rows],
                        "audit": workspace.state(actor, "sad")["audit"],
                        "github": workspace.github_public(actor),
                        "github_audit": workspace.github_activity(actor),
                    },
                )
            if self.command == "GET" and path == "/rtm.csv":
                trace = workspace.insights(actor)["trace"]
                out = io.StringIO()
                writer = csv.writer(out, lineterminator="\n")
                levels = ("architecture", "design", "code", "verification", "risk")
                heads = [level.title() for level in levels]
                writer.writerow(["Requirement", "Title", "Revision", *heads, "Latest results"])
                for row in trace["rows"]:
                    results = " ".join(f"{r['test']}={r['outcome']}" for r in row["results"])
                    cells = [" ".join(row[k]) for k in levels]
                    values = [row["id"], row["title"], row["revision"], *cells, results]
                    writer.writerow([cell_text(value) for value in values])
                name = f"{pid}-rtm.csv"
                return self.reply(
                    200,
                    out.getvalue().encode("utf-8-sig"),
                    "text/csv; charset=utf-8",
                    {"Content-Disposition": f'attachment; filename="{name}"'},
                )
            if self.command == "GET" and path == "/evidence":
                graph = workspace.project_graph(actor)
                if not graph["artifacts"]:
                    raise WorkspaceError(404, "Fetch requirements or upload files first.")
                manifests = [
                    m for d in workspace.documents(actor) if (m := workspace.manifest(d["type"]))
                ]
                name = workspace.details().get("name") or pid
                page_html = create_explorer(graph, manifests, workspace_name=name)
                return self.reply(200, page_html.encode(), "text/html; charset=utf-8")
            if self.command == "POST" and path == "/details":
                change = ProjectInput.model_validate(self.json_body())
                return self.json(200, workspace.save_details(actor, change))
            if self.command == "POST" and path == "/archive":
                archived = self.json_body().get("archived")
                if not isinstance(archived, bool):
                    raise WorkspaceError(400, "Choose archive or restore.")
                return self.json(200, workspace.set_archived(actor, archived))
            if path == "/azure-connections" and self.command == "POST":
                connection = ConnectionInput.model_validate(self.json_body())
                return self.json(200, workspace.save_connection(actor, connection))
            connection = re.fullmatch(rf"/azure-connections/({CID})/(test|fetch|pat)", path)
            if connection:
                cid, action = connection.groups()
                if action == "pat" and self.command == "DELETE":
                    return self.json(200, workspace.remove_pat(actor, cid))
                if action in {"test", "fetch"} and self.command == "POST":
                    doc = self.json_body().get("document_type")
                    if doc is not None and not isinstance(doc, str):
                        raise WorkspaceError(400, "Choose a document type.")
                    return self.json(
                        201 if action == "fetch" else 200,
                        workspace.fetch_or_test(actor, cid, doc, fetch=action == "fetch"),
                    )
            if path == "/ai" and self.command == "POST":
                body = self.json_body()
                model = body.get("model")
                if model is not None and not isinstance(model, str):
                    raise WorkspaceError(400, "Choose a Copilot model from the list.")
                with lock:
                    signed_in = bool(tokens.get(actor))
                current = workspace.ai_provider() or setting("DHF_PROVIDER") or DEFAULT_PROVIDER
                # A new model for the Copilot already in use needs no new token: it may run on
                # this machine's own Copilot sign-in.
                keeps = model is not None and body.get("provider") == current == "copilot"
                workspace.set_ai_provider(
                    actor, str(body.get("provider")), signed_in or keeps, model
                )
                return self.json(200, ai_settings(workspace, actor))
            if path == "/ai/models" and self.command == "GET":
                from dhf.llm.adapters.copilot import copilot_models

                _, token = provider_token(workspace, actor)
                try:
                    return self.json(200, {"models": copilot_models(token)})
                except ValueError as error:
                    raise WorkspaceError(502, str(error)) from None
            repo = re.fullmatch(r"/github/repos(?:/([\w.-]+/[\w.-]+?)(/fetch)?)?", path)
            if repo:
                name, fetch = repo.groups()
                if name is None and self.command == "GET":
                    return self.json(200, {"repos": workspace.repos(actor)})
                if name is None and self.command == "POST":
                    change = RepoInput.model_validate(self.json_body())
                    return self.json(200, workspace.add_repo(actor, change))
                if name and fetch and self.command == "POST":
                    return self.json(200, workspace.fetch_repo(actor, name))
                if name and not fetch and self.command == "DELETE":
                    workspace.remove_repo(actor, name)
                    return self.json(200, {"removed": name})
            github = re.fullmatch(r"/github/(copilot|repositories)(?:/(test|check))?", path)
            if github:
                slot, step = github.groups()
                if step is None and self.command == "POST":
                    change = GitHubTokenInput.model_validate({**self.json_body(), "slot": slot})
                    return self.json(200, workspace.save_github(actor, change))
                if step is None and self.command == "DELETE":
                    workspace.remove_github(actor, slot)
                    return self.json(200, {"removed": slot})
                if step == "test" and self.command == "POST":
                    return self.json(200, workspace.test_github(actor, slot))
                if step == "check" and slot == "copilot" and self.command == "POST":
                    return self.json(200, workspace.check_copilot(actor))
            if path == "/changes" and self.command == "GET":
                return self.json(200, {"events": workspace.timeline(actor)})
            if path == "/questions" and self.command == "GET":
                return self.json(200, workspace.questions(actor))
            if path == "/questions/apply" and self.command == "POST":
                doc = self.json_body().get("document")
                if not isinstance(doc, str) or not doc:
                    raise WorkspaceError(400, "Choose a document to update.")
                plan = workspace.apply_answers(actor, doc)
                if plan["redraft"]:
                    job = start_draft(pid, workspace, actor, doc, False)
                    return self.json(202, {**plan, "job": job})
                return self.json(200, {**plan, "job": None})
            question = re.fullmatch(r"/questions/(\d+)", path)
            if question and self.command == "POST":
                return self.json(200, workspace.answer(actor, int(question[1]), self.json_body()))
            existing = re.fullmatch(r"/documents/([a-z]+)/existing(?:/(.*))?", path)
            if existing:
                return self.existing_route(pid, workspace, actor, existing[1], existing[2] or "")
            document = re.fullmatch(r"/documents/([a-z]+)/(\w+)(?:/([\w.-]+))?", path)
            if document:
                return self.document_route(pid, workspace, actor, *document.groups())
            raise WorkspaceError(404, "Project route not found.")

        def view(self, workspace: Workspace, actor: str, name: str) -> dict:
            if name == "review":
                return review_items(workspace.documents(actor, with_evidence=True))
            documents = workspace.documents(actor)
            insight = workspace.insights(actor)
            if name == "traceability":
                return {"trace": insight["trace"], "groups": insight["groups"]}
            view = dashboard(insight["trace"], insight["groups"], documents, insight["graph"])
            work = review_items(documents)
            release = workspace.details().get("release") or ""
            return {
                **view,
                "results": results_summary(insight["graph"], release) if release else None,
                "review": {
                    "suggestions": sum(s["status"] == "open" for s in work["suggestions"]),
                    "sections": len(work["sections"]),
                    "rejections": sum(r["status"] == "open" for r in work["rejections"]),
                    "stale": sum(
                        len(d["draft"]["changed_sections"]) for d in documents if d["draft"]
                    ),
                },
            }

        def document_route(
            self,
            pid: str,
            workspace: Workspace,
            actor: str,
            doc: str,
            action: str,
            target: str | None,
        ) -> None:
            if self.command == "GET" and target is None:
                if action == "inputs":
                    return self.json(200, workspace.state(actor, doc))
                if action == "evidence":
                    graph = workspace.graph(actor, doc)
                    if not graph["artifacts"]:
                        raise WorkspaceError(
                            404, "Fetch requirements or upload files to review evidence."
                        )
                    page_html = create_explorer(graph, [], workspace_name=pid)
                    return self.reply(200, page_html.encode(), "text/html; charset=utf-8")
                if action == "changes":
                    return self.json(200, workspace.changes(actor, doc))
                if action == "redline":
                    return self.json(200, workspace.redline(actor, doc))
                if action == "draft":
                    with lock:
                        job = dict(jobs.get((pid, doc)) or {})
                    return self.json(200, {"job": job, "draft": workspace.draft_state(actor, doc)})
            if self.command == "GET" and action == "redline" and target and target.isdigit():
                return self.json(200, workspace.version_redline(actor, doc, int(target)))
            if self.command == "GET" and action == "files" and target:
                state = workspace.draft_state(actor, doc)
                suffix = Path(target).suffix
                if state is None or target not in (doc + ".docx", doc + ".md"):
                    raise WorkspaceError(404, "Generate a draft first.")
                body = (workspace.drafts_dir(doc) / target).read_bytes()
                filename = f"{pid}-{doc}-v{state['version']}{suffix}"
                return self.reply(
                    200,
                    body,
                    DOWNLOADS[suffix],
                    {"Content-Disposition": f'attachment; filename="{filename}"'},
                )
            if self.command == "POST":
                if action == "source" and target is None:
                    mode = self.json_body().get("mode")
                    if mode not in ("default", "override", "none"):
                        raise WorkspaceError(400, "Choose a requirements source.")
                    workspace.set_source(actor, doc, mode)
                    return self.json(200, {"source": mode})
                if action == "uploads" and target:
                    name = unquote(self.headers.get("X-Input-Filename", ""))
                    raw = self.read_body("application/octet-stream", MAX_FILE_BYTES)
                    return self.json(201, workspace.upload(actor, doc, target, name, raw))
                if action == "snapshot" and target is None:
                    return self.json(201, workspace.save_evidence(actor, doc))
                if action == "draft" and target is None:
                    fresh = self.json_body().get("fresh", False)
                    if not isinstance(fresh, bool):
                        raise WorkspaceError(400, "Choose update or redraft.")
                    return self.json(202, {"job": start_draft(pid, workspace, actor, doc, fresh)})
                if action == "review" and target is None:
                    return self.json(200, workspace.review(actor, doc, self.json_body()))
                if action == "approval" and target is None:
                    body = self.json_body()
                    reference, comment = body.get("reference"), body.get("comment", "")
                    if not isinstance(reference, str) or not isinstance(comment, str):
                        raise WorkspaceError(400, "Enter the eQMS approval reference.")
                    return self.json(201, workspace.approve(actor, doc, reference, comment))
            if self.command == "DELETE" and action == "uploads" and target:
                workspace.delete_upload(actor, doc, target)
                return self.json(200, {})
            raise WorkspaceError(404, "Document route not found.")

        def existing_route(
            self,
            pid: str,
            workspace: Workspace,
            actor: str,
            doc: str,
            tail: str,
        ) -> None:
            if not tail:
                if self.command == "GET":
                    return self.json(200, workspace.existing_state(actor, doc))
                if self.command == "POST":
                    oid = self.json_body().get("original_id")
                    if not isinstance(oid, str) or not oid:
                        raise WorkspaceError(400, "Choose an existing Word document.")
                    return self.json(200, workspace.select_existing(actor, doc, oid))
            if tail == "findings":
                if self.command == "GET":
                    return self.json(200, workspace.existing_findings(actor, doc))
                if self.command == "POST":
                    return self.json(200, workspace.decide_findings(actor, doc, self.json_body()))
            if tail == "ai-review":
                if self.command == "GET":
                    with lock:
                        job = dict(jobs.get((pid, doc + ":ai-review")) or {})
                    return self.json(200, {"job": job})
                if self.command == "POST":
                    return self.json(202, {"job": start_ai_review(pid, workspace, actor, doc)})
            if tail == "findings/replace" and self.command == "POST":
                return self.json(201, workspace.add_manual_replace(actor, doc, self.json_body()))
            if tail == "redline" and self.command == "POST":
                return self.json(201, workspace.generate_existing_redline(actor, doc))
            if tail == "reviewed" and self.command == "POST":
                name = unquote(self.headers.get("X-Input-Filename", f"{doc}_reviewed.docx"))
                raw = self.read_body("application/octet-stream", MAX_FILE_BYTES)
                return self.json(201, workspace.upload_reviewed_copy(actor, doc, name, raw))
            if tail == "finalize" and self.command == "POST":
                return self.json(201, workspace.finalize_existing(actor, doc, self.json_body()))
            file_match = re.fullmatch(rf"files/({CID})", tail)
            if file_match and self.command == "GET":
                filename, body = workspace.download_existing_file(actor, doc, file_match[1])
                safe = re.sub(r"[^A-Za-z0-9._-]", "_", filename)
                return self.reply(
                    200,
                    body,
                    DOWNLOADS[".docx"],
                    {"Content-Disposition": f'attachment; filename="{safe}"'},
                )
            raise WorkspaceError(404, "Review route not found.")

    server = LocalServer(("127.0.0.1", port), Handler)
    host, port = server.server_address
    links = {
        actor: f"http://{host}:{port}/#access={quote(grant)}" for grant, actor in grants.items()
    }
    if app:  # the owner still needs the address to open
        links = {owner: f"http://{host}:{port}/"}
    return server, links
