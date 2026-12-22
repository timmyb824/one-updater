"""gem package manager implementation."""

from typing import Optional

from .base import PackageManager


class GemManager(PackageManager):
    """Manager for gem packages."""

    name = "gem"
    binary = "gem"
    upgrade_commands = [["gem", "update", "--system"], ["gem", "update"]]

    def list_packages(self) -> Optional[list[str]]:
        """Return all locally installed gem names."""
        if not self.is_available():
            return None
        ok, stdout, _ = self.run_command_with_output(
            ["gem", "list", "--local", "--no-versions"]
        )
        if not ok or not stdout:
            return []
        return [line.strip() for line in stdout.splitlines() if line.strip()]

    def install_package(self, name: str) -> bool:
        """Install a gem by name."""
        if not self.is_available():
            return False
        return self.run_command(["gem", "install", name])

    def is_package_installed(self, name: str) -> bool:
        """Check whether a gem is installed."""
        packages = self.list_packages()
        return packages is not None and name in packages
