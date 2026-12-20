"""Validated Azure DevOps Services connections and project-scoped, read-only imports."""

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx
import yaml
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from dhf.config import setting
from dhf.ingest.ado import ADO, DEFAULT_FOLLOW
from dhf.ingest.discovery import id_field_candidates

DOC_TYPES = ("sad", "sdd", "sstr", "drr", "sfmea")
REQUIREMENT_TYPES = {"user_need", "system_req", "software_req"}
MAX_ITEMS = 5000


class WorkspaceError(Exception):
    def __init__(
        self, status: int, message: str, action: str | None = None, url: str | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.action = action
        self.url = url  # where the action happens, e.g. GitHub's SSO authorization page


class GitHubTokenInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot: Literal["copilot", "repositories"]
    token: SecretStr | None = None
    api_url: str = Field(default="https://api.github.com", max_length=250)
    expiry: datetime | None = None
    same_as_copilot: bool = False

    def validated(self) -> dict:
        token = self.token.get_secret_value().strip() if self.token else ""
        if self.same_as_copilot and self.slot != "repositories":
            raise WorkspaceError(400, "Only the repositories token can reuse the Copilot token.")
        if not token and not self.same_as_copilot:
            raise WorkspaceError(400, "Paste a token.")
        if token and not re.fullmatch(r"[A-Za-z0-9_]{16,255}", token):
            raise WorkspaceError(
                400, "Paste a GitHub token: at least 16 letters, digits and underscores."
            )
        url = self.api_url.strip().rstrip("/")
        parts = urlsplit(url)
        local = parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1")
        if not (parts.scheme == "https" or local) or not parts.hostname or parts.query:
            raise WorkspaceError(
                400, "Use the HTTPS GitHub API address, like https://api.github.com."
            )
        if self.expiry is not None and self.expiry.tzinfo is None:
            raise WorkspaceError(400, "Set a timezone-aware expiry.")
        return {
            "slot": self.slot,
            "token": token or None,
            "api_url": url,
            "expiry": self.expiry.astimezone(UTC).isoformat() if self.expiry else None,
            "same_as_copilot": self.same_as_copilot,
        }


class RepoInput(BaseModel):
    """A GitHub repository to read: owner/name (a pasted URL is fine), branch, include paths."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    repo: str = Field(min_length=1, max_length=250)
    branch: str = Field(default="", max_length=250)
    paths: list[str] = Field(default_factory=list, max_length=20)

    def validated(self) -> dict:
        repo = re.sub(r"^https?://[^/]+/", "", self.repo).strip("/").removesuffix(".git")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo) or ".." in repo:
            raise WorkspaceError(400, "Name the repository as owner/name, like kestrel-dev/pump.")
        if self.branch and (not re.fullmatch(r"[\w./-]+", self.branch) or ".." in self.branch):
            raise WorkspaceError(400, "Use a branch name of letters, digits, '.', '_', '-' or '/'.")
        paths = [p.strip().strip("/") for p in self.paths if p.strip().strip("/")]
        if any(not re.fullmatch(r"[\w./ -]+", p) or ".." in p.split("/") for p in paths):
            raise WorkspaceError(400, "Use folder paths inside the repository, like src/pump.")
        return {"repo": repo, "branch": self.branch, "paths": paths}


class ConnectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    document_type: Literal["sad", "sdd", "sstr", "drr", "sfmea"] | None = None
    org_url: str = Field(min_length=1, max_length=250)
    project_name: str = Field(min_length=1, max_length=128)
    query_type: Literal["saved_query", "wiql", "area_path", "work_item_ids"]
    query_value: str = Field(min_length=1, max_length=40_000)
    pat: SecretStr | None = None
    pat_expiry: datetime | None = None
    test_plan_ids: list[int] = Field(default_factory=list, max_length=100)
    test_run_ids: list[int] = Field(default_factory=list, max_length=100)

    def validated(self) -> dict:
        values = self.model_dump(mode="json", exclude={"pat", "pat_expiry"})
        values["org_url"] = organization_url(self.org_url)
        if self.project_name in {".", ".."} or re.search(r"[/\\%\x00-\x1f\x7f]", self.project_name):
            raise WorkspaceError(400, "Enter the Azure DevOps project name.")
        if self.query_type == "saved_query":
            try:
                values["query_value"] = str(UUID(self.query_value))
            except ValueError:
                raise WorkspaceError(400, "Enter the Saved Query ID as a GUID.") from None
        if self.query_type == "work_item_ids":
            values["query_value"] = ", ".join(map(str, item_ids(self.query_value)))
        if self.query_type == "area_path" and len(self.query_value) > 400:
            raise WorkspaceError(400, "Enter an Azure DevOps Area Path of at most 400 characters.")
        for key in ("test_plan_ids", "test_run_ids"):
            if any(not 0 < value <= 2**31 - 1 for value in values[key]):
                raise WorkspaceError(400, "Test plan and run IDs must be positive integers.")
            values[key] = sorted(set(values[key]))
        if self.pat is not None and not re.fullmatch(
            r"[A-Za-z0-9_-]{16,256}", self.pat.get_secret_value()
        ):
            raise WorkspaceError(400, "Enter a Personal Access Token from Azure DevOps.")
        if self.pat_expiry is not None and (self.pat_expiry.tzinfo is None or self.pat is None):
            raise WorkspaceError(400, "Set a timezone-aware expiry when saving a new PAT.")
        return values


class ProjectInput(BaseModel):
    """Project metadata. Only `name` and `release` drive behaviour; the rest is display."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    product: str = Field(default="", max_length=120)
    version: str = Field(default="", max_length=40)
    release: str = Field(min_length=1, max_length=40, pattern=r"^[\w.-]+$")
    repository_url: str = Field(default="", max_length=300, pattern=r"^(https://\S+)?$")
    ado_project: str = Field(default="", max_length=128)
    business_unit: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=2000)


