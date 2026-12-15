"""Read-only GitHub REST client: every request is a GET, checked before it leaves."""

from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlsplit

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


def site(host: str) -> str:
    """The registrable part of a host, enough to tell github.com from a look-alike."""
    return ".".join(host.lower().split(".")[-2:])


def refuse_writes(request: httpx.Request) -> None:
    if request.method != "GET":
        raise GitHubError(500, "GitHub access is read-only.")


class GitHubReader:
    def __init__(self, api_url: str, token: str, timeout: float = 20) -> None:
        self.api_url = api_url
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

    def get(self, path: str, params: dict | None = None) -> httpx.Response:
        try:
            response = self.client.get(path, params=params)
        except httpx.TransportError:
            raise GitHubError(
                502,
                f"Could not reach GitHub at {self.api_url}. Check the address and your network.",
            ) from None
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
            same = url.startswith("https://") and site(host) == site(
                urlsplit(self.api_url).hostname or ""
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


def parse_expiry(value: str) -> str | None:
    """GitHub sends "2027-01-10 12:00:00 UTC"; store ISO 8601."""
    for pattern in ("%Y-%m-%d %H:%M:%S %Z", "%Y-%m-%d %H:%M:%S %z"):
        try:
            return datetime.strptime(value, pattern).replace(tzinfo=UTC).isoformat()
        except ValueError:
            continue
    return None
