"""DNF package manager implementation."""

from typing import Optional

from .base import PackageManager


class DnfManager(PackageManager):
    """Package manager for RHEL/Fedora systems using DNF."""

    name = "dnf"
    binary = "dnf"
    interactive = True
    upgrade_commands = [["sudo", "dnf", "upgrade", "-y"]]

    def list_packages(self) -> Optional[list[str]]:
        """Return all explicitly installed DNF package names."""
        if not self.is_available():
            return None
        ok, stdout, _ = self.run_command_with_output(
            ["dnf", "repoquery", "--installed", "--qf", "%{name}"]
        )
        if not ok or not stdout:
            return []
        return [line.strip() for line in stdout.splitlines() if line.strip()]

    def install_package(self, name: str) -> bool:
        """Install a DNF package by name."""
        if not self.is_available():
            return False
        return self.run_command(["sudo", "dnf", "install", "-y", name])

    def is_package_installed(self, name: str) -> bool:
        """Check whether a DNF package is installed."""
        ok, _, _ = self.run_command_with_output(["dnf", "list", "installed", name])
        return ok
