"""pip package manager implementation."""

import json
from typing import Optional

from .base import PackageManager


class PipManager(PackageManager):
    """Manager for the pip on PATH."""

    name = "pip"
    binary = "pip"

    def upgrade(self) -> bool:
        """Upgrade every outdated package."""
        ok, stdout, _ = self.run_command_with_output(
            ["pip", "list", "--outdated", "--format=json"]
        )
        if not ok:
            self.output.append("pip list --outdated failed")
            return False
        try:
            outdated = json.loads(stdout or "[]")
        except json.JSONDecodeError as exc:
            self.output.append(f"could not parse pip output: {exc}")
            return False
        results = [
            self.run_command(["pip", "install", "--upgrade", package["name"]])
            for package in outdated
        ]
        return all(results)

    def list_packages(self) -> Optional[list[str]]:
        """Return all pip-installed packages using the system pip."""
        ok, stdout, _ = self.run_command_with_output(["pip", "list", "--format=json"])
        if not ok or not stdout:
            return []
        try:
            packages = json.loads(stdout)
            return [pkg["name"] for pkg in packages]
        except (json.JSONDecodeError, KeyError):
            return []

    def install_package(self, name: str) -> bool:
        """Install a pip package by name."""
        return self.run_command(["pip", "install", name])

    def is_package_installed(self, name: str) -> bool:
        """Check whether a pip package is installed."""
        ok, _, _ = self.run_command_with_output(["pip", "show", name])
        return ok
