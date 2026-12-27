"""Applies follows and unfollows slowly, then checks what really changed."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from .core import Account
from .platforms.base import ActionRejectedError, Platform, PlatformError, RateLimitError

PAUSE_SECONDS = 2.0


@dataclass
class RunResult:
    followed: list[Account] = field(default_factory=list)
    unfollowed: list[Account] = field(default_factory=list)
    # Each with the reason it didn't work.
    failed_follows: list[tuple[Account, str]] = field(default_factory=list)
    failed_unfollows: list[tuple[Account, str]] = field(default_factory=list)
    stopped: str = ""  # Why the run ended early, if it did.
    # Keys of everyone followed after the run. None if that couldn't be checked.
    following_now: Optional[set[str]] = None


def apply_changes(
    platform: Platform,
    follows: list[Account],
    unfollows: list[Account],
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = print,
) -> RunResult:
    result = RunResult()
    steps = [("Follow", platform.follow, account, result.followed, result.failed_follows) for account in follows]
    steps += [
        ("Unfollow", platform.unfollow, account, result.unfollowed, result.failed_unfollows)
        for account in unfollows
    ]
    can_check = True

    try:
        for number, (verb, action, account, done, failed) in enumerate(steps, start=1):
            if number > 1:
                sleep(PAUSE_SECONDS)
            label = f"[{number}/{len(steps)}] {verb} {account.username}"
            try:
                action(account)
            except ActionRejectedError as error:
                failed.append((account, str(error)))
                log(f"{label}: failed ({error})")
            else:
                done.append(account)
                log(f"{label}: ok")
    except RateLimitError as error:
        result.stopped = str(error)
        can_check = False  # Asking for more right away would make it worse.
    except PlatformError as error:
        result.stopped = str(error)
    except KeyboardInterrupt:
        result.stopped = "You stopped the run."

    if can_check and (result.followed or result.unfollowed):
        _check(platform, result, sleep, log)
    return result


def _check(
    platform: Platform,
    result: RunResult,
    sleep: Callable[[float], None],
    log: Callable[[str], None],
) -> None:
    """Move changes that were accepted but didn't happen to the failed lists."""
    try:
        sleep(PAUSE_SECONDS)
        now = {account.key for account in platform.get_following()}
    except (PlatformError, KeyboardInterrupt) as error:
        log(f"Couldn't check the changes: {error or 'stopped'}")
        return

    result.following_now = now
    ignored = "accepted, but it had no effect"
    result.failed_follows += [(account, ignored) for account in result.followed if account.key not in now]
    result.followed = [account for account in result.followed if account.key in now]
    result.failed_unfollows += [(account, ignored) for account in result.unfollowed if account.key in now]
    result.unfollowed = [account for account in result.unfollowed if account.key not in now]
