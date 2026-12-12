"""'Sign in with GitHub' (OAuth web flow). Tokens are returned to the caller, never stored."""

from urllib.parse import urlencode

import httpx

from dhf.config import setting
from dhf.workspace.sources import WorkspaceError


def config() -> dict | None:
    """None when GitHub sign-in is off; refuses a half-configured or open-to-anyone setup."""
    client_id = setting("DHF_GITHUB_CLIENT_ID").strip()
    if not client_id:
        return None
    secret = setting("DHF_GITHUB_CLIENT_SECRET").strip()
    allowed = [n.strip().lower() for n in setting("DHF_GITHUB_ALLOWED").split(",") if n.strip()]
    if not secret or not allowed:
        raise WorkspaceError(
            500, "GitHub sign-in needs DHF_GITHUB_CLIENT_SECRET and DHF_GITHUB_ALLOWED."
        )
    return {"client_id": client_id, "secret": secret, "allowed": allowed}


def authorize_url(app: dict, redirect: str, state: str) -> str:
    query = {"client_id": app["client_id"], "redirect_uri": redirect, "state": state}
    return "https://github.com/login/oauth/authorize?" + urlencode(query)


def sign_in(app: dict, code: str, redirect: str) -> tuple[str, str]:
    """Exchange the one-time code for (lower-cased username, user token)."""
    try:
        with httpx.Client(timeout=20, headers={"Accept": "application/json"}) as client:
            reply = client.post(
                "https://github.com/login/oauth/access_token",
                data={
                    "client_id": app["client_id"],
                    "client_secret": app["secret"],
                    "code": code,
                    "redirect_uri": redirect,
                },
            )
            token = reply.raise_for_status().json()["access_token"]
            user = client.get(
                "https://api.github.com/user", headers={"Authorization": f"Bearer {token}"}
            )
            return user.raise_for_status().json()["login"].lower(), token
    except (httpx.HTTPError, KeyError, ValueError):
        raise WorkspaceError(401, "GitHub sign-in failed. Try again.") from None
