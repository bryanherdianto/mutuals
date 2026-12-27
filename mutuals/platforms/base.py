"""What a social platform must provide. Everything else in the tool is shared."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Mapping

from ..core import Account


class PlatformError(Exception):
    """Something went wrong and the run should stop. The message is shown to the user."""


class AuthError(PlatformError):
    """The credentials are missing, wrong or not allowed to do this."""


class RateLimitError(PlatformError):
    """The platform asked us to slow down."""


class ActionRejectedError(Exception):
    """The platform refused this one account. The run can go on with the others."""


class Platform(ABC):
    @classmethod
    @abstractmethod
    def from_env(cls, env: Mapping[str, str]) -> Platform:
        """Create the platform from environment values, or raise AuthError."""

    @abstractmethod
    def check_access(self) -> Account:
        """Return the signed-in account, or raise AuthError if it can't follow people."""

    # Both lists must be complete. If any part fails to load, raise PlatformError
    # instead of returning what you have: a missing follower would get unfollowed.
    @abstractmethod
    def get_followers(self) -> list[Account]: ...

    @abstractmethod
    def get_following(self) -> list[Account]: ...

    # Both raise ActionRejectedError if only this account is the problem.
    @abstractmethod
    def follow(self, account: Account) -> None: ...

    @abstractmethod
    def unfollow(self, account: Account) -> None: ...
