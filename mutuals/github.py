"""GitHub, through its REST API."""

from __future__ import annotations

import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Mapping

from .core import Account

API_ROOT = "https://api.github.com"
TOKEN_NAME = "MUTUALS_GITHUB_TOKEN"
TIMEOUT_SECONDS = 30


class GitHubError(Exception):
    """Something went wrong and the run should stop. The message is shown to the user."""


class AuthError(GitHubError):
    """The token is missing, wrong or not allowed to do this."""


class RateLimitError(GitHubError):
    """GitHub asked us to slow down."""


class ActionRejectedError(Exception):
    """GitHub refused this one account. The run can go on with the others."""


@dataclass
class _Response:
    status: int
    headers: Mapping[str, str]  # Lower-case names.
    data: Any

    @property
    def message(self) -> str:
        return str(self.data.get("message", "")) if isinstance(self.data, dict) else ""


class GitHub:
    def __init__(self, token: str, api_root: str = API_ROOT) -> None:
        self._token = token
        self._api_root = api_root

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> GitHub:
        token = env.get(TOKEN_NAME, "").strip()
        if not token:
            raise AuthError(f"No GitHub token found. Copy .env.example to .env and set {TOKEN_NAME}.")
        return cls(token)

    def check_access(self) -> Account:
        """Return the signed-in account, or raise AuthError if it can't follow people."""
        response = self._read(f"{self._api_root}/user")
        # GitHub lists a classic token's scopes in this header.
        scopes = {scope.strip() for scope in response.headers.get("x-oauth-scopes", "").split(",")}
        if not scopes & {"user:follow", "user"}:
            raise AuthError(
                "This GitHub token can't follow people. Use a classic token with the "
                "user:follow scope: https://github.com/settings/tokens"
            )
        return _to_account(response.data)

    def get_followers(self) -> list[Account]:
        return self._read_list("/user/followers")

    def get_following(self) -> list[Account]:
        return self._read_list("/user/following")

    def follow(self, account: Account) -> None:
        self._change("PUT", account)

    def unfollow(self, account: Account) -> None:
        self._change("DELETE", account)

    def _read_list(self, path: str) -> list[Account]:
        """Return the whole list or raise, because a missing follower would get unfollowed."""
        accounts: list[Account] = []
        url = f"{self._api_root}{path}?per_page=100"
        while url:
            response = self._read(url)
            if not isinstance(response.data, list):
                raise GitHubError("GitHub sent a list in a format this tool doesn't understand.")
            accounts.extend(_to_account(item) for item in response.data)
            # Trust the Link header, not the page size: pages can come back short.
            url = _next_page(response.headers.get("link", ""))
            if url and not url.startswith(f"{self._api_root}/"):
                raise GitHubError("GitHub sent a next-page link to another site. Stopping.")
        return accounts

    def _read(self, url: str) -> _Response:
        response = self._request("GET", url)
        if response.status != 200:
            raise GitHubError(f"GitHub returned an error ({_describe(response)}). Try again later.")
        return response

    def _change(self, method: str, account: Account) -> None:
        username = urllib.parse.quote(account.username, safe="")
        response = self._request(method, f"{self._api_root}/user/following/{username}")
        if response.status in (204, 304):
            return
        if response.status in (403, 404, 422):
            raise ActionRejectedError(_describe(response))
        raise GitHubError(f"GitHub returned an error ({_describe(response)}). Try again later.")

    def _request(self, method: str, url: str) -> _Response:
        request = urllib.request.Request(
            url,
            method=method,
            data=b"" if method == "PUT" else None,  # Sends the Content-Length: 0 GitHub wants.
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self._token}",
                "User-Agent": "mutuals",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        try:
            try:
                raw = urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS)
            except urllib.error.HTTPError as error:
                raw = error  # An HTTPError is also a readable response.
            with raw:
                body = raw.read()
                status = raw.getcode()
                headers = {name.lower(): value for name, value in raw.headers.items()}
        except (OSError, http.client.HTTPException) as error:
            raise GitHubError(f"Couldn't reach GitHub: {error}") from error

        try:
            data = json.loads(body) if body else None
        except ValueError:
            data = None
        response = _Response(status, headers, data)

        if status == 401:
            raise AuthError("GitHub rejected the token. It may be wrong, expired or revoked.")
        if _is_rate_limit(response):
            retry_at = time.strftime("%H:%M:%S", time.localtime(_retry_time(headers)))
            raise RateLimitError(f"GitHub asked us to slow down. Try again after {retry_at}.")
        return response


def _to_account(item: Any) -> Account:
    try:
        return Account(
            username=item["login"],
            url=item["html_url"],
            can_follow_back=item.get("type", "User") != "Organization",
        )
    except (KeyError, TypeError, AttributeError) as error:
        raise GitHubError("GitHub sent an account in a format this tool doesn't understand.") from error


def _next_page(link_header: str) -> str:
    match = re.search(r'<([^>]+)>;\s*rel="next"', link_header)
    return match.group(1) if match else ""


def _describe(response: _Response) -> str:
    return f"{response.status} {response.message}".strip()


def _is_rate_limit(response: _Response) -> bool:
    if response.status == 429:
        return True
    return response.status == 403 and (
        "retry-after" in response.headers
        or response.headers.get("x-ratelimit-remaining") == "0"
        or "rate limit" in response.message.lower()
    )


def _retry_time(headers: Mapping[str, str]) -> float:
    try:
        if "retry-after" in headers:
            return time.time() + int(headers["retry-after"])
        if headers.get("x-ratelimit-remaining") == "0":
            return float(headers["x-ratelimit-reset"])
    except (KeyError, ValueError):
        pass
    return time.time() + 60  # GitHub's advice when it gives no time.
