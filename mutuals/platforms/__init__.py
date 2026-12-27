"""The platforms the tool knows. Add new ones to PLATFORMS."""

from __future__ import annotations

from .base import Platform
from .github import GitHubPlatform

PLATFORMS: dict[str, type[Platform]] = {
    "github": GitHubPlatform,
}
