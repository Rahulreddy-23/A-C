"""Read-only GitHub REST client: every request is a GET, checked before it leaves."""

from datetime import UTC, datetime
from typing import Literal
from urllib.parse import quote, urlsplit

import httpx

TokenType = Literal["fine_grained", "classic", "oauth", "app_user", "unknown"]
PREFIXES: tuple[tuple[str, TokenType], ...] = (
    ("github_pat_", "fine_grained"),
    ("ghp_", "classic"),
    ("gho_", "oauth"),
    ("ghu_", "app_user"),
)


class GitHubError(Exception):
    def __init__(
        self, status: int, message: str, action: str | None = None, url: str | None = None
    ) -> None:
        super().__init__(message)
        self.status, self.action, self.url = status, action, url


def token_type(token: str) -> TokenType:
    for prefix, kind in PREFIXES:
        if token.startswith(prefix):
            return kind
    return "unknown"


TWO_LABEL_SUFFIXES = frozenset(
    {
        "ac.uk",
        "co.in",
        "co.jp",
        "co.nz",
        "co.uk",
        "co.za",
        "com.au",
        "com.br",
        "com.cn",
        "com.mx",
        "com.sg",
        "gov.uk",
        "net.au",
        "org.au",
        "org.uk",
    }
)


def site(host: str) -> str:
    """The registrable part of a host, enough to tell github.com from a look-alike.
    Returns '' for empty, single-label, or bare two-label public-suffix hosts."""
    labels = [part for part in host.strip().rstrip(".").lower().split(".") if part]
    if len(labels) < 2:
        return ""
    tail = ".".join(labels[-2:])
    if tail in TWO_LABEL_SUFFIXES:
        return ".".join(labels[-3:]) if len(labels) >= 3 else ""
    return tail


def refuse_writes(request: httpx.Request) -> None:
    if request.method != "GET":
        raise GitHubError(500, "GitHub access is read-only.")


