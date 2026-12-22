"""uv package manager implementation."""

from typing import Optional

from .base import PackageManager


class UvManager(PackageManager):
    """Manager for uv tools (``uv tool``)."""

    name = "uv"
    binary = "uv"
    upgrade_commands = [["uv", "tool", "upgrade", "--all"]]

    def list_packages(self) -> Optional[list[str]]:
        """Return all uv tool package names."""
        if not self.is_available():
            return None
        ok, stdout, _ = self.run_command_with_output(["uv", "tool", "list"])
        if not ok or not stdout:
            return []
        return [
            line.split()[0]
            for line in stdout.splitlines()
            if line and not line.startswith(" ") and not line.startswith("-")
        ]

    def install_package(self, name: str) -> bool:
        """Install a uv tool package by name."""
        if not self.is_available():
            return False
        return self.run_command(["uv", "tool", "install", name])

    def is_package_installed(self, name: str) -> bool:
        """Check whether a uv tool package is installed."""
        packages = self.list_packages()
        return packages is not None and name in packages
