"""Decides who to follow and unfollow. No network, no files, no platform details."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import AbstractSet, Iterable


@dataclass(frozen=True)
class Account:
    username: str
    url: str = ""
    # False for accounts that can never follow anyone, such as GitHub organizations.
    can_follow_back: bool = True

    @property
    def key(self) -> str:
        """The form used for comparisons, so that case never matters."""
        return self.username.lower()


@dataclass
class SyncPlan:
    to_follow: list[Account] = field(default_factory=list)
    to_unfollow: list[Account] = field(default_factory=list)
    # Accounts that would have changed if they weren't exceptions.
    skipped_exceptions: list[Account] = field(default_factory=list)
    # Accounts that rejected an earlier follow.
    skipped_blocked: list[Account] = field(default_factory=list)


class UnsafeDataError(Exception):
    """The lists look wrong, so acting on them could unfollow everyone."""


def build_plan(
    followers: Iterable[Account],
    following: Iterable[Account],
    exceptions: AbstractSet[str] = frozenset(),
    blocked: AbstractSet[str] = frozenset(),
) -> SyncPlan:
    """Compare both lists. `exceptions` and `blocked` hold Account.key values."""
    # Keyed by username, which also removes duplicates from shifting pages.
    followers_by_key = {account.key: account for account in followers}
    following_by_key = {account.key: account for account in following}

    if following_by_key and not followers_by_key:
        raise UnsafeDataError(
            "Your follower list came back empty, so everyone you follow would be "
            "unfollowed. Stopping in case that is a glitch."
        )

    plan = SyncPlan()
    for key, account in followers_by_key.items():
        if key in following_by_key:
            continue
        if key in exceptions:
            plan.skipped_exceptions.append(account)
        elif key in blocked:
            plan.skipped_blocked.append(account)
        else:
            plan.to_follow.append(account)

    for key, account in following_by_key.items():
        if key in followers_by_key or not account.can_follow_back:
            continue
        if key in exceptions:
            plan.skipped_exceptions.append(account)
        else:
            plan.to_unfollow.append(account)

    return plan
