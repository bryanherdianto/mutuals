"""The command line: preview, confirm, apply, summarize."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Callable, Mapping, Optional, Sequence

from .core import Account, SyncPlan, UnsafeDataError, build_plan
from .platforms import PLATFORMS
from .platforms.base import Platform, PlatformError
from .runner import RunResult, apply_changes
from .storage import BlockedAccounts, StorageError, load_env, load_exceptions

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MAX = 50


def main(
    argv: Optional[Sequence[str]] = None,
    root: Path = ROOT,
    platforms: Mapping[str, type[Platform]] = PLATFORMS,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    args = _parse_args(argv, platforms)
    try:
        return _run(args, root, platforms[args.platform], sleep)
    except (PlatformError, StorageError, UnsafeDataError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130


def _run(
    args: argparse.Namespace,
    root: Path,
    platform_class: type[Platform],
    sleep: Callable[[float], None],
) -> int:
    platform = platform_class.from_env(load_env(root / ".env"))
    exceptions_path = root / "exceptions" / f"{args.platform}.txt"
    exceptions = load_exceptions(exceptions_path)
    if not exceptions:
        print(f"Note: no exceptions found in {exceptions_path}")
    blocked = BlockedAccounts(root / "state" / f"{args.platform}.json")

    print(f"Signed in as {platform.check_access().username}. Loading your lists...")
    followers = platform.get_followers()
    following = platform.get_following()
    print(f"Followers: {len(followers)}. Following: {len(following)}.")

    plan = build_plan(followers, following, exceptions, set() if args.retry_blocked else blocked.keys)
    _print_plan(plan, blocked)
    if not plan.to_follow and not plan.to_unfollow:
        print("\nNothing to change.")
        return 0
    if args.dry_run:
        print("\nDry run: nothing was changed.")
        return 0

    print()
    follows = _confirm("Follow", plan.to_follow, args.max)
    unfollows = _confirm("Unfollow", plan.to_unfollow, args.max - len(follows))
    if not follows and not unfollows:
        print("Nothing was changed.")
        return 0

    print()
    result = apply_changes(platform, follows, unfollows, sleep=sleep)
    for account, reason in result.failed_follows:
        blocked.add(account.key, reason)
    for key in result.following_now or ():
        blocked.discard(key)
    blocked.save()

    _print_result(result)
    return 1 if result.stopped else 0


def _parse_args(argv: Optional[Sequence[str]], platforms: Mapping[str, type[Platform]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python3 -m mutuals",
        description="Follow back your followers and unfollow people who don't follow you.",
    )
    parser.add_argument("platform", choices=sorted(platforms))
    parser.add_argument("--dry-run", action="store_true", help="show the changes without making any")
    parser.add_argument(
        "--max",
        type=_positive_int,
        default=DEFAULT_MAX,
        metavar="N",
        help="most changes to make in one run (default: %(default)s)",
    )
    parser.add_argument(
        "--retry-blocked", action="store_true", help="try accounts that couldn't be followed before"
    )
    return parser.parse_args(argv)


def _positive_int(text: str) -> int:
    try:
        number = int(text)
    except ValueError:
        number = 0
    if number < 1:
        raise argparse.ArgumentTypeError("must be a whole number, 1 or more")
    return number


def _confirm(verb: str, accounts: list[Account], limit: int) -> list[Account]:
    """Ask about the accounts that fit in the limit. Return them, or [] for no."""
    if not accounts:
        return []
    if limit < 1:
        print(f"{verb}: skipped, this run is at its limit. Run again for the rest.")
        return []
    batch = accounts[:limit]
    count = f"{len(batch)}" if len(batch) == len(accounts) else f"the first {len(batch)} of {len(accounts)}"
    try:
        answer = input(f"{verb} {count}? [y/N] ")
    except EOFError:  # No keyboard attached, so nobody can say yes.
        print()
        return []
    return batch if answer.strip().lower() in ("y", "yes") else []


def _print_plan(plan: SyncPlan, blocked: BlockedAccounts) -> None:
    _print_accounts("To follow", plan.to_follow)
    _print_accounts("To unfollow", plan.to_unfollow)
    _print_accounts("Skipped, on your exception list", plan.skipped_exceptions)
    _print_accounts(
        "Skipped, couldn't be followed before",
        plan.skipped_blocked,
        [blocked.reason(account.key) for account in plan.skipped_blocked],
    )


def _print_accounts(title: str, accounts: list[Account], notes: Sequence[str] = ()) -> None:
    if not accounts:
        return
    print(f"\n{title} ({len(accounts)}):")
    width = max(len(account.username) for account in accounts)
    for index, account in enumerate(accounts):
        note = f"  ({notes[index]})" if notes else ""
        print(f"  {account.username:<{width}}  {account.url}{note}")


def _print_result(result: RunResult) -> None:
    if result.stopped:
        print(f"\nStopped early: {result.stopped}")
    checked = "" if result.following_now is not None else " (not checked)"
    print(f"\nFollowed: {len(result.followed)}{checked}. Unfollowed: {len(result.unfollowed)}{checked}.")
    for title, failed in (
        ("Couldn't follow, will be skipped from now on", result.failed_follows),
        ("Couldn't unfollow", result.failed_unfollows),
    ):
        _print_accounts(title, [account for account, _ in failed], [reason for _, reason in failed])
