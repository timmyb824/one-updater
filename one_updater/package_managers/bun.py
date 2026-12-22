"""bun package manager implementation."""

from .base import PackageManager


class BunManager(PackageManager):
    """Manager for bun itself and its global packages."""

    name = "bun"
    binary = "bun"
    upgrade_commands = [["bun", "upgrade"], ["bun", "update", "-g"]]
