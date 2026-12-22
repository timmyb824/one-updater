"""cargo package manager implementation."""

from typing import Optional

from .base import PackageManager


class CargoManager(PackageManager):
    """Manager for cargo-installed packages (``cargo install``)."""

    name = "cargo"
    binary = "cargo"

    def _installed_crates(self) -> Optional[dict[str, bool]]:
        """Return ``{crate: is_from_crates_io}``, or None if listing fails."""
        ok, stdout, _ = self.run_command_with_output(["cargo", "install", "--list"])
        if not ok:
            return None
        # Headers look like "name v1.0:" and, for git, path or other registry
        # sources, "name v1.0 (source):".
        return {
            line.split()[0]: " (" not in line
            for line in (stdout or "").splitlines()
            if line.endswith(":")
        }

    def upgrade(self) -> bool:
        """Reinstall every crates.io package to pick up new versions."""
        crates = self._installed_crates()
        if crates is None:
            self.output.append("cargo install --list failed")
            return False
        results = []
        for crate, from_crates_io in crates.items():
            if from_crates_io:
                results.append(self.run_command(["cargo", "install", crate]))
            else:
                self.output.append(f"skipping {crate}: not installed from crates.io")
        return all(results)

    def list_packages(self) -> Optional[list[str]]:
        """Return crates.io packages; other sources cannot be reinstalled by name."""
        if not self.is_available():
            return None
        crates = self._installed_crates() or {}
        return [crate for crate, from_crates_io in crates.items() if from_crates_io]

    def install_package(self, name: str) -> bool:
        """Install a cargo package by name."""
        if not self.is_available():
            return False
        return self.run_command(["cargo", "install", name])

    def is_package_installed(self, name: str) -> bool:
        """Check whether a crate is installed from any source."""
        return self.is_available() and name in (self._installed_crates() or {})