def item_ids(value: str) -> list[int]:
    parts = value.split(",")
    if not all(re.fullmatch(r"[0-9]{1,10}", part.strip()) for part in parts):
        raise WorkspaceError(400, "Enter comma-separated work item IDs.")
    ids = list(dict.fromkeys(int(part) for part in parts))
    if len(ids) > MAX_ITEMS or any(not 0 < item <= 2**31 - 1 for item in ids):
        raise WorkspaceError(400, f"Enter up to {MAX_ITEMS} valid work item IDs.")
    return ids


def organization_url(value: str) -> str:
    try:
        parts = urlsplit(value)
        match = re.fullmatch(r"/([A-Za-z0-9][A-Za-z0-9-]{0,63})/?", parts.path)
        legacy = re.fullmatch(r"([a-z0-9][a-z0-9-]{0,63})\.visualstudio\.com", parts.netloc.lower())
        if parts.scheme == "https" and not parts.query and not parts.fragment:
            if parts.netloc.lower() == "dev.azure.com" and match:
                return "https://dev.azure.com/" + match[1].lower()
            if legacy and parts.path in ("", "/"):
                return "https://dev.azure.com/" + legacy[1]
    except ValueError:
        pass
    raise WorkspaceError(400, "Use the HTTPS organization URL, like https://dev.azure.com/my-org.")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


