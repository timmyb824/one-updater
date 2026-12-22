"""tldr package manager implementation."""

from .base import PackageManager


class TldrManager(PackageManager):
    """Manager for the tldr pages cache."""

    name = "tldr"
    binary = "tldr"
    upgrade_commands = [["tldr", "--update"]]
