"""cargo package manager implementation."""

from typing import Optional

from .base import PackageManager


class CargoManager(PackageManager):
    """Manager for cargo-installed packages (``cargo install``)."""

    name = "cargo"
    binary = "cargo"

    def _installed_crates(self) -> Optional[list[str]]:
        """Return installed crate names, or None if ``cargo install --list`` fails."""
        ok, stdout, _ = self.run_command_with_output(["cargo", "install", "--list"])
        if not ok:
            return None
        return [line.split()[0] for line in (stdout or "").splitlines() if ":" in line]

    def upgrade(self) -> bool:
        """Reinstall every cargo-installed package to pick up new versions."""
        packages = self._installed_crates()
        if packages is None:
            self.output.append("cargo install --list failed")
            return False
        results = [self.run_command(["cargo", "install", pkg]) for pkg in packages]
        return all(results)

    def list_packages(self) -> Optional[list[str]]:
        """Return all cargo-installed package names."""
        if not self.is_available():
            return None
        return self._installed_crates() or []

    def install_package(self, name: str) -> bool:
        """Install a cargo package by name."""
        if not self.is_available():
            return False
        return self.run_command(["cargo", "install", name])

    def is_package_installed(self, name: str) -> bool:
        """Check whether a cargo package is installed."""
        packages = self.list_packages()
        return packages is not None and name in packages
