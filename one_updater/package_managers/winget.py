"""winget package manager implementation."""

from .base import PackageManager


class WingetManager(PackageManager):
    """Manager for Windows Package Manager (winget) applications."""

    name = "winget"
    binary = "winget"
    upgrade_commands = [
        [
            "winget",
            "upgrade",
            "--all",
            "--silent",
            "--accept-source-agreements",
            "--accept-package-agreements",
        ]
    ]
