"""mise package manager implementation."""

from .base import PackageManager


class MiseManager(PackageManager):
    """Manager for tools installed with mise."""

    name = "mise"
    binary = "mise"
    upgrade_commands = [["mise", "upgrade"]]
