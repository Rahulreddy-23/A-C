"""Local product workspace for Azure connections, input files and evidence snapshots."""

import hashlib
import json
import re
import sqlite3
import tarfile
import tempfile
import threading
from collections import Counter
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from uuid import uuid4

import yaml
from cryptography.fernet import Fernet, InvalidToken

from dhf.config import setting
from dhf.generate import generate_document, load_spec
from dhf.generate.knowledge import KNOWLEDGE_PARAM
from dhf.generate.knowledge import code_candidates as find_code_candidates
from dhf.generate.support import support_comments
from dhf.graph import Store, diff_graph
from dhf.impact import impact, regenerate
from dhf.ingest.github import GitHubError, GitHubReader, token_type
from dhf.ingest.knowledge import INDEX, build_knowledge, mentions, resolve_links, unpack
from dhf.llm import LLM, canonical
from dhf.models.evidence import validate_graph
from dhf.render import paragraph_diff, render_docx
from dhf.render.explorer import evidence_findings
from dhf.render.redline_docx import (
    DEFAULT_AUTHOR,
    accept_all,
    generate_redline,
    inspect_revisions,
)
from dhf.render.redline_docx import preview as docx_preview
from dhf.review import (
    author_section,
    claim_key,
    readiness,
    resolve_suggestion,
    review_validation,
)
from dhf.review.ai import as_finding, review_document
from dhf.review.existing import (
    document_findings,
    requirement_coverage,
    review_rules,
)
from dhf.review.existing import outline as document_outline
from dhf.review.questions import (
    answer_artifact,
    model_questions,
    question_key,
    question_rules,
    rule_questions,
)
from dhf.workspace.insights import gap_groups, merged_graph, requirement_trace, selected_scope
from dhf.workspace.sources import (
    DOC_TYPES,
    REQUIREMENT_TYPES,
    ConnectionInput,
    GitHubTokenInput,
    ProjectInput,
    RepoInput,
    WorkspaceADO,
    WorkspaceError,
    now,
    translate_ado_error,
)
from dhf.workspace.uploads import (
    EMPTY_GRAPH,
    SecretRedactor,
    input_profile,
    parse_upload,
    uploaded_evidence,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS azure_connections (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
    document_type TEXT, org_url TEXT NOT NULL, project_name TEXT NOT NULL,
    encrypted_pat BLOB, pat_last4 TEXT, pat_expiry TEXT, pat_saved_at TEXT,
    query_type TEXT NOT NULL, query_value TEXT NOT NULL,
    test_plan_ids TEXT NOT NULL, test_run_ids TEXT NOT NULL,
    created_by TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS connection_scope
    ON azure_connections(project_id, coalesce(document_type, ''));
CREATE TABLE IF NOT EXISTS project_audit (
    id INTEGER PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
    connection_id TEXT NOT NULL REFERENCES azure_connections(id),
    actor TEXT NOT NULL, action TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_sources (
    project_id TEXT NOT NULL REFERENCES projects(id),
    document_type TEXT NOT NULL, mode TEXT NOT NULL, PRIMARY KEY(project_id, document_type)
);
CREATE TABLE IF NOT EXISTS requirements_snapshots (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
    document_type TEXT NOT NULL, connection_id TEXT NOT NULL REFERENCES azure_connections(id),
    configuration TEXT NOT NULL, graph TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS project_details (
    project_id TEXT PRIMARY KEY REFERENCES projects(id), details TEXT NOT NULL,
    archived INTEGER NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_approvals (
    project_id TEXT NOT NULL REFERENCES projects(id), document_type TEXT NOT NULL,
    version INTEGER NOT NULL, reference TEXT NOT NULL, approver TEXT NOT NULL,
    comment TEXT NOT NULL, document_sha256 TEXT NOT NULL, approved_at TEXT NOT NULL,
    PRIMARY KEY (project_id, document_type, version)
);
CREATE INDEX IF NOT EXISTS requirements_snapshot_scope
    ON requirements_snapshots(project_id, document_type, connection_id, configuration, created_at);
CREATE TABLE IF NOT EXISTS input_uploads (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
    document_type TEXT NOT NULL, role TEXT NOT NULL, filename TEXT NOT NULL,
    digest TEXT NOT NULL, blocks TEXT NOT NULL, redactions INTEGER NOT NULL,
    uploaded_at TEXT NOT NULL, UNIQUE (project_id, document_type, role, filename, digest)
);
CREATE TABLE IF NOT EXISTS github_connections (
    project_id TEXT NOT NULL REFERENCES projects(id), slot TEXT NOT NULL,
    api_url TEXT NOT NULL, encrypted_token BLOB, token_last4 TEXT, token_type TEXT,
    saved_at TEXT NOT NULL, expiry TEXT, checked TEXT NOT NULL DEFAULT '{}',
    same_as_copilot INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (project_id, slot)
);
CREATE TABLE IF NOT EXISTS project_settings (
    project_id TEXT PRIMARY KEY REFERENCES projects(id), ai_provider TEXT NOT NULL,
    ai_model TEXT
);
CREATE TABLE IF NOT EXISTS github_audit (
    id INTEGER PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
    slot TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS github_repos (
    project_id TEXT NOT NULL REFERENCES projects(id), repo TEXT NOT NULL,
    branch TEXT NOT NULL, paths TEXT NOT NULL, added_at TEXT NOT NULL,
    PRIMARY KEY (project_id, repo)
);
CREATE TABLE IF NOT EXISTS knowledge_fetches (
    project_id TEXT NOT NULL REFERENCES projects(id), repo TEXT NOT NULL,
    branch TEXT NOT NULL, sha TEXT NOT NULL, fetched_at TEXT NOT NULL,
    knowledge TEXT NOT NULL, report TEXT NOT NULL, PRIMARY KEY (project_id, repo)
);
CREATE TABLE IF NOT EXISTS questions (
    project_id TEXT NOT NULL REFERENCES projects(id),
    id INTEGER NOT NULL,
    document_type TEXT,
    section TEXT,
    origin TEXT NOT NULL,
    rule TEXT,
    key TEXT NOT NULL,
    text TEXT NOT NULL,
    why TEXT NOT NULL,
    about TEXT NOT NULL,
    options TEXT NOT NULL,
    status TEXT NOT NULL,
    answer TEXT,
    answered_by TEXT,
    answered_at TEXT,
    applied_version INTEGER,
    created_at TEXT NOT NULL,
    PRIMARY KEY (project_id, id),
    UNIQUE (project_id, key)
);
CREATE TABLE IF NOT EXISTS document_events (
    project_id TEXT NOT NULL REFERENCES projects(id),
    id INTEGER NOT NULL,
    document_type TEXT NOT NULL,
    kind TEXT NOT NULL,
    version INTEGER,
    actor TEXT NOT NULL,
    at TEXT NOT NULL,
    detail TEXT NOT NULL,
    PRIMARY KEY (project_id, id)
);
CREATE TABLE IF NOT EXISTS original_documents (
    project_id TEXT NOT NULL REFERENCES projects(id),
    id TEXT NOT NULL,
    document_type TEXT NOT NULL,
    kind TEXT NOT NULL,
    version INTEGER NOT NULL,
    filename TEXT NOT NULL,
    digest TEXT NOT NULL,
    encrypted BLOB NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (project_id, id)
);
CREATE TABLE IF NOT EXISTS review_targets (
    project_id TEXT NOT NULL REFERENCES projects(id),
    document_type TEXT NOT NULL,
    original_id TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, document_type)
);
CREATE TABLE IF NOT EXISTS review_findings (
    project_id TEXT NOT NULL REFERENCES projects(id),
    document_type TEXT NOT NULL,
    original_id TEXT NOT NULL,
    id TEXT NOT NULL,
    finding TEXT NOT NULL,
    status TEXT NOT NULL,
    decided_by TEXT,
    decided_at TEXT,
    rationale TEXT,
    PRIMARY KEY (project_id, document_type, original_id, id)
);
"""
CODE_CLASSES = ("implements:code_file", "implements:code_change")


def knowledge_mapping() -> dict:
    """How repositories become evidence: specs/github_mapping.yaml (data, not code)."""
    path = Path(setting("APP_GITHUB_MAPPING", "specs/github_mapping.yaml"))
    return yaml.safe_load(path.read_text(encoding="utf-8"))


CONNECTION_FIELDS = (
    "document_type",
    "org_url",
    "project_name",
    "query_type",
    "query_value",
    "test_plan_ids",
    "test_run_ids",
)
UPLOAD_METADATA = "id, role, filename, digest, redactions, uploaded_at"


class Workspace:
    def __init__(self, root: Path, project_id: str, owner: str, members: list[str]) -> None:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.root = root
        self.project_id = project_id
        self.path = root / "workspace.sqlite"
        self.profile = input_profile()
        with self.database() as db:
            db.executescript(SCHEMA)
            columns = {r["name"] for r in db.execute("PRAGMA table_info(project_settings)")}
            if "ai_model" not in columns:  # workspaces made before the model picker
                db.execute("ALTER TABLE project_settings ADD COLUMN ai_model TEXT")
            db.execute("INSERT OR IGNORE INTO projects VALUES (?, ?)", (project_id, owner))
            saved_owner = db.execute(
                "SELECT owner FROM projects WHERE id=?", (project_id,)
            ).fetchone()["owner"]
        if saved_owner != owner:
            raise WorkspaceError(403, "Only the workspace owner can start this project.")
        self.authorized = frozenset({owner, *members})
        # One writer per project's drafts: reviews never interleave with a redraft.
        self.edit = threading.Lock()
        self.graphs: dict[str, tuple[tuple, dict]] = {}
        self.knowledge_cache: dict[tuple[str, str], dict] = {}

    @contextmanager
    def database(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            yield db

    def require_member(self, actor: str) -> None:
        if actor not in self.authorized:
            raise WorkspaceError(403, "You need project membership to use these inputs.")

    @staticmethod
    def cipher() -> Fernet:
        try:
            return Fernet(setting("APP_ENCRYPTION_KEY").encode())
        except ValueError:
            raise WorkspaceError(
                503, "Set a valid APP_ENCRYPTION_KEY before using saved PATs."
            ) from None

    def credential(self, row: sqlite3.Row) -> str | None:
        if not row["encrypted_pat"]:
            return None
        try:
            return self.cipher().decrypt(row["encrypted_pat"]).decode()
        except InvalidToken:
            raise WorkspaceError(
                503, "The saved PAT cannot be decrypted. Save a replacement.", "Update PAT"
            ) from None

    def connections(self, db: sqlite3.Connection) -> list[sqlite3.Row]:
        return db.execute(
            "SELECT * FROM azure_connections WHERE project_id=? ORDER BY document_type",
            (self.project_id,),
        ).fetchall()

    def connection(self, db: sqlite3.Connection, cid: str) -> sqlite3.Row:
        row = db.execute(
            "SELECT * FROM azure_connections WHERE project_id=? AND id=?",
            (self.project_id, cid),
        ).fetchone()
        if row is None:
            raise WorkspaceError(404, "Azure connection not found.")
        return row

    @staticmethod
    def properties(row: sqlite3.Row) -> dict:
        result = {key: row[key] for key in CONNECTION_FIELDS}
        for key in ("test_plan_ids", "test_run_ids"):
            result[key] = json.loads(result[key])
        return result

    def public_connection(self, row: sqlite3.Row) -> dict:
        return {
            **self.properties(row),
            **{
                key: row[key]
                for key in (
                    "id",
                    "project_id",
                    "pat_expiry",
                    "pat_saved_at",
                    "created_by",
                    "updated_at",
                )
            },
            "pat_mask": "••••••••" + row["pat_last4"] if row["pat_last4"] else None,
        }

    def audit(self, db: sqlite3.Connection, cid: str, actor: str, action: str, at: str) -> None:
        db.execute(
            "INSERT INTO project_audit(project_id,connection_id,actor,action,at) "
            "VALUES (?,?,?,?,?)",
            (self.project_id, cid, actor, action, at),
        )

    def save_connection(self, actor: str, change: ConnectionInput) -> dict:
        self.require_member(actor)
        inputs = change.validated()
        token = change.pat.get_secret_value() if change.pat is not None else None
        encrypted = self.cipher().encrypt(token.encode()) if token else None
        at = now()
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            connections = self.connections(db)
            current = next(
                (row for row in connections if row["document_type"] == change.document_type), None
            )
            # Replacing an encrypted credential must work after key rotation. Reject likely
            # secrets in other fields, including the exact replacement value.
            redactor = SecretRedactor([token] if token else [])
            redactor.data(inputs)
            if redactor.count:
                raise WorkspaceError(400, "Enter the PAT only in the Personal Access Token field.")
            if current and current["org_url"] != inputs["org_url"] and not encrypted:
                if current["encrypted_pat"]:
                    raise WorkspaceError(400, "Enter a PAT for the new organization.", "Update PAT")
            cid = current["id"] if current else uuid4().hex
            metadata = {
                **inputs,
                "test_plan_ids": canonical(inputs["test_plan_ids"]),
                "test_run_ids": canonical(inputs["test_run_ids"]),
                "updated_at": at,
            }
            if encrypted is not None:
                metadata.update(
                    encrypted_pat=encrypted,
                    pat_last4=token[-4:],
                    pat_saved_at=at,
                    pat_expiry=change.pat_expiry.astimezone(UTC).isoformat()
                    if change.pat_expiry
                    else None,
                )
            if current:
                sets = ", ".join(f"{key}=:{key}" for key in metadata)
                db.execute(
                    f"UPDATE azure_connections SET {sets} WHERE id=:id", {**metadata, "id": cid}
                )
            else:
                metadata.update(id=cid, project_id=self.project_id, created_by=actor)
                fields = ", ".join(metadata)
                bind = ", ".join(f":{key}" for key in metadata)
                db.execute(f"INSERT INTO azure_connections ({fields}) VALUES ({bind})", metadata)
            if encrypted is not None:
                action = "pat_replaced" if current and current["encrypted_pat"] else "pat_saved"
                self.audit(db, cid, actor, action, at)
            return self.public_connection(self.connection(db, cid))

    # GitHub: the Copilot token drafts; the repositories token only ever reads code.
    def github_row(self, db: sqlite3.Connection, slot: str) -> sqlite3.Row | None:
        return db.execute(
            "SELECT * FROM github_connections WHERE project_id=? AND slot=?",
            (self.project_id, slot),
        ).fetchone()

    def log_github(self, db: sqlite3.Connection, slot: str, actor: str, action: str) -> None:
        db.execute(
            "INSERT INTO github_audit(project_id,slot,actor,action,at) VALUES (?,?,?,?,?)",
            (self.project_id, slot, actor, action, now()),
        )

    def public_github(self, db: sqlite3.Connection, slot: str) -> dict:
        row = self.github_row(db, slot)
        assert row is not None
        source = self.github_row(db, "copilot") if row["same_as_copilot"] else row
        return {
            "slot": slot,
            "api_url": row["api_url"],
            "mask": "…" + source["token_last4"] if source and source["token_last4"] else None,
            "token_type": source["token_type"] if source else None,
            "saved_at": row["saved_at"],
            "expiry": source["expiry"] if source else None,
            "checked": json.loads(row["checked"]),
            "same_as_copilot": bool(row["same_as_copilot"]),
        }

    def github_public(self, actor: str) -> list[dict]:
        self.require_member(actor)
        with self.database() as db:
            slots = db.execute(
                "SELECT slot FROM github_connections WHERE project_id=? ORDER BY slot",
                (self.project_id,),
            ).fetchall()
            return [self.public_github(db, row["slot"]) for row in slots]

    def github_activity(self, actor: str) -> list[dict]:
        self.require_member(actor)
        with self.database() as db:
            rows = db.execute(
                """SELECT slot, actor, action, at FROM github_audit WHERE project_id=?
                   ORDER BY id DESC LIMIT 20""",
                (self.project_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def github_token(self, slot: str) -> str | None:
        """Server-internal: never part of a response, log or model request."""
        with self.database() as db:
            row = self.github_row(db, slot)
            if row is not None and row["same_as_copilot"]:
                row = self.github_row(db, "copilot")
        if row is None or not row["encrypted_token"]:
            return None
        try:
            return self.cipher().decrypt(row["encrypted_token"]).decode()
        except InvalidToken:
            raise WorkspaceError(
                503,
                "The saved GitHub token cannot be decrypted. Save a replacement.",
                "Replace token",
            ) from None

    def save_github(self, actor: str, change: GitHubTokenInput) -> dict:
        self.require_member(actor)
        values = change.validated()
        slot, token = values["slot"], values["token"]
        kind = token_type(token) if token else None
        if slot == "copilot" and kind == "classic":
            raise WorkspaceError(
                422,
                "GitHub Copilot does not accept classic tokens (ghp_). Create a fine-grained "
                "token owned by your personal account with the Copilot Requests permission.",
                "Replace token",
            )
        encrypted = self.cipher().encrypt(token.encode()) if token else None
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            if values["same_as_copilot"]:
                source = self.github_row(db, "copilot")
                if source is None:
                    raise WorkspaceError(400, "Save the Copilot token first.")
                values["api_url"] = source["api_url"]  # the token only goes to its own API
            db.execute(
                """INSERT INTO github_connections (project_id, slot, api_url, encrypted_token,
                   token_last4, token_type, saved_at, expiry, checked, same_as_copilot)
                   VALUES (?,?,?,?,?,?,?,?,'{}',?)
                   ON CONFLICT (project_id, slot) DO UPDATE SET api_url=excluded.api_url,
                   encrypted_token=excluded.encrypted_token, token_last4=excluded.token_last4,
                   token_type=excluded.token_type, saved_at=excluded.saved_at,
                   expiry=excluded.expiry, checked='{}',
                   same_as_copilot=excluded.same_as_copilot""",
                (
                    self.project_id,
                    slot,
                    values["api_url"],
                    encrypted,
                    token[-4:] if token else None,
                    kind,
                    now(),
                    values["expiry"],
                    int(values["same_as_copilot"]),
                ),
            )
            self.log_github(db, slot, actor, "saved")
            return self.public_github(db, slot)

    def record_github_check(self, actor: str, slot: str, found: dict, action: str) -> dict:
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self.github_row(db, slot)
            if row is None:
                raise WorkspaceError(404, "No token is saved there.")
            checked = {**json.loads(row["checked"]), **found}
            db.execute(
                """UPDATE github_connections SET checked=?, expiry=coalesce(?, expiry)
                   WHERE project_id=? AND slot=?""",
                (json.dumps(checked), found.get("expiry"), self.project_id, slot),
            )
            self.log_github(db, slot, actor, action)
            return self.public_github(db, slot)

    def test_github(self, actor: str, slot: str) -> dict:
        """Who the token is, when it expires and what it may read: one GET /user."""
        self.require_member(actor)
        token = self.github_token(slot)
        if token is None:
            raise WorkspaceError(400, "Save a token first.")
        with self.database() as db:
            row = self.github_row(db, slot)
            if row is not None and row["same_as_copilot"]:
                row = self.github_row(db, "copilot")  # a reused token goes to its own API only
        assert row is not None
        reader = GitHubReader(row["api_url"], token)
        try:
            me = reader.whoami()
        except GitHubError as error:
            raise WorkspaceError(error.status, str(error), error.action, error.url) from None
        finally:
            reader.close()
        return self.record_github_check(actor, slot, {**me, "at": now(), "ok": True}, "tested")

    def check_copilot(self, actor: str) -> dict:
        """Whether Copilot takes the token, and GitHub's own count of this month's requests."""
        self.require_member(actor)
        token = self.github_token("copilot")
        if token is None:
            raise WorkspaceError(400, "Save the Copilot token first.")
        from dhf.llm.adapters import copilot

        try:
            login = copilot.copilot_login(token)
        except ValueError as error:
            raise WorkspaceError(422, str(error)) from None
        try:
            allowance = copilot.copilot_allowance(token)
        except ValueError:
            allowance = None  # unknown, never zero; reviews do not depend on it
        result = {"ok": True, "login": login, "allowance": allowance, "at": now()}
        return self.record_github_check(actor, "copilot", {"copilot": result}, "checked_copilot")

    def ai_provider(self) -> str | None:
        """This project's choice; None means the DHF_PROVIDER default applies."""
        with self.database() as db:
            row = db.execute(
                "SELECT ai_provider FROM project_settings WHERE project_id=?", (self.project_id,)
            ).fetchone()
        return row["ai_provider"] if row else None

    def copilot_model(self, provider: str) -> str | None:
        return self.ai_model() if provider == "copilot" else None

    def ai_model(self) -> str | None:
        """The Copilot model chosen for this project; None means the configured default."""
        with self.database() as db:
            row = db.execute(
                "SELECT ai_model FROM project_settings WHERE project_id=?", (self.project_id,)
            ).fetchone()
        return row["ai_model"] if row else None

    def set_ai_provider(
        self, actor: str, provider: str, signed_in: bool = False, model: str | None = None
    ) -> None:
        """Save the project's AI; a model given with Copilot is kept until another is chosen."""
        self.require_member(actor)
        if provider not in ("mock", "copilot"):
            raise WorkspaceError(400, "Choose Offline rules or GitHub Copilot.")
        if model is not None and (
            provider != "copilot" or not re.fullmatch(r"[A-Za-z0-9][\w.:-]{0,79}", model)
        ):
            raise WorkspaceError(400, "Choose a Copilot model from the list.")
        if provider == "copilot" and not (
            signed_in or self.github_token("copilot") or setting("COPILOT_GITHUB_TOKEN")
        ):
            raise WorkspaceError(422, "Save a Copilot token first.", "Open GitHub")
        with self.database() as db:
            db.execute(
                """INSERT INTO project_settings(project_id, ai_provider, ai_model) VALUES (?,?,?)
                   ON CONFLICT(project_id) DO UPDATE SET ai_provider=excluded.ai_provider,
                   ai_model=COALESCE(excluded.ai_model, project_settings.ai_model)""",
                (self.project_id, provider, model),
            )

    def remove_github(self, actor: str, slot: str) -> None:
        self.require_member(actor)
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            gone = db.execute(
                "DELETE FROM github_connections WHERE project_id=? AND slot=?",
                (self.project_id, slot),
            ).rowcount
            if not gone:
                raise WorkspaceError(404, "No token is saved there.")
            self.log_github(db, slot, actor, "removed")

    # Repositories: read with the repositories token, GET only, pinned to one commit.
    def effective_github_row(self, db: sqlite3.Connection, slot: str) -> sqlite3.Row | None:
        row = self.github_row(db, slot)
        if row is not None and row["same_as_copilot"]:
            row = self.github_row(db, "copilot")  # a reused token goes to its own API only
        return row

    def add_repo(self, actor: str, change: RepoInput) -> dict:
        self.require_member(actor)
        values = change.validated()
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT repo FROM github_repos WHERE project_id=? AND lower(repo)=lower(?)",
                (self.project_id, values["repo"]),
            ).fetchone()
            target_repo = existing["repo"] if existing else values["repo"]
            db.execute(
                """INSERT INTO github_repos(project_id, repo, branch, paths, added_at)
                   VALUES (?,?,?,?,?) ON CONFLICT(project_id, repo) DO UPDATE SET
                   branch=excluded.branch, paths=excluded.paths""",
                (
                    self.project_id,
                    target_repo,
                    values["branch"],
                    json.dumps(values["paths"]),
                    now(),
                ),
            )
        return {**values, "repo": target_repo}

    def remove_repo(self, actor: str, repo: str) -> None:
        self.require_member(actor)
        with self.edit:  # never while a draft reads the index or a read writes it
            with self.database() as db:
                gone = db.execute(
                    "DELETE FROM github_repos WHERE project_id=? AND repo=?",
                    (self.project_id, repo),
                ).rowcount
                db.execute(
                    "DELETE FROM knowledge_fetches WHERE project_id=? AND repo=?",
                    (self.project_id, repo),
                )
            if not gone:
                raise WorkspaceError(404, "That repository is not in this project.")
            with self.index() as index:
                index.execute("DELETE FROM chunks WHERE repo=?", (repo,))
                index.execute("INSERT INTO chunks(chunks) VALUES('optimize')")
            self.graphs.clear()

    @contextmanager
    def index(self) -> Iterator[sqlite3.Connection]:
        """Search chunks of repository code and docs (SQLite FTS5), apart from the evidence."""
        with closing(sqlite3.connect(self.root / "knowledge.sqlite")) as db, db:
            db.execute("PRAGMA secure_delete=ON")  # removed source text is overwritten
            db.execute(INDEX)
            yield db

    def fetch_repo(self, actor: str, repo: str) -> dict:
        """Read one repository at its branch head: files, commits, PRs; GET only."""
        self.require_member(actor)
        with self.database() as db:
            row = db.execute(
                "SELECT * FROM github_repos WHERE project_id=? AND repo=?", (self.project_id, repo)
            ).fetchone()
            source = self.effective_github_row(db, "repositories")
            secrets = [self.credential(r) for r in self.connections(db)]
        if row is None:
            raise WorkspaceError(404, "Add the repository first.")
        token = self.github_token("repositories")
        if token is None or source is None:
            raise WorkspaceError(400, "Save the repositories token first.", "Open GitHub")
        secrets += [token, self.github_token("copilot")]
        mapping = knowledge_mapping()
        ab = re.compile(mapping["ab_pattern"])
        since = datetime.now(UTC) - timedelta(days=mapping["commits_since_days"])
        reader = GitHubReader(source["api_url"], token, timeout=60)
        try:
            info = reader.repository(repo)
            name, branch = info["full_name"], row["branch"] or info["default_branch"]
            sha = reader.head(name, branch)
            archive = reader.tarball(name, sha, mapping["max_tarball_bytes"])
            commits, commits_cut = reader.commits(
                name, sha, since.strftime("%Y-%m-%dT%H:%M:%SZ"), mapping["max_commits"]
            )
            pulls, pulls_cut = reader.pulls(name, mapping["max_pulls"])
            # Changed files only where a commit or merged PR names an ID: bounded API use.
            for commit in commits:
                named = mentions(commit["message"], ab)
                commit["files"] = reader.commit_files(name, commit["sha"]) if named else []
            for pull in pulls:
                text = " ".join((pull["title"], pull["body"], pull["head"]))
                named = pull["state"] == "merged" and mentions(text, ab)
                pull["files"] = reader.pull_files(name, pull["number"]) if named else []
        except GitHubError as error:
            if error.action == "Authorize SSO":
                self.record_github_check(actor, "repositories", {"sso": "required"}, "sso")
            raise WorkspaceError(error.status, str(error), error.action, error.url) from None
        finally:
            reader.close()
        try:
            files, skipped = unpack(archive, mapping, json.loads(row["paths"]))
        except ValueError as error:
            raise WorkspaceError(413, str(error)) from None
        except tarfile.TarError:
            raise WorkspaceError(502, "GitHub sent an archive that could not be read.") from None
        redactor = SecretRedactor([s for s in secrets if s])
        for file in files.values():
            file["text"] = redactor.text(file["text"])
        for commit in commits:
            commit["message"] = redactor.text(commit["message"])
        for pull in pulls:
            pull["title"], pull["body"] = redactor.text(pull["title"]), redactor.text(pull["body"])
        web = info["html_url"].removesuffix("/" + name)
        at = now()
        knowledge = build_knowledge(name, web, sha, branch, files, commits, pulls, mapping, at)
        chunks = knowledge.pop("chunks")
        caps = [
            f"Read the newest {mapping['max_commits']} commits only." if commits_cut else "",
            f"Read the newest {mapping['max_pulls']} pull requests only." if pulls_cut else "",
            f"Read the first {mapping['max_files']} files only." if "max_files" in skipped else "",
        ]
        report = {
            **knowledge["report"],
            "skipped": skipped,
            "caps": [cap for cap in caps if cap],
            "rate_remaining": reader.remaining,
            "redactions": redactor.count,
            "since": since.date().isoformat(),
        }
        with self.edit, self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            still = db.execute(
                "SELECT 1 FROM github_repos WHERE project_id=? AND repo=?", (self.project_id, repo)
            ).fetchone()
            if still is None:
                raise WorkspaceError(409, f"{repo} was removed while it was being read.")
            if name != repo:  # GitHub's own spelling of owner/name becomes the key
                collision = db.execute(
                    """SELECT repo FROM github_repos
                       WHERE project_id=? AND lower(repo)=lower(?) AND repo!=?""",
                    (self.project_id, name, repo),
                ).fetchone()
                if collision is not None:
                    db.execute(
                        "DELETE FROM github_repos WHERE project_id=? AND repo=?",
                        (self.project_id, repo),
                    )
                    if collision["repo"] != name:
                        db.execute(
                            "UPDATE github_repos SET repo=? WHERE project_id=? AND repo=?",
                            (name, self.project_id, collision["repo"]),
                        )
                        db.execute(
                            "DELETE FROM knowledge_fetches WHERE project_id=? AND repo=?",
                            (self.project_id, collision["repo"]),
                        )
                else:
                    db.execute(
                        "UPDATE github_repos SET repo=? WHERE project_id=? AND repo=?",
                        (name, self.project_id, repo),
                    )
                db.execute(
                    "DELETE FROM knowledge_fetches WHERE project_id=? AND repo=?",
                    (self.project_id, repo),
                )
            db.execute(
                """INSERT OR REPLACE INTO knowledge_fetches
                   (project_id, repo, branch, sha, fetched_at, knowledge, report)
                   VALUES (?,?,?,?,?,?,?)""",
                (self.project_id, name, branch, sha, at, canonical(knowledge), json.dumps(report)),
            )
            with self.index() as index:  # under the same lock: drafts never see half a read
                index.execute("DELETE FROM chunks WHERE repo IN (?, ?)", (repo, name))
                index.executemany(
                    "INSERT INTO chunks(chunk_id, artifact, repo, lines, text) VALUES (?,?,?,?,?)",
                    [(c["id"], c["artifact"], name, c["lines"], c["text"]) for c in chunks],
                )
            self.graphs.clear()
        self.record_github_check(actor, "repositories", {"sso": "ok"}, f"fetched:{name}")
        return next(r for r in self.repos(actor) if r["repo"] == name)

    def repos(self, actor: str) -> list[dict]:
        """Each repository with its pinned commit, fetch report and what it links today."""
        self.require_member(actor)
        with self.database() as db:
            rows = db.execute(
                """SELECT r.repo, r.branch, r.paths, r.added_at, f.branch AS read_branch, f.sha,
                   f.fetched_at, f.report FROM github_repos r LEFT JOIN knowledge_fetches f
                   ON f.project_id=r.project_id AND f.repo=r.repo
                   WHERE r.project_id=? ORDER BY r.repo""",
                (self.project_id,),
            ).fetchall()
        graph = self.project_graph(actor) if any(r["sha"] for r in rows) else EMPTY_GRAPH
        requirements = [a for a in graph["artifacts"] if a["type"] in REQUIREMENT_TYPES]
        fetched = sum(bool(r["sha"]) for r in rows)
        views = []
        for row in rows:
            view = {
                "repo": row["repo"],
                "branch": row["branch"],
                "paths": json.loads(row["paths"]),
                "added_at": row["added_at"],
                "fetched": None,
                "sha": row["sha"],
            }
            if row["sha"]:
                found = resolve_links(
                    self.knowledge(row["repo"], row["fetched_at"]), requirements, fetched == 1
                )
                implements = [e for e in found["links"] if e["type"] == "implements"]
                tokens: dict[str, dict] = {}
                for ref in found["unknown"]:
                    tokens.setdefault(ref["token"], ref)
                view |= {
                    "fetched": {"branch": row["read_branch"], "at": row["fetched_at"]},
                    "report": json.loads(row["report"]),
                    "links": len(implements),
                    "linked_files": len(
                        {e["src"] for e in implements if e["src"].startswith("CODE:")}
                    ),
                    "unknown": sorted(tokens.values(), key=lambda r: r["token"])[:50],
                    "unknown_total": len(tokens),
                    "not_merged": found["not_merged"][:50],
                }
            views.append(view)
        return views

    def remove_pat(self, actor: str, cid: str) -> dict:
        self.require_member(actor)
        at = now()
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self.connection(db, cid)
            if row["encrypted_pat"] is not None:
                db.execute(
                    """UPDATE azure_connections SET encrypted_pat=NULL, pat_last4=NULL,
                       pat_saved_at=NULL, pat_expiry=NULL, updated_at=? WHERE id=?""",
                    (at, cid),
                )
                self.audit(db, cid, actor, "pat_removed", at)
            return self.public_connection(self.connection(db, cid))

    def set_source(
        self, actor: str, doc: str, mode: Literal["default", "override", "none"]
    ) -> None:
        self.require_member(actor)
        self.document(doc)
        with self.database() as db:
            db.execute(
                """INSERT INTO document_sources VALUES (?, ?, ?)
                   ON CONFLICT(project_id,document_type) DO UPDATE SET mode=excluded.mode""",
                (self.project_id, doc, mode),
            )

    def document(self, doc: str) -> dict:
        if doc not in DOC_TYPES:
            raise WorkspaceError(404, "Document type not found.")
        return self.profile["documents"][doc]

    @staticmethod
    def fingerprint(row: sqlite3.Row) -> str:
        values = [row[field] for field in CONNECTION_FIELDS]
        return hashlib.sha256(canonical(values).encode()).hexdigest()

    def fetch_or_test(self, actor: str, cid: str, doc: str | None, fetch: bool) -> dict:
        self.require_member(actor)
        with self.database() as db:
            row = self.connection(db, cid)
            doc = doc or row["document_type"] or "sad"
            self.document(doc)
            if row["document_type"] and row["document_type"] != doc:
                raise WorkspaceError(404, "Azure connection not found for this document.")
            if row["pat_expiry"] and datetime.fromisoformat(row["pat_expiry"]) <= datetime.now(UTC):
                raise WorkspaceError(401, "The saved PAT has expired.", "Update PAT")
            token = self.credential(row)
            if not token:
                raise WorkspaceError(401, "Save a Personal Access Token first.", "Update PAT")
        settings = self.properties(row)
        try:
            ado = WorkspaceADO(settings, token, doc)
            try:
                verified = ado.test_connection()
                if not fetch:
                    return {"verified_access": verified, "pat_expiry": row["pat_expiry"]}
                graph = ado.ingest()
            finally:
                ado.close()
        except WorkspaceError:
            raise
        except Exception as error:
            raise translate_ado_error(error) from None
        redactor = SecretRedactor([token])
        for item in graph["artifacts"]:
            item.pop("content_hash")
            # Azure imports belong to the same confidential workspace even if source tags
            # happen to resemble a demo marker.
            item["attributes"]["synthetic"] = False
        graph = validate_graph(redactor.data(graph))
        if not graph["artifacts"]:
            raise WorkspaceError(422, "No work items matched in this Azure DevOps project.")
        sid, at = uuid4().hex, now()
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            if self.connection(db, cid)["updated_at"] != row["updated_at"]:
                raise WorkspaceError(409, "Connection changed while reading. Fetch again.")
            db.execute(
                "INSERT INTO requirements_snapshots VALUES (?, ?, ?, ?, ?, ?, ?)",
                (sid, self.project_id, doc, cid, self.fingerprint(row), canonical(graph), at),
            )
            self.audit(db, cid, actor, "requirements_fetched", at)
        return self.snapshot_metadata(sid, at, graph)

    @staticmethod
    def snapshot_metadata(sid: str, at: str, graph: dict) -> dict:
        counts = Counter(item["type"] for item in graph["artifacts"])
        return {
            "id": sid,
            "created_at": at,
            "requirements": sum(counts[k] for k in REQUIREMENT_TYPES),
            "artifact_counts": dict(counts),
            "items": [{k: item[k] for k in ("id", "type", "title")} for item in graph["artifacts"]],
        }

    def upload(self, actor: str, doc: str, role: str, filename: str, raw: bytes) -> dict:
        self.require_member(actor)
        if role not in self.document(doc)["inputs"]:
            raise WorkspaceError(400, "Choose an input from this document's checklist.")
        with self.database() as db:
            # Read active credentials before constructing evidence. Only sanitized blocks
            # and a digest of those blocks are persisted.
            tokens = [self.credential(row) for row in self.connections(db)]
            tokens += [self.github_token(slot) for slot in ("copilot", "repositories")]
            upload = parse_upload(filename, raw, [token for token in tokens if token])
            row = {
                "id": uuid4().hex,
                "project_id": self.project_id,
                "document_type": doc,
                "role": role,
                "uploaded_at": now(),
                **upload,
            }
            db.execute(
                """INSERT INTO input_uploads VALUES (:id,:project_id,:document_type,:role,
                   :filename,:digest,:blocks,:redactions,:uploaded_at)
                   ON CONFLICT(project_id,document_type,role,filename,digest) DO NOTHING""",
                {**row, "blocks": canonical(upload["blocks"])},
            )
            saved = db.execute(
                f"""SELECT {UPLOAD_METADATA} FROM input_uploads WHERE project_id=:project_id
                    AND document_type=:document_type AND role=:role AND filename=:filename
                    AND digest=:digest""",
                row,
            ).fetchone()
            if (
                role == f"existing_{doc}"
                and Path(filename).suffix.lower() == ".docx"
                and setting("APP_ENCRYPTION_KEY")
            ):
                raw_digest = hashlib.sha256(raw).hexdigest()
                held = db.execute(
                    """SELECT id FROM original_documents WHERE project_id=? AND document_type=?
                       AND kind='original' AND filename=? AND digest=?""",
                    (self.project_id, doc, upload["filename"], raw_digest),
                ).fetchone()
                if held is None:
                    encrypted = self.cipher().encrypt(raw)
                    db.execute(
                        """INSERT INTO original_documents (
                               project_id, id, document_type, kind, version, filename, digest,
                               encrypted, created_by, created_at
                           ) VALUES (?,?,?,'original',1,?,?,?,?,?)""",
                        (
                            self.project_id,
                            uuid4().hex,
                            doc,
                            upload["filename"],
                            raw_digest,
                            encrypted,
                            actor,
                            row["uploaded_at"],
                        ),
                    )
            return {**dict(saved), "redactions": upload["redactions"]}

    def delete_upload(self, actor: str, doc: str, file_id: str) -> None:
        self.require_member(actor)
        self.document(doc)
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                """SELECT role, filename FROM input_uploads
                   WHERE project_id=? AND document_type=? AND id=?""",
                (self.project_id, doc, file_id),
            ).fetchone()
            if existing is None:
                raise WorkspaceError(404, "Input file not found.")
            db.execute(
                "DELETE FROM input_uploads WHERE project_id=? AND document_type=? AND id=?",
                (self.project_id, doc, file_id),
            )
            if existing["role"] == f"existing_{doc}":
                still = db.execute(
                    """SELECT 1 FROM input_uploads
                       WHERE project_id=? AND document_type=? AND role=? AND filename=?""",
                    (self.project_id, doc, existing["role"], existing["filename"]),
                ).fetchone()
                if still is None:
                    gone_ids = [
                        r["id"]
                        for r in db.execute(
                            """SELECT id FROM original_documents
                               WHERE project_id=? AND document_type=? AND kind='original'
                               AND filename=?""",
                            (self.project_id, doc, existing["filename"]),
                        ).fetchall()
                    ]
                    db.execute(
                        """DELETE FROM original_documents
                           WHERE project_id=? AND document_type=? AND kind='original'
                           AND filename=?""",
                        (self.project_id, doc, existing["filename"]),
                    )
                    for gid in gone_ids:
                        db.execute(
                            """DELETE FROM review_targets
                               WHERE project_id=? AND document_type=? AND original_id=?""",
                            (self.project_id, doc, gid),
                        )

    def read_inputs(
        self, db: sqlite3.Connection, doc: str
    ) -> tuple[str, list[sqlite3.Row], sqlite3.Row | None]:
        source = db.execute(
            "SELECT mode FROM document_sources WHERE project_id=? AND document_type=?",
            (self.project_id, doc),
        ).fetchone()
        mode = source["mode"] if source else "default"
        connections = self.connections(db)
        selected = (
            None
            if mode == "none"
            else next(
                (
                    row
                    for row in connections
                    if row["document_type"] == (doc if mode == "override" else None)
                ),
                None,
            )
        )
        snapshot = None
        if selected:
            snapshot = db.execute(
                """SELECT id,created_at,graph FROM requirements_snapshots WHERE project_id=?
                   AND document_type=? AND connection_id=? AND configuration=?
                   ORDER BY created_at DESC LIMIT 1""",
                (self.project_id, doc, selected["id"], self.fingerprint(selected)),
            ).fetchone()
        return mode, connections, snapshot

    def state(self, actor: str, doc: str) -> dict:
        self.require_member(actor)
        self.document(doc)
        with self.database() as db:
            mode, connections, snapshot = self.read_inputs(db, doc)
            files = db.execute(
                f"""SELECT {UPLOAD_METADATA} FROM input_uploads WHERE project_id=?
                    AND document_type=? ORDER BY uploaded_at""",
                (self.project_id, doc),
            ).fetchall()
            audit = db.execute(
                """SELECT action, actor, at, connection_id FROM project_audit WHERE project_id=?
                   ORDER BY id DESC LIMIT 20""",
                (self.project_id,),
            ).fetchall()
        return {
            "source": mode,
            "connections": [
                self.public_connection(row)
                for row in connections
                if row["document_type"] in (None, doc)
            ],
            "snapshot": self.snapshot_metadata(
                snapshot["id"], snapshot["created_at"], json.loads(snapshot["graph"])
            )
            if snapshot
            else None,
            "uploads": [dict(row) for row in files],
            "audit": [dict(row) for row in audit],
        }

    def evidence_graph(self, actor: str, doc: str) -> dict:
        self.require_member(actor)
        self.document(doc)
        with self.database() as db:
            db.execute("BEGIN")
            _, _, snapshot = self.read_inputs(db, doc)
            uploads = db.execute(
                "SELECT * FROM input_uploads WHERE project_id=? AND document_type=? "
                "ORDER BY uploaded_at",
                (self.project_id, doc),
            ).fetchall()
            fetches = self.fetches(db)
        # Extraction is the slow part; reuse it until the snapshot, an upload or a repo changes.
        key = (
            snapshot["id"] if snapshot else None,
            *((r["id"], r["digest"]) for r in uploads),
            *((r["repo"], r["fetched_at"]) for r in fetches),
        )
        cached = self.graphs.get(doc)
        if cached and cached[0] == key:
            return cached[1]
        azure = json.loads(snapshot["graph"]) if snapshot else EMPTY_GRAPH
        graph = uploaded_evidence(
            [{**dict(row), "blocks": json.loads(row["blocks"])} for row in uploads], azure
        )
        if fetches:
            graph = self.with_knowledge(graph, fetches)
        self.graphs[doc] = (key, graph)
        return graph

    def graph(self, actor: str, doc: str) -> dict:
        base = self.evidence_graph(actor, doc)
        with self.database() as db:
            rows = db.execute(
                """SELECT * FROM questions WHERE project_id=? AND status IN ('answered', 'applied')
                   AND (document_type=? OR document_type IS NULL) ORDER BY id""",
                (self.project_id, doc),
            ).fetchall()
        if not rows:
            return base
        artifacts = [{k: v for k, v in a.items() if k != "content_hash"} for a in base["artifacts"]]
        links = list(base["links"])
        ids = {a["id"] for a in artifacts}
        for row in rows:
            q = self.question_row(row)
            art = answer_artifact(q)
            if art["id"] not in ids:
                artifacts.append(art)
                ids.add(art["id"])
            if (
                q["rule"] == "Q03"
                and q["options"]
                and q["answer"] == q["options"][0]
                and len(q["about"]) >= 2
            ):
                req_id, code_id = q["about"][0], q["about"][1]
                if code_id in ids and req_id in ids:
                    links.append(
                        {
                            "src": code_id,
                            "dst": req_id,
                            "type": "implements",
                            "origin": "human_confirmed",
                            "evidence": f"Confirmed by {q['answered_by']} in ANS-{q['id']}",
                        }
                    )
        return validate_graph({"artifacts": artifacts, "links": links})

    @staticmethod
    def question_row(row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "document": row["document_type"],
            "section": row["section"],
            "origin": row["origin"],
            "rule": row["rule"],
            "text": row["text"],
            "why": row["why"],
            "about": json.loads(row["about"]),
            "options": json.loads(row["options"]),
            "status": row["status"],
            "answer": row["answer"],
            "answered_by": row["answered_by"],
            "answered_at": row["answered_at"],
            "applied_version": row["applied_version"],
        }

    def code_candidates(self, graph: dict) -> list[dict]:
        limit = int(question_rules()["Q03"].get("max", 25))
        return find_code_candidates(graph, self.root / "knowledge.sqlite", limit)

    def questions(self, actor: str) -> dict:
        """Refresh rule and model questions without duplicating or dropping answered rows."""
        self.require_member(actor)
        rules = question_rules()
        doc_entries: list[dict] = []
        model_qs: list[dict] = []
        for doc in DOC_TYPES:
            manifest = self.manifest(doc)
            if manifest is None:
                continue
            md_path = self.drafts_dir(doc) / f"{doc}.md"
            blockers = (
                readiness(md_path.read_text(encoding="utf-8"), manifest)["blockers"]
                if md_path.is_file()
                else []
            )
            doc_entries.append({"doc": doc, "manifest": manifest, "blockers": blockers})
            model_qs.extend(model_questions(doc, manifest))
        sfmea_graph = (
            self.graph(actor, "sfmea")
            if self.manifest("sfmea") is not None or self.inputs_ready("sfmea")
            else None
        )
        unknown = [u for r in self.repos(actor) for u in r.get("unknown", [])]
        candidates = self.code_candidates(self.project_graph(actor))
        with self.database() as db:
            clarify_rows = db.execute(
                """SELECT document_type, id, finding FROM review_findings
                   WHERE project_id=? AND status='needs_clarification'
                   ORDER BY document_type, id""",
                (self.project_id,),
            ).fetchall()
        findings = [
            {
                "document": r["document_type"],
                "finding": r["id"],
                "comment": json.loads(r["finding"]).get("comment") or r["id"],
                "evidence": json.loads(r["finding"]).get("evidence", []),
            }
            for r in clarify_rows
        ]
        fresh = rule_questions(rules, doc_entries, sfmea_graph, unknown, candidates, findings)
        fresh.extend(model_qs)
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = {
                row["key"]: row
                for row in db.execute(
                    "SELECT * FROM questions WHERE project_id=?", (self.project_id,)
                ).fetchall()
            }
            next_id = db.execute(
                "SELECT coalesce(max(id), 0) FROM questions WHERE project_id=?",
                (self.project_id,),
            ).fetchone()[0]
            seen_keys: set[str] = set()
            ts = now()
            for q in fresh:
                key = question_key(q)
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                if key not in existing:
                    next_id += 1
                    db.execute(
                        """INSERT INTO questions (
                               project_id, id, document_type, section, origin, rule, key,
                               text, why, about, options, status, created_at
                           ) VALUES (?,?,?,?,?,?,?,?,?,?,?,'open',?)""",
                        (
                            self.project_id,
                            next_id,
                            q.get("document"),
                            q.get("section"),
                            q["origin"],
                            q.get("rule"),
                            key,
                            q["text"],
                            q["why"],
                            json.dumps(q.get("about", [])),
                            json.dumps(q.get("options", [])),
                            ts,
                        ),
                    )
            for key, row in existing.items():
                if row["status"] == "open" and key not in seen_keys:
                    db.execute(
                        "DELETE FROM questions WHERE project_id=? AND id=?",
                        (self.project_id, row["id"]),
                    )
            rows = db.execute(
                "SELECT * FROM questions WHERE project_id=? ORDER BY id", (self.project_id,)
            ).fetchall()
        items = [self.question_row(row) for row in rows]
        by_status = Counter(q["status"] for q in items)
        counts = {
            "open": by_status["open"],
            "answered": by_status["answered"],
            "applied": by_status["applied"],
            "not_applicable": by_status["not_applicable"],
            "total": len(items),
        }
        return {"questions": items, "counts": counts}

    def answer(self, actor: str, qid: int, body: dict) -> dict:
        self.require_member(actor)
        not_applicable = bool(body.get("not_applicable"))
        if not not_applicable:
            raw = body.get("answer")
            if not isinstance(raw, str) or not raw.strip():
                raise WorkspaceError(422, "Write an answer before saving.")
            text = raw.strip()
            if len(text) > 4000:
                raise WorkspaceError(422, "Keep the answer under 4,000 characters.")
            status = "answered"
        else:
            text = None
            status = "not_applicable"
        at = now()
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM questions WHERE project_id=? AND id=?", (self.project_id, qid)
            ).fetchone()
            if row is None:
                raise WorkspaceError(404, "Question not found.")
            db.execute(
                """UPDATE questions SET status=?, answer=?, answered_by=?, answered_at=?,
                   applied_version=NULL WHERE project_id=? AND id=?""",
                (status, text, actor, at, self.project_id, qid),
            )
            updated = db.execute(
                "SELECT * FROM questions WHERE project_id=? AND id=?", (self.project_id, qid)
            ).fetchone()
        return self.question_row(updated)

    def apply_answers(self, actor: str, doc: str) -> dict:
        self.require_member(actor)
        self.document(doc)
        manifest = self.manifest(doc)
        if manifest is None:
            raise WorkspaceError(404, "Generate a draft first.")
        with self.database() as db:
            rows = db.execute(
                """SELECT * FROM questions WHERE project_id=? AND status='answered'
                   AND (document_type=? OR document_type IS NULL) ORDER BY id""",
                (self.project_id, doc),
            ).fetchall()
        authored = 0
        other = False
        for row in rows:
            if row["rule"] == "Q01" and row["document_type"] == doc and row["section"]:
                self.review(
                    actor,
                    doc,
                    {
                        "kind": "section",
                        "section": row["section"],
                        "text": row["answer"],
                        "rationale": f"Answered question #{row['id']}",
                    },
                )
                with self.database() as db:
                    db.execute(
                        """UPDATE questions SET status='applied', applied_version=?
                           WHERE project_id=? AND id=?""",
                        (manifest["doc_version"], self.project_id, row["id"]),
                    )
                authored += 1
            else:
                other = True
        if authored or other:
            self.log_event(
                doc,
                "answers_applied",
                manifest["doc_version"],
                actor,
                {"authored": authored, "redraft": other},
            )
        return {"authored": authored, "redraft": other}

    def mark_answers_applied(self, doc: str, manifest: dict) -> None:
        in_manifest = {a["artifact_id"] for a in manifest.get("source_snapshot", [])}
        version = manifest["doc_version"]
        with self.database() as db:
            rows = db.execute(
                """SELECT id FROM questions WHERE project_id=? AND status='answered'
                   AND (document_type=? OR document_type IS NULL)""",
                (self.project_id, doc),
            ).fetchall()
            for row in rows:
                if f"ANS-{row['id']}" in in_manifest:
                    db.execute(
                        """UPDATE questions SET status='applied', applied_version=?
                           WHERE project_id=? AND id=?""",
                        (version, self.project_id, row["id"]),
                    )

    def knowledge_params(self) -> dict:
        """Where opted-in sections search repository code; stripped from every manifest."""
        with self.database() as db:
            fetched = bool(self.fetches(db))
        return {KNOWLEDGE_PARAM: str(self.root / "knowledge.sqlite")} if fetched else {}

    def fetches(self, db: sqlite3.Connection) -> list[sqlite3.Row]:
        return db.execute(
            """SELECT f.repo, f.fetched_at FROM knowledge_fetches f JOIN github_repos r
               ON r.project_id=f.project_id AND r.repo=f.repo
               WHERE f.project_id=? ORDER BY f.repo""",
            (self.project_id,),
        ).fetchall()

    def knowledge(self, repo: str, fetched_at: str) -> dict:
        """A repository's stored extraction, parsed once per fetch."""
        if (repo, fetched_at) not in self.knowledge_cache:
            with self.database() as db:
                row = db.execute(
                    "SELECT knowledge FROM knowledge_fetches WHERE project_id=? AND repo=?",
                    (self.project_id, repo),
                ).fetchone()
            self.knowledge_cache = {(repo, fetched_at): json.loads(row["knowledge"])} | {
                k: v for k, v in self.knowledge_cache.items() if k[0] != repo
            }
        return self.knowledge_cache[(repo, fetched_at)]

    def with_knowledge(self, graph: dict, fetches: list) -> dict:
        """Add the read repositories, linked to this graph's requirements now (ADR-053), so
        requirements fetched after the code still get their links."""
        artifacts = []
        for item in graph["artifacts"]:
            classes = item["attributes"].get("link_classes")
            if item["type"] in REQUIREMENT_TYPES and classes is not None:
                # Code is now readable for this requirement: an absent link is a real gap.
                classes = sorted({*classes, *CODE_CLASSES})
                item = {**item, "attributes": {**item["attributes"], "link_classes": classes}}
            artifacts.append({k: v for k, v in item.items() if k != "content_hash"})
        requirements = [a for a in artifacts if a["type"] in REQUIREMENT_TYPES]
        links = list(graph["links"])
        for row in fetches:
            found = resolve_links(
                self.knowledge(row["repo"], row["fetched_at"]), requirements, len(fetches) == 1
            )
            artifacts += found["artifacts"]
            links += found["links"]
        return validate_graph({"artifacts": artifacts, "links": links})

    def save_evidence(self, actor: str, doc: str) -> dict:
        graph = self.graph(actor, doc)
        requirements = any(
            item["type"] in REQUIREMENT_TYPES and item["source"]["system"] == "ado"
            for item in graph["artifacts"]
        )
        roles = {item["attributes"].get("input_role") for item in graph["artifacts"]}
        if doc in {"sad", "sdd", "sfmea"} and not requirements and "requirements" not in roles:
            raise WorkspaceError(422, "Fetch Azure requirements or add an SRD or PRD first.")
        if doc == "sstr":
            if not requirements:
                raise WorkspaceError(422, "Fetch Azure requirements before saving SSTR evidence.")
            if "test_evidence" not in roles and not any(
                item["type"] == "test_result" for item in graph["artifacts"]
            ):
                raise WorkspaceError(422, "Fetch Azure test runs or upload test evidence first.")
        if self.document(doc).get("future"):
            raise WorkspaceError(422, "This document type is not available for drafting yet.")
        directory = self.root / doc
        directory.mkdir(mode=0o700, exist_ok=True)
        path = directory / "evidence.sqlite"
        store = Store(path)
        try:
            previous = store.graph()
            if previous["artifacts"] and not any(diff_graph(previous, graph).values()):
                # Unchanged evidence keeps its snapshot instead of storing a copy per click.
                latest = store.db.execute("SELECT max(id) FROM snapshots").fetchone()[0]
                result = {
                    "snapshot": latest,
                    "changed": [],
                    "added": [],
                    "removed": [],
                    "artifacts": len(graph["artifacts"]),
                    "links": len(graph["links"]),
                }
            else:
                result = store.ingest(graph)
        finally:
            store.close()
        return {**result, "path": path.as_posix()}

    def details(self) -> dict:
        with self.database() as db:
            row = db.execute(
                "SELECT details, archived, updated_at FROM project_details WHERE project_id=?",
                (self.project_id,),
            ).fetchone()
        return {
            "id": self.project_id,
            **(json.loads(row["details"]) if row else {}),
            "archived": bool(row and row["archived"]),
            "updated_at": row["updated_at"] if row else None,
        }

    def save_details(self, actor: str, change: ProjectInput, archived: bool | None = None) -> dict:
        self.require_member(actor)
        with self.database() as db:
            held = db.execute(
                "SELECT archived FROM project_details WHERE project_id=?", (self.project_id,)
            ).fetchone()
            flag = int(archived if archived is not None else bool(held and held["archived"]))
            db.execute(
                """INSERT INTO project_details VALUES (?, ?, ?, ?) ON CONFLICT(project_id)
                   DO UPDATE SET details=excluded.details, archived=excluded.archived,
                   updated_at=excluded.updated_at""",
                (self.project_id, canonical(change.model_dump()), flag, now()),
            )
        return self.details()

    def set_archived(self, actor: str, archived: bool) -> dict:
        details = {k: v for k, v in self.details().items() if k in ProjectInput.model_fields}
        if not details:
            raise WorkspaceError(422, "Save the project details first.", "Edit project")
        return self.save_details(actor, ProjectInput.model_validate(details), archived)

    def drafts_dir(self, doc: str) -> Path:
        return self.root / doc / "drafts"

    def manifest(self, doc: str) -> dict | None:
        path = self.drafts_dir(doc) / f"{doc}.manifest.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def log_event(
        self,
        doc: str,
        kind: str,
        version: int | None,
        actor: str,
        detail: dict,
        at: str | None = None,
    ) -> int:
        ts = at or now()
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            eid = (
                db.execute(
                    "SELECT coalesce(max(id), 0) FROM document_events WHERE project_id=?",
                    (self.project_id,),
                ).fetchone()[0]
                + 1
            )
            db.execute(
                """INSERT INTO document_events
                   (project_id, id, document_type, kind, version, actor, at, detail)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (self.project_id, eid, doc, kind, version, actor, ts, canonical(detail)),
            )
        return eid

    def archive_version(self, doc: str, version: int, markdown: str, manifest: dict) -> None:
        history = self.drafts_dir(doc) / "history"
        history.mkdir(mode=0o700, parents=True, exist_ok=True)
        (history / f"v{version}.md").write_text(markdown, encoding="utf-8", newline="\n")
        (history / f"v{version}.manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8", newline="\n"
        )

    def timeline(self, actor: str) -> list[dict]:
        """Project timeline merging document events, Azure fetches, repo reads and approvals."""
        self.require_member(actor)
        events: list[dict] = []
        with self.database() as db:
            for row in db.execute(
                "SELECT * FROM document_events WHERE project_id=? ORDER BY at DESC, id DESC",
                (self.project_id,),
            ).fetchall():
                detail = json.loads(row["detail"])
                kind, doc, ver = row["kind"], row["document_type"], row["version"]
                label = doc.upper() if doc != "sfmea" else "sFMEA"
                if kind == "draft":
                    changed = detail.get("changed_sections", [])
                    if ver == 1:
                        summary = f"Drafted {label} v1"
                    elif detail.get("redrafted"):
                        summary = f"Redrafted {label} v{ver} from scratch"
                    else:
                        n = len(changed)
                        word = "section" if n == 1 else "sections"
                        summary = f"Updated {label} v{ver} ({n} stale {word})"
                elif kind == "answers_applied":
                    summary = f"Applied answers to {label}"
                elif kind == "findings_decided":
                    n = len(detail.get("ids", []))
                    st = detail.get("status", "decided")
                    summary = f"Marked {n} {label} finding(s) {st}"
                elif kind == "ai_review":
                    n = detail.get("proposed", 0)
                    summary = f"AI reviewed {label}: {n} edit(s) proposed"
                elif kind == "redline":
                    summary = f"Generated {label} tracked-change copy v{ver or 1}"
                elif kind == "reviewed_upload":
                    summary = f"Uploaded reviewed {label} copy"
                elif kind == "finalized":
                    summary = f"Finalized {label} v{ver or 1}"
                else:
                    summary = f"{label}: {kind.replace('_', ' ')}"
                events.append(
                    {
                        "at": row["at"],
                        "actor": row["actor"],
                        "kind": kind,
                        "document": doc,
                        "version": ver,
                        "summary": summary,
                        "detail": detail,
                    }
                )
            for row in db.execute(
                """SELECT a.actor, a.action, a.at, c.document_type, c.project_name
                   FROM project_audit a JOIN azure_connections c ON c.id=a.connection_id
                   WHERE a.project_id=? AND a.action='requirements_fetched'""",
                (self.project_id,),
            ).fetchall():
                events.append(
                    {
                        "at": row["at"],
                        "actor": row["actor"],
                        "kind": "azure_fetch",
                        "document": row["document_type"],
                        "version": None,
                        "summary": f"Fetched Azure DevOps requirements ({row['project_name']})",
                        "detail": {"project_name": row["project_name"]},
                    }
                )
            for row in db.execute(
                """SELECT actor, action, at FROM github_audit
                   WHERE project_id=? AND action LIKE 'fetched%'""",
                (self.project_id,),
            ).fetchall():
                repo_name = row["action"].split(":", 1)[1] if ":" in row["action"] else "repository"
                events.append(
                    {
                        "at": row["at"],
                        "actor": row["actor"],
                        "kind": "github_fetch",
                        "document": None,
                        "version": None,
                        "summary": f"Read GitHub repository ({repo_name})",
                        "detail": {"repo": repo_name},
                    }
                )
            for row in db.execute(
                """SELECT document_type, version, reference, approver, comment, approved_at
                   FROM document_approvals WHERE project_id=?""",
                (self.project_id,),
            ).fetchall():
                doc = row["document_type"]
                label = doc.upper() if doc != "sfmea" else "sFMEA"
                events.append(
                    {
                        "at": row["approved_at"],
                        "actor": row["approver"],
                        "kind": "approved",
                        "document": doc,
                        "version": row["version"],
                        "summary": (
                            f"Recorded eQMS approval {row['reference']} "
                            f"for {label} v{row['version']}"
                        ),
                        "detail": {"reference": row["reference"], "comment": row["comment"]},
                    }
                )
        events.sort(key=lambda e: e["at"], reverse=True)
        return events

    def draft(
        self,
        actor: str,
        doc: str,
        provider: str,
        fresh: bool = False,
        github_token: str | None = None,
    ) -> dict:
        """The first draft, or later only the sections the latest evidence made stale, so a
        reviewer's edits elsewhere stay byte for byte and Word shows the changes. `fresh`, or
        a changed project release, redrafts every section and redlines against the old text."""
        release = self.details().get("release")
        if not release:
            raise WorkspaceError(422, "Set the project release before drafting.", "Edit project")
        with self.edit:
            saved = self.save_evidence(actor, doc)
            store = Store(Path(saved["path"]))
            try:
                graph = store.graph()
            finally:
                store.close()
            llm = LLM(provider, github_token=github_token, model=self.copilot_model(provider))
            out = self.drafts_dir(doc)
            manifest = self.manifest(doc)
            previous = out / f"{doc}.previous.md"
            if manifest is None or fresh or manifest["params"].get("release") != release:
                old = (out / f"{doc}.md").read_text(encoding="utf-8") if manifest else ""
                params = {"release": release, **self.knowledge_params()}
                result = generate_document(doc, graph, params, provider, out=out, llm=llm)
                if manifest is None:
                    self.mark_answers_applied(doc, result["manifest"])
                    self.archive_version(doc, 1, result.get("markdown", ""), result["manifest"])
                    self.log_event(
                        doc,
                        "draft",
                        1,
                        actor,
                        {"changed_sections": [], "causes": {}, "redrafted": False},
                        at=result["manifest"].get("generated_at"),
                    )
                    return {"updated": True, "version": 1, "stale": [], "redrafted": False}
                # A full redraft continues the version line and shows Word what changed.
                result["manifest"]["doc_version"] = manifest["doc_version"] + 1
                previous.write_text(old, encoding="utf-8", newline="\n")
                self.rerender(doc, result.get("markdown", ""), result["manifest"])
                version = result["manifest"]["doc_version"]
                self.mark_answers_applied(doc, result["manifest"])
                self.archive_version(doc, version, result.get("markdown", ""), result["manifest"])
                self.log_event(
                    doc,
                    "draft",
                    version,
                    actor,
                    {
                        "changed_sections": [
                            s["id"] for s in result["manifest"].get("sections", [])
                        ],
                        "causes": {},
                        "redrafted": True,
                    },
                    at=result["manifest"].get("generated_at"),
                )
                return {"updated": True, "version": version, "stale": [], "redrafted": True}
            markdown = (out / f"{doc}.md").read_text(encoding="utf-8")
            report = impact(graph, manifest)
            stale = sorted(s["id"] for s in report["sections"] if s["status"] == "stale")
            if not stale:
                version = manifest["doc_version"]
                return {"updated": False, "version": version, "stale": [], "redrafted": False}
            # Later review edits re-render Word against this version, keeping the redline.
            previous.write_text(markdown, encoding="utf-8", newline="\n")
            with_code = {**manifest, "params": {**manifest["params"], **self.knowledge_params()}}
            result = regenerate(graph, with_code, markdown, report, out, llm)
            version = result["manifest"]["doc_version"]
            causes = {
                s["id"]: s.get("causes", []) for s in report["sections"] if s["status"] == "stale"
            }
            self.mark_answers_applied(doc, result["manifest"])
            self.archive_version(doc, version, result.get("markdown", ""), result["manifest"])
            self.log_event(
                doc,
                "draft",
                version,
                actor,
                {"changed_sections": stale, "causes": causes, "redrafted": False},
                at=result["manifest"].get("generated_at"),
            )
            return {"updated": True, "version": version, "stale": stale, "redrafted": False}

    def changes(self, actor: str, doc: str) -> dict:
        """What Update draft would redraft: stale and possibly affected sections with their
        causes, read against the current inputs without saving a snapshot."""
        self.require_member(actor)
        manifest = self.manifest(doc)
        if manifest is None:
            raise WorkspaceError(404, "Generate a draft first.")
        report = impact(self.graph(actor, doc), manifest)
        titles = {s["id"]: s["title"] for s in manifest["sections"]}
        release = self.details().get("release")
        return {
            "release_changed": manifest["params"].get("release") != release,
            "sections": [{**s, "title": titles.get(s["id"], s["id"])} for s in report["sections"]],
        }

    def approvals(self, doc: str) -> list[dict]:
        with self.database() as db:
            rows = db.execute(
                """SELECT version, reference, approver, comment, document_sha256, approved_at
                   FROM document_approvals WHERE project_id=? AND document_type=?
                   ORDER BY version DESC""",
                (self.project_id, doc),
            ).fetchall()
        return [dict(row) for row in rows]

    def draft_state(self, actor: str, doc: str, with_evidence: bool = False) -> dict | None:
        self.require_member(actor)
        self.document(doc)
        manifest = self.manifest(doc)
        if manifest is None:
            return None
        out = self.drafts_dir(doc)
        check = readiness((out / f"{doc}.md").read_text(encoding="utf-8"), manifest)
        cited = {
            id
            for s in manifest["sections"]
            for c in s["claims"]
            if with_evidence and c["kind"] == "suggested"
            for id in c["citations"]
        }
        nodes = {}
        if cited:  # only the Review Center shows citation titles; skip the snapshot read
            store = Store(self.root / doc / "evidence.sqlite")
            try:
                nodes = {a["id"]: a for a in store.graph()["artifacts"] if a["id"] in cited}
            finally:
                store.close()
        return {
            "version": manifest["doc_version"],
            "generated_at": manifest["generated_at"],
            "model": manifest["model"],
            "sections": [
                {k: s[k] for k in ("id", "title", "mode", "status", "claims")}
                for s in manifest["sections"]
            ],
            "validation": manifest["validation"],
            "readiness": {k: check[k] for k in ("ready", "blockers", "resolutions")},
            "document_sha256": check["document_sha256"],
            "docx": {k: manifest.get("docx", {}).get(k, 0) for k in ("insertions", "deletions")},
            "redline": (out / f"{doc}.previous.md").is_file(),
            "changed_sections": manifest.get("changed_sections", []),
            "evidence": {
                id: {
                    "id": id,
                    "title": a["title"],
                    "type": a["type"],
                    "url": a["source"]["url"],
                    "revision": a["source"]["revision"],
                }
                for id, a in nodes.items()
            },
        }

    @staticmethod
    def build_redline(base: str, current: str, version: int) -> dict:
        diff = paragraph_diff(base, current)
        items: list[dict] = []
        run: list[dict] = []

        def flush() -> None:
            if base and len(run) > 6:
                hidden = run[3:-3]
                skip = {"change": "skip", "type": "skip", "text": None, "rows": None}
                skip |= {"previous_rows": None, "skipped": len(hidden), "hidden": hidden}
                items.extend([*run[:3], skip, *run[-3:]])
            else:
                items.extend(run)
            run.clear()

        edited = 0
        for entry in diff:
            block = entry["block"]
            before = entry.get("previous_rows")
            item = {
                "change": entry["change"],
                "type": block["type"],
                "text": block.get("text"),
                "rows": block.get("rows"),
                "previous_rows": before if before != block.get("rows") else None,
                "skipped": None,
            }
            if entry["change"] == "equal" and item["previous_rows"] is None:
                run.append(item)
                continue
            edited += item["previous_rows"] is not None
            flush()
            items.append(item)
        flush()
        changes = [e["change"] for e in diff]
        counts = {"inserted": changes.count("insert"), "deleted": changes.count("delete")}
        return {
            "version": version,
            "has_base": bool(base),
            "counts": {**counts, "tables_edited": edited},
            "items": items,
        }

    def redline(self, actor: str, doc: str) -> dict:
        """The latest draft against the text it replaced, paragraph by paragraph, as the
        Word redline shows it. A table whose cells changed keeps its previous rows. Long
        unchanged runs fold to their first and last three."""
        self.require_member(actor)
        self.document(doc)
        manifest = self.manifest(doc)
        if manifest is None:
            raise WorkspaceError(404, "Generate a draft first.")
        out = self.drafts_dir(doc)
        previous = out / f"{doc}.previous.md"
        base = previous.read_text(encoding="utf-8") if previous.is_file() else ""
        return self.build_redline(
            base, (out / f"{doc}.md").read_text(encoding="utf-8"), manifest["doc_version"]
        )

    def version_redline(self, actor: str, doc: str, version: int) -> dict:
        """Redline for an archived version against v(N-1), with per-section impact reasons."""
        self.require_member(actor)
        self.document(doc)
        history = self.drafts_dir(doc) / "history"
        md_path = history / f"v{version}.md"
        mf_path = history / f"v{version}.manifest.json"
        if not md_path.is_file() or not mf_path.is_file():
            raise WorkspaceError(404, f"Version v{version} not found.")
        current = md_path.read_text(encoding="utf-8")
        manifest = json.loads(mf_path.read_text(encoding="utf-8"))
        prev_md = history / f"v{version - 1}.md"
        prev_mf = history / f"v{version - 1}.manifest.json"
        base = prev_md.read_text(encoding="utf-8") if version > 1 and prev_md.is_file() else ""
        prev_manifest = (
            json.loads(prev_mf.read_text(encoding="utf-8"))
            if version > 1 and prev_mf.is_file()
            else None
        )
        payload = self.build_redline(base, current, version)
        old_revs = (
            {a["artifact_id"]: a["revision"] for a in prev_manifest["source_snapshot"]}
            if prev_manifest
            else {}
        )
        new_revs = {a["artifact_id"]: a["revision"] for a in manifest["source_snapshot"]}
        with self.database() as db:
            answer_by = {
                f"ANS-{r['id']}": r["answered_by"]
                for r in db.execute(
                    """SELECT id, answered_by FROM questions
                       WHERE project_id=? AND answered_by IS NOT NULL""",
                    (self.project_id,),
                ).fetchall()
            }
        reasons: dict[str, list[str]] = {}
        for sec in manifest.get("impact", {}).get("sections", []):
            if sec.get("status") != "stale":
                continue
            lines: list[str] = []
            for c in sec.get("causes", []):
                aid = c.get("artifact")
                reason = c.get("reason", "")
                if aid and aid.startswith("ANS-"):
                    who = answer_by.get(aid)
                    lines.append(f"Answer {aid} by {who}" if who else f"Answer {aid}")
                elif aid and aid.startswith("F-"):
                    lines.append(f"Finding {aid} approved")
                elif aid and aid in old_revs and aid in new_revs and old_revs[aid] != new_revs[aid]:
                    lines.append(f"{aid} revision {old_revs[aid]} → {new_revs[aid]}")
                elif aid:
                    lines.append(f"{aid}: {reason.replace('_', ' ')}")
                else:
                    lines.append(reason.replace("_", " "))
            if lines:
                reasons[sec["id"]] = list(dict.fromkeys(lines))
        titles = {s["id"]: s.get("title", s["id"]) for s in manifest.get("sections", [])}
        return {**payload, "reasons": reasons, "section_titles": titles}

    def rerender(self, doc: str, markdown: str, manifest: dict, redline: bool = True) -> None:
        out = self.drafts_dir(doc)
        previous = out / f"{doc}.previous.md"
        base = previous.read_text(encoding="utf-8") if redline and previous.is_file() else ""
        counts = render_docx(
            markdown,
            out / f"{doc}.docx",
            base,
            manifest["generated_at"],
            support_findings=support_comments(manifest),
        )
        digest = hashlib.sha256((out / f"{doc}.docx").read_bytes()).hexdigest()
        manifest["docx"] = {"sha256": digest, **counts}
        (out / f"{doc}.md").write_text(markdown, encoding="utf-8", newline="\n")
        (out / f"{doc}.manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8", newline="\n"
        )

    def review(self, actor: str, doc: str, action: dict) -> dict:
        """Reviewer decisions on the local draft, as the same edits the docs PR would hold:
        suggestions (one or many), sections that need a person, and validator rejections."""
        self.require_member(actor)
        self.document(doc)
        if not self.edit.acquire(timeout=10):
            raise WorkspaceError(409, "This draft is being updated. Try again in a moment.")
        try:
            manifest = self.manifest(doc)
            if manifest is None:
                raise WorkspaceError(404, "Generate a draft first.")
            markdown = (self.drafts_dir(doc) / f"{doc}.md").read_text(encoding="utf-8")
            suggested = {
                claim_key(c)
                for s in manifest["sections"]
                for c in s["claims"]
                if c["kind"] == "suggested"
            }
            try:
                kind = action["kind"]
                if kind == "suggestion":
                    keys = action["keys"] if "keys" in action else [action["key"]]
                    if not isinstance(keys, list) or not keys or len(keys) > 2000:
                        raise ValueError("Choose the suggestions to decide.")
                    if any(key not in suggested for key in keys):
                        raise ValueError("Only AI suggestions in this draft can be decided here.")
                    for key in dict.fromkeys(keys):
                        markdown = resolve_suggestion(
                            markdown, key, action["decision"], actor, action["rationale"]
                        )
                elif kind == "section":
                    section = next(s for s in manifest["sections"] if s["id"] == action["section"])
                    if section["mode"] != "human" and section["status"] != "ai_unavailable":
                        raise ValueError("Only sections that need a person can be written here.")
                    markdown = author_section(
                        markdown,
                        section["id"],
                        action["text"],
                        actor,
                        action.get("rationale", ""),
                        section["status"] == "ai_unavailable",
                    )
                elif kind == "validation":
                    rejected = {claim_key(e) for e in manifest["validation"]["rejected"]}
                    if action["key"] not in rejected:
                        raise ValueError("That validation event is not in this draft.")
                    markdown = review_validation(
                        markdown, action["key"], actor, action["rationale"]
                    )
                else:
                    raise ValueError("Choose a review action.")
            except ValueError as error:
                raise WorkspaceError(400, str(error)) from None
            except (KeyError, TypeError, StopIteration, AttributeError):
                raise WorkspaceError(400, "Check the review fields.") from None
            self.rerender(doc, markdown, manifest)
        finally:
            self.edit.release()
        state = self.draft_state(actor, doc)
        assert state is not None
        return state

    def approve(self, actor: str, doc: str, reference: str, comment: str) -> dict:
        """Record that a ready draft was approved in the eQMS, and keep that version as the
        baseline. Approval itself (signatures) stays in the eQMS."""
        if not self.edit.acquire(timeout=10):
            raise WorkspaceError(409, "This draft is being updated. Try again in a moment.")
        try:
            return self.record_approval(actor, doc, reference, comment)
        finally:
            self.edit.release()

    def record_approval(self, actor: str, doc: str, reference: str, comment: str) -> dict:
        state = self.draft_state(actor, doc)
        if state is None:
            raise WorkspaceError(404, "Generate a draft first.")
        if not state["readiness"]["ready"]:
            raise WorkspaceError(409, "Resolve the review blockers before recording approval.")
        reference, comment = reference.strip(), comment.strip()
        if not 0 < len(reference) <= 120 or any(c in reference for c in "\r\n<>"):
            raise WorkspaceError(400, "Enter the eQMS approval reference.")
        if len(comment) > 2000:
            raise WorkspaceError(400, "Keep the approval comment under 2000 characters.")
        out = self.drafts_dir(doc)
        markdown = (out / f"{doc}.md").read_text(encoding="utf-8")
        baseline = self.root / doc / "baselines" / f"{doc}-v{state['version']}.md"
        baseline.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        baseline.write_text(markdown, encoding="utf-8", newline="\n")
        with self.database() as db:
            db.execute(
                """INSERT INTO document_approvals VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(project_id, document_type, version) DO UPDATE SET
                   reference=excluded.reference, approver=excluded.approver,
                   comment=excluded.comment, document_sha256=excluded.document_sha256,
                   approved_at=excluded.approved_at""",
                (
                    self.project_id,
                    doc,
                    state["version"],
                    reference,
                    actor,
                    comment,
                    state["document_sha256"],
                    now(),
                ),
            )
        # The approved copy is clean; the next update redlines against it.
        (out / f"{doc}.previous.md").unlink(missing_ok=True)
        manifest = self.manifest(doc)
        assert manifest is not None
        self.rerender(doc, markdown, manifest, redline=False)
        return self.approvals(doc)[0]

    def inputs_ready(self, doc: str) -> bool:
        with self.database() as db:
            _, _, snapshot = self.read_inputs(db, doc)
            uploads = db.execute(
                "SELECT count(*) FROM input_uploads WHERE project_id=? AND document_type=?",
                (self.project_id, doc),
            ).fetchone()[0]
        return snapshot is not None or uploads > 0

    def documents(self, actor: str, with_evidence: bool = False) -> list[dict]:
        """Each document type with its review stage, from inputs through recorded approval."""
        rows = []
        for doc in DOC_TYPES:
            meta = self.document(doc)
            draft = self.draft_state(actor, doc, with_evidence)
            approvals = self.approvals(doc)
            if draft is None:
                stage = "inputs_ready" if self.inputs_ready(doc) else "no_inputs"
            elif approvals and approvals[0]["document_sha256"] == draft["document_sha256"]:
                stage = "approved"
            elif draft["readiness"]["ready"]:
                stage = "ready"
            else:
                stage = "in_review" if draft["readiness"]["resolutions"] else "draft"
            rows.append(
                {
                    "type": doc,
                    "title": meta["title"],
                    "future": bool(meta.get("future")),
                    "stage": stage,
                    "draft": draft,
                    "approvals": approvals,
                }
            )
        return rows

    def provenance(self) -> dict:
        """Where the project's evidence came from, for the status bar on every page."""
        with self.database() as db:
            fetched = db.execute(
                "SELECT max(created_at) FROM requirements_snapshots WHERE project_id=?",
                (self.project_id,),
            ).fetchone()[0]
            uploads = db.execute(
                "SELECT count(*) FROM input_uploads WHERE project_id=?", (self.project_id,)
            ).fetchone()[0]
            default = next((r for r in self.connections(db) if r["document_type"] is None), None)
        return {
            "fetched_at": fetched,
            "uploads": uploads,
            "azure": {"org_url": default["org_url"], "project": default["project_name"]}
            if default
            else None,
        }

    def decrypt_original(self, row: sqlite3.Row) -> bytes:
        try:
            return self.cipher().decrypt(row["encrypted"])
        except InvalidToken:
            raise WorkspaceError(
                503, "The encrypted document cannot be decrypted with APP_ENCRYPTION_KEY."
            ) from None

    def original_blocks(self, doc: str, row: sqlite3.Row) -> list[dict]:
        from io import BytesIO

        from dhf.ingest.documents import docx_blocks

        raw = self.decrypt_original(row)
        with self.database() as db:
            tokens = [self.credential(r) for r in self.connections(db)]
            tokens += [self.github_token(slot) for slot in ("copilot", "repositories")]
        redactor = SecretRedactor([t for t in tokens if t])
        blocks, _ = docx_blocks(BytesIO(raw), redactor.word_paragraph)
        return blocks

    def existing_target(self, db: sqlite3.Connection, doc: str) -> sqlite3.Row | None:
        picked = db.execute(
            "SELECT original_id FROM review_targets WHERE project_id=? AND document_type=?",
            (self.project_id, doc),
        ).fetchone()
        if picked is not None:
            row = db.execute(
                """SELECT * FROM original_documents
                   WHERE project_id=? AND document_type=? AND id=? AND kind='original'""",
                (self.project_id, doc, picked["original_id"]),
            ).fetchone()
            if row is not None:
                return row
        return db.execute(
            """SELECT * FROM original_documents
               WHERE project_id=? AND document_type=? AND kind='original'
               ORDER BY created_at DESC LIMIT 1""",
            (self.project_id, doc),
        ).fetchone()

    def existing_state(self, actor: str, doc: str) -> dict:
        self.require_member(actor)
        self.document(doc)
        with self.database() as db:
            originals = db.execute(
                """SELECT id, filename, digest, version, created_by, created_at
                   FROM original_documents
                   WHERE project_id=? AND document_type=? AND kind='original'
                   ORDER BY created_at DESC""",
                (self.project_id, doc),
            ).fetchall()
            files = db.execute(
                """SELECT id, kind, version, filename, digest, created_by, created_at
                   FROM original_documents
                   WHERE project_id=? AND document_type=?
                   ORDER BY created_at DESC""",
                (self.project_id, doc),
            ).fetchall()
            target = self.existing_target(db, doc)
        doc_outline = document_outline(self.original_blocks(doc, target)) if target else None
        return {
            "target_id": target["id"] if target else None,
            "originals": [dict(r) for r in originals],
            "files": [dict(r) for r in files],
            "outline": doc_outline,
        }

    def select_existing(self, actor: str, doc: str, original_id: str) -> dict:
        self.require_member(actor)
        self.document(doc)
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT id FROM original_documents
                   WHERE project_id=? AND document_type=? AND id=? AND kind='original'""",
                (self.project_id, doc, original_id),
            ).fetchone()
            if row is None:
                raise WorkspaceError(404, "Existing Word document not found.")
            prev = db.execute(
                "SELECT original_id FROM review_targets WHERE project_id=? AND document_type=?",
                (self.project_id, doc),
            ).fetchone()
            if prev is None or prev["original_id"] != original_id:
                db.execute(
                    "DELETE FROM review_findings WHERE project_id=? AND document_type=?",
                    (self.project_id, doc),
                )
            db.execute(
                """INSERT INTO review_targets (project_id, document_type, original_id, updated_at)
                   VALUES (?,?,?,?) ON CONFLICT(project_id, document_type)
                   DO UPDATE SET original_id=excluded.original_id,
                   updated_at=excluded.updated_at""",
                (self.project_id, doc, original_id, now()),
            )
        return self.existing_state(actor, doc)

    @staticmethod
    def finding_row(row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "original_id": row["original_id"],
            "finding": json.loads(row["finding"]),
            "status": row["status"],
            "decided_by": row["decided_by"],
            "decided_at": row["decided_at"],
            "rationale": row["rationale"],
        }

    def review_graph(self, actor: str, doc: str) -> dict:
        """Evidence for reviewing the existing document: everything except that document,
        which would otherwise be cited as evidence for itself."""
        graph = self.graph(actor, doc)
        own = {
            a["id"]
            for a in graph["artifacts"]
            if a["attributes"].get("input_role") == f"existing_{doc}"
        }
        return {
            **graph,
            "artifacts": [a for a in graph["artifacts"] if a["id"] not in own],
            "links": [
                link
                for link in graph.get("links", [])
                if link["src"] not in own and link["dst"] not in own
            ],
        }

    def existing_findings(self, actor: str, doc: str) -> dict:
        """Rule findings recomputed against the current evidence. A decision stays with a
        finding whose content is unchanged; undecided findings the evidence no longer
        produces are dropped. AI (AI-) and manual (F-M) findings are left alone."""
        self.require_member(actor)
        self.document(doc)
        with self.database() as db:
            target = self.existing_target(db, doc)
        if target is None:
            raise WorkspaceError(404, "Upload an existing Word document first.")
        blocks = self.original_blocks(doc, target)
        doc_outline = document_outline(blocks)
        graph = self.review_graph(actor, doc)
        cov = requirement_coverage(blocks, graph)
        spec, rules = load_spec(doc), review_rules()
        computed = document_findings(doc, doc_outline, blocks, spec, graph, rules)

        def content(finding: dict) -> str:
            return canonical({k: v for k, v in finding.items() if k != "id"})

        scope = (self.project_id, doc, target["id"])
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            held_rows = db.execute(
                """SELECT * FROM review_findings WHERE project_id=? AND document_type=?
                   AND original_id=? AND id LIKE 'F-%' AND id NOT LIKE 'F-M%'""",
                scope,
            ).fetchall()
            wanted = {content(item) for item in computed}
            kept = {}
            for row in held_rows:
                held = content(json.loads(row["finding"]))
                if row["status"] == "proposed" and held not in wanted:
                    db.execute(
                        """DELETE FROM review_findings WHERE project_id=? AND document_type=?
                           AND original_id=? AND id=?""",
                        (*scope, row["id"]),
                    )
                else:
                    kept[held] = int(row["id"][2:])
            number = max(kept.values(), default=0)
            for item in computed:
                if content(item) in kept:
                    continue
                number += 1
                item["id"] = f"F-{number:03d}"
                db.execute(
                    """INSERT INTO review_findings (
                           project_id, document_type, original_id, id, finding, status
                       ) VALUES (?,?,?,?,?,'proposed')""",
                    (*scope, item["id"], canonical(item)),
                )
            existing = db.execute(
                """SELECT * FROM review_findings
                   WHERE project_id=? AND document_type=? AND original_id=? ORDER BY id""",
                scope,
            ).fetchall()
        return {
            "original_id": target["id"],
            "filename": target["filename"],
            "outline": doc_outline,
            "coverage": cov,
            "findings": [self.finding_row(r) for r in existing],
        }

    def decide_findings(self, actor: str, doc: str, body: dict) -> dict:
        self.require_member(actor)
        self.document(doc)
        ids = body.get("ids")
        status = body.get("status")
        rationale = body.get("rationale", "")
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) for i in ids):
            raise WorkspaceError(400, "Select at least one finding.")
        if status not in ("approved", "rejected", "needs_clarification", "proposed"):
            raise WorkspaceError(400, "Choose approved, rejected, or needs_clarification.")
        if status != "proposed" and (not isinstance(rationale, str) or not rationale.strip()):
            raise WorkspaceError(422, "Enter a rationale for this review decision.")
        note_text = rationale.strip()[:2000] if isinstance(rationale, str) else ""
        at = now()
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            target = self.existing_target(db, doc)
            if target is None:
                raise WorkspaceError(404, "Upload an existing Word document first.")
            updated = 0
            for fid in dict.fromkeys(ids):
                updated += db.execute(
                    """UPDATE review_findings SET status=?, decided_by=?, decided_at=?, rationale=?
                       WHERE project_id=? AND document_type=? AND original_id=? AND id=?""",
                    (status, actor, at, note_text, self.project_id, doc, target["id"], fid),
                ).rowcount
            if not updated:
                raise WorkspaceError(404, "Finding not found.")
        self.log_event(
            doc,
            "findings_decided",
            None,
            actor,
            {"ids": list(dict.fromkeys(ids)), "status": status, "rationale": note_text},
            at=at,
        )
        return self.existing_findings(actor, doc)

    def add_manual_replace(self, actor: str, doc: str, body: dict) -> dict:
        self.require_member(actor)
        self.document(doc)
        find = body.get("find")
        replace = body.get("replace", "")
        if not isinstance(find, str) or not find.strip():
            raise WorkspaceError(422, "Enter the exact text to find.")
        if not isinstance(replace, str):
            raise WorkspaceError(422, "Enter the replacement text.")
        rules = review_rules()["manual_replace"]
        at = now()
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            target = self.existing_target(db, doc)
            if target is None:
                raise WorkspaceError(404, "Upload an existing Word document first.")
            count = db.execute(
                """SELECT count(*) FROM review_findings
                   WHERE project_id=? AND document_type=? AND original_id=? AND id LIKE 'F-M%'""",
                (self.project_id, doc, target["id"]),
            ).fetchone()[0]
            fid = f"F-M{count + 1:03d}"
            item = {
                "id": fid,
                "severity": rules["severity"],
                "category": rules["category"],
                "anchor": {"heading": None, "text": find},
                "evidence": [],
                "action": "replace",
                "proposed_text": replace,
                "comment": rules["comment"].format(find=find, replace=replace),
            }
            db.execute(
                """INSERT INTO review_findings (
                       project_id, document_type, original_id, id, finding, status,
                       decided_by, decided_at, rationale
                   ) VALUES (?,?,?,?,?,'approved',?,?,?)""",
                (
                    self.project_id,
                    doc,
                    target["id"],
                    fid,
                    canonical(item),
                    actor,
                    at,
                    "Manual find-and-replace",
                ),
            )
            saved = db.execute(
                """SELECT * FROM review_findings
                   WHERE project_id=? AND document_type=? AND original_id=? AND id=?""",
                (self.project_id, doc, target["id"], fid),
            ).fetchone()
        return self.finding_row(saved)

    def ai_review(self, actor: str, doc: str, llm: LLM) -> dict:
        """Run the AI over the existing document (ADR-055). Its checked edits replace the
        previous run's undecided AI findings; decided ones stay."""
        self.require_member(actor)
        profile = self.document(doc)
        with self.database() as db:
            target = self.existing_target(db, doc)
        if target is None:
            raise WorkspaceError(404, "Upload an existing Word document first.")
        self.existing_findings(actor, doc)  # rule findings first, so AI IDs follow them
        blocks = self.original_blocks(doc, target)
        graph = self.review_graph(actor, doc)
        result = review_document(
            doc,
            profile["title"],
            blocks,
            graph,
            llm,
            max_calls=int(setting("DHF_REVIEW_MAX_CALLS", "8")),
            part_chars=int(setting("DHF_REVIEW_PART_CHARS", "14000")),
        )
        at = now()
        with self.database() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """DELETE FROM review_findings WHERE project_id=? AND document_type=?
                   AND original_id=? AND id LIKE 'AI-%' AND status='proposed'""",
                (self.project_id, doc, target["id"]),
            )
            used = [
                int(r["id"][3:])
                for r in db.execute(
                    """SELECT id FROM review_findings WHERE project_id=? AND document_type=?
                       AND original_id=? AND id LIKE 'AI-%'""",
                    (self.project_id, doc, target["id"]),
                )
            ]
            start = max(used, default=0)
            for number, edit in enumerate(result["edits"], start=start + 1):
                db.execute(
                    """INSERT INTO review_findings (
                           project_id, document_type, original_id, id, finding, status
                       ) VALUES (?,?,?,?,?,'proposed')""",
                    (
                        self.project_id,
                        doc,
                        target["id"],
                        f"AI-{number:03d}",
                        canonical(as_finding(edit, f"AI-{number:03d}", result["model"])),
                    ),
                )
        summary = {k: v for k, v in result.items() if k != "edits"}
        summary["proposed"] = len(result["edits"])
        self.log_event(doc, "ai_review", None, actor, summary, at=at)
        return {**summary, "at": at}

    def generate_existing_redline(self, actor: str, doc: str) -> dict:
        """Apply approved findings to an encrypted copy using a temporary directory only."""
        self.require_member(actor)
        self.document(doc)
        with self.database() as db:
            target = self.existing_target(db, doc)
            if target is None:
                raise WorkspaceError(404, "Upload an existing Word document first.")
            approved_rows = db.execute(
                """SELECT finding FROM review_findings
                   WHERE project_id=? AND document_type=? AND original_id=? AND status='approved'
                   ORDER BY id""",
                (self.project_id, doc, target["id"]),
            ).fetchall()
            ver = (
                db.execute(
                    """SELECT coalesce(max(version), 0) FROM original_documents
                       WHERE project_id=? AND document_type=? AND kind='redline'""",
                    (self.project_id, doc),
                ).fetchone()[0]
                + 1
            )
        if not approved_rows:
            raise WorkspaceError(422, "Approve at least one finding before generating a redline.")
        approved = [json.loads(r["finding"]) for r in approved_rows]
        raw = self.decrypt_original(target)
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src.docx"
            out = Path(tmp) / "redline.docx"
            src.write_bytes(raw)
            stats = generate_redline(src, out, approved, author=DEFAULT_AUTHOR)
            prev = docx_preview(out)
            out_bytes = out.read_bytes()
        fid = uuid4().hex
        filename = f"{doc}_redline_v{ver}.docx"
        digest = hashlib.sha256(out_bytes).hexdigest()
        encrypted = self.cipher().encrypt(out_bytes)
        at = now()
        with self.database() as db:
            db.execute(
                """INSERT INTO original_documents (
                       project_id, id, document_type, kind, version, filename, digest,
                       encrypted, created_by, created_at
                   ) VALUES (?,?,?,'redline',?,?,?,?,?,?)""",
                (self.project_id, fid, doc, ver, filename, digest, encrypted, actor, at),
            )
        self.log_event(
            doc,
            "redline",
            ver,
            actor,
            {"file_id": fid, "filename": filename, **stats},
            at=at,
        )
        return {
            "file_id": fid,
            "version": ver,
            "filename": filename,
            "stats": stats,
            "preview": prev,
        }

    def download_existing_file(self, actor: str, doc: str, file_id: str) -> tuple[str, bytes]:
        self.require_member(actor)
        self.document(doc)
        with self.database() as db:
            row = db.execute(
                """SELECT filename, encrypted FROM original_documents
                   WHERE project_id=? AND document_type=? AND id=?""",
                (self.project_id, doc, file_id),
            ).fetchone()
        if row is None:
            raise WorkspaceError(404, "Review document file not found.")
        return row["filename"], self.decrypt_original(row)

    def _matches_expected(self, raw: bytes, expected_row: sqlite3.Row | None) -> bool:
        if expected_row is None:
            return True
        if hashlib.sha256(raw).hexdigest() == expected_row["digest"]:
            return True
        from io import BytesIO

        from dhf.ingest.documents import docx_blocks

        try:
            up_blocks, _ = docx_blocks(BytesIO(raw))
            exp_blocks, _ = docx_blocks(BytesIO(self.decrypt_original(expected_row)))
        except Exception:
            return False
        up_heads = {b["text"].strip().lower() for b in up_blocks if b.get("kind") == "heading"}
        exp_heads = {b["text"].strip().lower() for b in exp_blocks if b.get("kind") == "heading"}
        if up_heads and exp_heads and (up_heads & exp_heads):
            return True
        up_paras = {
            b["text"].strip() for b in up_blocks if b.get("kind") == "para" and b.get("text")
        }
        exp_paras = {
            b["text"].strip() for b in exp_blocks if b.get("kind") == "para" and b.get("text")
        }
        return bool(up_paras & exp_paras)

    def upload_reviewed_copy(self, actor: str, doc: str, filename: str, raw: bytes) -> dict:
        self.require_member(actor)
        self.document(doc)
        name = Path(filename or f"{doc}_reviewed.docx").name
        if Path(name).suffix.lower() != ".docx" or not raw:
            raise WorkspaceError(400, "Upload a valid Word (.docx) reviewed copy.")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "reviewed.docx"
            path.write_bytes(raw)
            try:
                revisions = inspect_revisions(path)
                prev = docx_preview(path)
            except Exception:
                raise WorkspaceError(400, "Could not read that Word (.docx) file.") from None
        with self.database() as db:
            latest_redline = db.execute(
                """SELECT * FROM original_documents
                   WHERE project_id=? AND document_type=? AND kind='redline'
                   ORDER BY version DESC, created_at DESC LIMIT 1""",
                (self.project_id, doc),
            ).fetchone()
            ver = (
                db.execute(
                    """SELECT coalesce(max(version), 0) FROM original_documents
                       WHERE project_id=? AND document_type=? AND kind='reviewed'""",
                    (self.project_id, doc),
                ).fetchone()[0]
                + 1
            )
        unrelated = not self._matches_expected(raw, latest_redline)
        warning = (
            "This file does not appear to match the redline copy produced for this document."
            if unrelated
            else None
        )
        fid = uuid4().hex
        digest = hashlib.sha256(raw).hexdigest()
        encrypted = self.cipher().encrypt(raw)
        at = now()
        with self.database() as db:
            db.execute(
                """INSERT INTO original_documents (
                       project_id, id, document_type, kind, version, filename, digest,
                       encrypted, created_by, created_at
                   ) VALUES (?,?,?,'reviewed',?,?,?,?,?,?)""",
                (self.project_id, fid, doc, ver, name, digest, encrypted, actor, at),
            )
        self.log_event(
            doc,
            "reviewed_upload",
            ver,
            actor,
            {"file_id": fid, "filename": name, "revisions": revisions, "unrelated": unrelated},
            at=at,
        )
        return {
            "file_id": fid,
            "version": ver,
            "filename": name,
            "revisions": revisions,
            "unrelated": unrelated,
            "warning": warning,
            "preview": prev,
        }

    def finalize_existing(self, actor: str, doc: str, body: dict) -> dict:
        self.require_member(actor)
        self.document(doc)
        if body.get("confirm") is not True:
            raise WorkspaceError(422, "Confirm finalization before accepting remaining revisions.")
        with self.database() as db:
            reviewed = db.execute(
                """SELECT * FROM original_documents
                   WHERE project_id=? AND document_type=? AND kind='reviewed'
                   ORDER BY version DESC, created_at DESC LIMIT 1""",
                (self.project_id, doc),
            ).fetchone()
            redline = db.execute(
                """SELECT * FROM original_documents
                   WHERE project_id=? AND document_type=? AND kind='redline'
                   ORDER BY version DESC, created_at DESC LIMIT 1""",
                (self.project_id, doc),
            ).fetchone()
            ver = (
                db.execute(
                    """SELECT coalesce(max(version), 0) FROM original_documents
                       WHERE project_id=? AND document_type=? AND kind='final'""",
                    (self.project_id, doc),
                ).fetchone()[0]
                + 1
            )
        source = reviewed or redline
        if source is None:
            raise WorkspaceError(404, "Generate a redline or upload a reviewed copy first.")
        raw = self.decrypt_original(source)
        if (
            reviewed is not None
            and redline is not None
            and not self._matches_expected(raw, redline)
        ):
            if body.get("confirm_unrelated") is not True:
                raise WorkspaceError(
                    409,
                    "The uploaded reviewed copy does not match the redline copy. "
                    "Confirm explicitly to finalize this file anyway.",
                )
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.docx"
            out = Path(tmp) / "final.docx"
            src.write_bytes(raw)
            done = accept_all(src, out)
            final_bytes = out.read_bytes()
        fid = uuid4().hex
        filename = f"{doc}_FINAL_v{ver}.docx"
        digest = hashlib.sha256(final_bytes).hexdigest()
        encrypted = self.cipher().encrypt(final_bytes)
        at = now()
        with self.database() as db:
            db.execute(
                """INSERT INTO original_documents (
                       project_id, id, document_type, kind, version, filename, digest,
                       encrypted, created_by, created_at
                   ) VALUES (?,?,?,'final',?,?,?,?,?,?)""",
                (self.project_id, fid, doc, ver, filename, digest, encrypted, actor, at),
            )
        self.log_event(
            doc,
            "finalized",
            ver,
            actor,
            {"file_id": fid, "filename": filename, "accepted": done["accepted"]},
            at=at,
        )
        return {
            "file_id": fid,
            "version": ver,
            "filename": filename,
            "accepted": done["accepted"],
            "revisions": done["after"],
        }

    def project_graph(self, actor: str) -> dict:
        return selected_scope(merged_graph([self.graph(actor, doc) for doc in DOC_TYPES]))

    def insights(self, actor: str) -> dict:
        """The project's merged evidence, requirement trace and grouped gap findings."""
        graph = self.project_graph(actor)
        manifests = [m for doc in DOC_TYPES if (m := self.manifest(doc)) is not None]
        findings, blind, rules = evidence_findings(graph, manifests)
        groups = gap_groups(findings, blind, [r for group in rules.values() for r in group])
        return {"graph": graph, "trace": requirement_trace(graph), "groups": groups}
