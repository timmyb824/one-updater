"""basher package manager implementation."""

import os

from .base import PackageManager


class BasherManager(PackageManager):
    """Manager for basher packages."""

    name = "basher"
    binary = "basher"

    def upgrade(self) -> bool:
        """Pull basher itself, then upgrade each outdated package."""
        if not self.run_command(["bash", "-c", "cd ~/.basher && git pull"]):
            return False
        ok, stdout, _ = self.run_command_with_output(["basher", "outdated"])
        if not ok:
            self.output.append("basher outdated failed")
            return False
        outdated = [
            line.strip() for line in (stdout or "").splitlines() if line.strip()
        ]
        results = [
            self.run_command(["basher", "upgrade", package]) for package in outdated
        ]
        return all(results)

    def list_packages(self) -> list[str] | None:
        """Return all basher-installed packages as user/package strings."""
        if not self.is_available():
            return None
        cellar = os.path.expanduser("~/.basher/cellar/packages")
        if not os.path.isdir(cellar):
            return []
        return [
            f"{user}/{pkg}"
            for user in os.listdir(cellar)
            if os.path.isdir(user_dir := os.path.join(cellar, user))
            for pkg in os.listdir(user_dir)
            if os.path.isdir(os.path.join(user_dir, pkg))
        ]

    def install_package(self, name: str) -> bool:
        """Install a basher package by user/package identifier."""
        if not self.is_available():
            return False
        return self.run_command(["basher", "install", name])

    def is_package_installed(self, name: str) -> bool:
        """Check whether a basher package is installed."""
        if "/" not in name:
            return False
        user, pkg = name.split("/", 1)
        path = os.path.expanduser(f"~/.basher/cellar/packages/{user}/{pkg}")
        return os.path.isdir(path)
