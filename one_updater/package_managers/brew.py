"""Homebrew package manager implementation."""

from typing import Optional

from .base import PackageManager


class HomebrewManager(PackageManager):
    """Manager for Homebrew packages."""

    name = "brew"
    binary = "brew"
    interactive = True
    upgrade_commands = [["brew", "update"], ["brew", "upgrade"]]

    def list_packages(self) -> list[str] | None:
        """Return all installed Homebrew formulae and casks."""
        if not self.is_available():
            return None
        ok, stdout, _ = self.run_command_with_output(["brew", "list", "--formula"])
        formulae = stdout.splitlines() if ok and stdout else []
        ok, stdout, _ = self.run_command_with_output(["brew", "list", "--cask"])
        casks = stdout.splitlines() if ok and stdout else []
        return formulae + casks

    def install_package(self, name: str) -> bool:
        """Install a Homebrew formula or cask by name."""
        if not self.is_available():
            return False
        return self.run_command(["brew", "install", name])

    def is_package_installed(self, name: str) -> bool:
        """Check whether a Homebrew package is installed."""
        ok, _, _ = self.run_command_with_output(["brew", "list", name])
        return ok