class GitHubReader:
    def __init__(self, api_url: str, token: str, timeout: float = 20) -> None:
        self.api_url = api_url
        self.remaining: int | None = None  # GitHub's rate limit left, from the last answer
        self.client = httpx.Client(
            base_url=api_url,
            headers={
                "Authorization": "Bearer " + token,
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=timeout,
            trust_env=False,
            event_hooks={"request": [refuse_writes]},
        )

    def close(self) -> None:
        self.client.close()

    def get(
        self, path: str, params: dict | None = None, missing: str | None = None
    ) -> httpx.Response:
        try:
            response = self.client.get(path, params=params)
        except httpx.TransportError:
            raise GitHubError(
                502,
                f"Could not reach GitHub at {self.api_url}. Check the address and your network.",
            ) from None
        if (left := response.headers.get("X-RateLimit-Remaining", "")).isdigit():
            self.remaining = int(left)
        if response.status_code == 404 and missing:
            raise GitHubError(404, missing)
        if response.status_code == 401:
            raise GitHubError(
                401,
                "GitHub refused this token: it is invalid, expired or revoked.",
                "Replace token",
            )
        if response.status_code == 403 and "X-GitHub-SSO" in response.headers:
            _, _, url = response.headers["X-GitHub-SSO"].partition("url=")
            url = url.strip()
            host = urlsplit(url).hostname or ""
            api_host = urlsplit(self.api_url).hostname or ""
            same = (
                url.startswith("https://")
                and bool(site(host))
                and (
                    (api_host.lower() == "api.github.com" and site(host) == "github.com")
                    or host.lower().rstrip(".") == api_host.lower().rstrip(".")
                )
            )
            raise GitHubError(
                403,
                "This token needs SSO authorization for the organization.",
                "Authorize SSO",
                url if same else None,
            )
        if response.status_code == 403 and response.headers.get("X-RateLimit-Remaining") == "0":
            reset = int(response.headers.get("X-RateLimit-Reset", "0") or 0)
            local = datetime.fromtimestamp(reset, UTC).astimezone().strftime("%H:%M")
            raise GitHubError(429, f"GitHub rate limit reached; try again after {local}.")
        if response.status_code >= 400:
            raise GitHubError(502, f"GitHub answered {response.status_code} for {path}.")
        return response

    def whoami(self) -> dict:
        response = self.get("/user")
        expiry = response.headers.get("github-authentication-token-expiration")
        scopes = response.headers.get("X-OAuth-Scopes", "")
        return {
            "login": response.json().get("login"),
            "expiry": parse_expiry(expiry) if expiry else None,
            "scopes": [s.strip() for s in scopes.split(",") if s.strip()],
            "sso": None,  # /user is not an organisation resource: SSO shows on repository reads
        }

    # Repository reads for the knowledge base (ADR-053). All GET; caps are the caller's.
    def repository(self, repo: str) -> dict:
        found = f"Repository {repo} was not found, or this token cannot read it."
        return self.get(f"/repos/{repo}", missing=found).json()

    def head(self, repo: str, branch: str) -> str:
        found = f"Branch {branch} was not found in {repo}."
        return self.get(f"/repos/{repo}/commits/{quote(branch)}", missing=found).json()["sha"]

    def tarball(self, repo: str, sha: str, limit: int) -> bytes:
        first = self.get(f"/repos/{repo}/tarball/{sha}")
        too_large = f"The repository archive is larger than the {limit // 1_000_000} MB cap."
        if not first.is_redirect:
            if len(first.content) > limit:
                raise GitHubError(413, too_large)
            return first.content
        location = first.headers["location"]
        parts = urlsplit(location)
        if parts.scheme != "https" and parts.hostname not in ("localhost", "127.0.0.1"):
            raise GitHubError(502, "GitHub sent an unexpected download address.")
        # The download address carries its own short-lived grant: the token is not sent there.
        plain = httpx.Client(timeout=120, trust_env=False, event_hooks={"request": [refuse_writes]})
        data = bytearray()
        try:
            with plain.stream("GET", location) as response:
                if response.status_code >= 400:
                    raise GitHubError(502, f"GitHub's download answered {response.status_code}.")
                for part in response.iter_bytes():
                    data += part
                    if len(data) > limit:
                        raise GitHubError(413, too_large)
        except httpx.TransportError:
            raise GitHubError(502, "Could not download the repository archive.") from None
        finally:
            plain.close()
        return bytes(data)

    def pages(self, path: str, params: dict, cap: int) -> tuple[list[dict], bool]:
        """Newest first, 100 a page, up to cap; True when the cap cut the list."""
        items: list[dict] = []
        for page in range(1, cap // 100 + 2):
            batch = self.get(path, {**params, "per_page": 100, "page": page}).json()
            items += batch
            if len(items) >= cap:
                return items[:cap], len(items) > cap or len(batch) == 100
            if len(batch) < 100:
                break
        return items, False

    def commits(self, repo: str, sha: str, since: str, cap: int) -> tuple[list[dict], bool]:
        found, capped = self.pages(f"/repos/{repo}/commits", {"sha": sha, "since": since}, cap)
        return [
            {
                "sha": c["sha"],
                "message": c["commit"]["message"] or "",
                "url": c["html_url"],
                "date": (c["commit"].get("committer") or {}).get("date"),
            }
            for c in found
        ], capped

    def pulls(self, repo: str, cap: int) -> tuple[list[dict], bool]:
        query = {"state": "all", "sort": "updated", "direction": "desc"}
        found, capped = self.pages(f"/repos/{repo}/pulls", query, cap)
        return [
            {
                "number": p["number"],
                "title": p["title"] or "",
                "body": p.get("body") or "",
                "head": (p.get("head") or {}).get("ref") or "",
                "state": "merged" if p.get("merged_at") else p["state"],
                "url": p["html_url"],
                "revision": p.get("merge_commit_sha") or (p.get("head") or {}).get("sha") or "1",
            }
            for p in found
        ], capped

    def commit_files(self, repo: str, sha: str) -> list[str]:
        files = self.get(f"/repos/{repo}/commits/{sha}").json().get("files") or []
        return [f["filename"] for f in files]

    def pull_files(self, repo: str, number: int) -> list[str]:
        found, _ = self.pages(f"/repos/{repo}/pulls/{number}/files", {}, 300)
        return [f["filename"] for f in found]


def parse_expiry(value: str) -> str | None:
    """GitHub sends "2027-01-10 12:00:00 UTC"; store ISO 8601."""
    for pattern in ("%Y-%m-%d %H:%M:%S %Z", "%Y-%m-%d %H:%M:%S %z"):
        try:
            return datetime.strptime(value, pattern).replace(tzinfo=UTC).isoformat()
        except ValueError:
            continue
    return None
