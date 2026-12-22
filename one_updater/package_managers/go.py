"""Go package manager implementation."""

import os
from typing import Optional

from .base import PackageManager


class GoManager(PackageManager):
    """Manager for Go binaries installed with ``go install``."""

    name = "go"
    binary = "go"

    def _bin_dir(self) -> Optional[str]:
        """Return GOPATH/bin, or None if ``go env GOPATH`` fails."""
        ok, stdout, _ = self.run_command_with_output(["go", "env", "GOPATH"])
        if not ok:
            return None
        return os.path.join((stdout or "").strip() or os.path.expanduser("~/go"), "bin")

    @staticmethod
    def _installed_binaries(bin_dir: str) -> list[str]:
        """Return the sorted regular files in a bin directory (no dotfiles)."""
        return sorted(
            name
            for name in os.listdir(bin_dir)
            if not name.startswith(".") and os.path.isfile(os.path.join(bin_dir, name))
        )

    def _package_path(self, binary_path: str) -> Optional[str]:
        """Return the main package path recorded in a Go binary, if any.

        This is the ``path`` line, not ``mod``: a module root such as
        golang.org/x/tools is often not installable itself.
        """
        ok, stdout, _ = self.run_command_with_output(
            ["go", "version", "-m", binary_path]
        )
        if not ok or not stdout:
            return None
        return next(
            (
                line.strip().split("\t")[1]
                for line in stdout.split("\n")
                if line.strip().startswith("path\t")
            ),
            None,
        )

    def _try_install_package(self, package_path: str) -> bool:
        """Install ``package_path@latest`` and record its output."""
        command = ["go", "install", f"{package_path}@latest"]
        ok, stdout, stderr = self.run_command_with_output(command)
        self.output.append(f"$ {' '.join(command)}")
        self.output.extend(filter(None, [stdout, stderr]))
        if not ok:
            self.output.append(f"Failed to install {package_path}")
        return ok

    def upgrade(self) -> bool:
        """Reinstall every binary in GOPATH/bin at its latest version."""
        bin_dir = self._bin_dir()
        if bin_dir is None:
            self.output.append("go env GOPATH failed")
            return False
        if not os.path.isdir(bin_dir):
            return True

        results = []
        for binary in self._installed_binaries(bin_dir):
            package = self._package_path(os.path.join(bin_dir, binary)) or binary
            results.append(self._try_install_package(package))
        return all(results)

    def list_packages(self) -> Optional[list[str]]:
        """Return Go package paths for all binaries installed in GOPATH/bin."""
        if not self.is_available():
            return None
        bin_dir = self._bin_dir()
        if bin_dir is None:
            return None
        if not os.path.isdir(bin_dir):
            return []

        return [
            self._package_path(os.path.join(bin_dir, binary)) or binary
            for binary in self._installed_binaries(bin_dir)
        ]

    def install_package(self, name: str) -> bool:
        """Install a Go package by package path using go install."""
        if not self.is_available():
            return False
        return self.run_command(["go", "install", f"{name}@latest"])

    def is_package_installed(self, name: str) -> bool:
        """Check whether a Go package is installed (binary present in GOPATH/bin)."""
        if not self.is_available():
            return False
        bin_dir = self._bin_dir()
        if bin_dir is None:
            return False
        stripped = name.rstrip("/")
        # Handle paths like example.com/repo/cmd/tool: strip the /cmd/<bin> pattern
        if "/cmd/" in stripped:
            stripped = stripped.split("/cmd/")[-1]
        return os.path.isfile(os.path.join(bin_dir, os.path.basename(stripped)))