class WorkspaceADO(ADO):
    """Use the existing graph normalization and ADO batching with an explicit selector."""

    def __init__(self, connection: dict, pat: str, document_type: str) -> None:
        path = Path(setting("APP_ADO_MAPPING", "specs/ado_workspace_mapping.yaml"))
        mapping = yaml.safe_load(path.read_text(encoding="utf-8"))
        mapping["default_work_item_type"] = "document_section"
        self.connection = connection
        self.document_type = document_type
        self.selected_runs: list[dict] | None = None
        self.run_results: dict[str, list[dict]] = {}
        super().__init__(
            connection["org_url"],
            connection["project_name"],
            pat,
            # Code comes from GitHub here: an ADO_DEVICE_REPO left in .env must not make a
            # work-item fetch read ADO Git, which a Work Items PAT cannot (401 "PAT rejected").
            {"follow": {"types": list(DEFAULT_FOLLOW)}, "history": False, "repository": ""},
            trust_env=False,
            mapping=mapping,
        )
        self.read_only = True

    @property
    def seeded(self) -> bool:
        return True

    def workitems(self, since: str | None = None) -> list[dict]:
        query_type = self.connection["query_type"]
        value = self.connection["query_value"]
        params = {"$top": MAX_ITEMS + 1}
        if query_type == "work_item_ids":
            ids = item_ids(value)
        else:
            if query_type == "saved_query":
                matches = self.request("GET", f"/_apis/wit/wiql/{value}", params=params)
            else:
                if query_type == "area_path":
                    project = self.project.replace("'", "''")
                    area = value.replace("'", "''")
                    value = (
                        "SELECT [System.Id] FROM WorkItems "
                        f"WHERE [System.TeamProject] = '{project}' AND "
                        f"([System.AreaPath] = '{area}' OR [System.AreaPath] UNDER '{area}')"
                    )
                matches = self.request("POST", "/_apis/wit/wiql", {"query": value}, params)
            ids = list(
                dict.fromkeys(
                    [item["id"] for item in matches.get("workItems", [])]
                    + [
                        link[key]["id"]
                        for link in matches.get("workItemRelations", [])
                        for key in ("source", "target")
                        if link.get(key)
                    ]
                )
            )
            if len(ids) >= MAX_ITEMS + 1 or len(matches.get("workItemRelations", [])) > MAX_ITEMS:
                raise WorkspaceError(
                    422, f"The query is too broad. Select up to {MAX_ITEMS} items."
                )

        items = self.fetch(ids)
        self.use_document_ids(items)
        # The test cases that verify the selection, for every document: without them the
        # trace has no verification links.
        related = {
            int(relation["url"].rsplit("/", 1)[-1])
            for item in items
            for relation in item.get("relations", [])
            if relation["rel"] == "Microsoft.VSTS.Common.TestedBy-Forward"
            and relation["url"].rsplit("/", 1)[-1].isdigit()
        }
        if self.runs_read():
            for run in self.test_runs():
                path = f"/_apis/test/runs/{run['id']}/results"
                results = self.collection(path)
                self.run_results[path] = results
                related.update(
                    int(ident)
                    for result in results
                    if (ident := str((result.get("testCase") or {}).get("id", ""))).isdigit()
                )
        related.difference_update(item["id"] for item in items)
        if len(items) + len(related) > MAX_ITEMS:
            raise WorkspaceError(422, "The selection and its linked test cases are too broad.")
        items.extend(self.fetch(sorted(related)))
        return items

    def use_document_ids(self, items: list[dict]) -> None:
        """Name items by the document ID field their type carries (SPEC-X-12), as Word
        documents cite them, when exactly one field holds such IDs for every work-item type
        of that kind; otherwise they stay ADO-<id>."""
        kinds = self.mapping["work_item_types"]
        fields: dict[str, set[str]] = {}
        for typ, found in id_field_candidates(items).items():
            if typ in kinds:
                kind = kinds[typ]
                fields[kind] = fields[kind] & set(found) if kind in fields else set(found)
        chosen = {kind: next(iter(f)) for kind, f in fields.items() if len(f) == 1}
        self.mapping["id_fields"] = {**chosen, **self.mapping.get("id_fields", {})}

    def collection(self, path: str, params: dict | None = None) -> list[dict]:
        if path in self.run_results:
            return self.run_results[path]
        return super().collection(path, params)

    def fetch(self, ids: list[int]) -> list[dict]:
        return [
            item
            for item in super().fetch(ids)
            if (item["fields"].get("System.TeamProject") or "").casefold()
            == self.project.casefold()
        ]

    def runs_read(self) -> bool:
        return self.document_type == "sstr" and bool(
            self.connection["test_plan_ids"] or self.connection["test_run_ids"]
        )

    def test_runs(self) -> list[dict]:
        if not self.runs_read():
            return []
        if self.selected_runs is not None:
            return self.selected_runs
        runs = {
            run["id"]: run
            for plan in self.connection["test_plan_ids"]
            for run in self.collection("/_apis/test/runs", {"planId": plan})
        }
        for run in self.connection["test_run_ids"]:
            runs[run] = self.request("GET", f"/_apis/test/runs/{run}")
        self.selected_runs = list(runs.values())
        return self.selected_runs

    def test_connection(self) -> list[str]:
        self.request("GET", "/_apis/wit/workitemtypes")
        verified = ["Work Items (Read)"]
        if self.document_type == "sstr":
            self.request("GET", "/_apis/test/runs", params={"$top": 1})
            verified.append("Test Management (Read)")
        return verified


def translate_ado_error(error: Exception) -> WorkspaceError:
    if isinstance(error, PermissionError):
        message = (
            "The PAT has expired."
            if "expired" in str(error).lower()
            else ("Azure DevOps rejected the PAT. It may be invalid, revoked or expired.")
        )
        return WorkspaceError(401, message, "Update PAT")
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        if status == 403:
            return WorkspaceError(
                403,
                "Azure DevOps denied access. Check project permissions and required PAT scopes.",
                "Update PAT",
            )
        if status == 404:
            return WorkspaceError(
                404, "Check the organization, project and selected query or test IDs."
            )
        if 300 <= status < 400 or status == 401:
            return WorkspaceError(401, "Azure DevOps requires a valid PAT.", "Update PAT")
        if status == 400:
            return WorkspaceError(
                422, "Azure DevOps rejected the selection. Check the query syntax and IDs."
            )
    return WorkspaceError(502, "Could not read Azure DevOps. Check the connection and try again.")
