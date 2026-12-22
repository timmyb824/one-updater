"""Go package manager implementation."""

import os
from typing import Optional

from .base import PackageManager


class GoManager(PackageManager):
    """Manager for Go binaries installed with ``go install``."""

    name = "go"
    binary = "go"

    # Known special cases where the install path differs from the module path
    SPECIAL_CASES = {
        "staticcheck": "honnef.co/go/tools/cmd/staticcheck",
        "kube-linter": "golang.stackrox.io/kube-linter/cmd/kube-linter",
        "yamlfmt": "github.com/google/yamlfmt/cmd/yamlfmt",
        "bunster": "github.com/yassinebenaid/bunster/cmd/bunster",
    }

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

    def _module_path(self, binary_path: str) -> Optional[str]:
        """Return the module path recorded in a Go binary, if any."""
        ok, stdout, _ = self.run_command_with_output(
            ["go", "version", "-m", binary_path]
        )
        if not ok or not stdout:
            return None
        return next(
            (
                line.strip().split("\t")[1]
                for line in stdout.split("\n")
                if line.strip().startswith("mod\t")
            ),
            None,
        )

    def _try_install_package(
        self, binary: str, package_path: str, is_retry: bool = False
    ) -> bool:
        """Install ``package_path@latest``, retrying with common path variants."""
        if binary in self.SPECIAL_CASES:
            package_path = self.SPECIAL_CASES[binary]

        command = ["go", "install", f"{package_path}@latest"]
        ok, stdout, stderr = self.run_command_with_output(command)
        self.output.append(f"$ {' '.join(command)}")
        self.output.extend(filter(None, [stdout, stderr]))
        if ok:
            return True

        stderr = (stderr or "").replace("\n", " ")
        if not is_retry:
            if "does not contain package" in stderr:
                if "/cmd/" not in package_path:
                    return self._try_install_package(
                        binary, f"{package_path}/cmd/{binary}", True
                    )
                if package_path.endswith(f"/cmd/{binary}"):
                    return self._try_install_package(
                        binary, package_path.replace(f"/cmd/{binary}", ""), True
                    )
            elif (
                "build constraints exclude all Go files" in stderr
                and "tools" in package_path
            ):
                return self._try_install_package(
                    binary, f"{package_path}/cmd/{binary}", True
                )

        self.output.append(f"Failed to install {package_path}: {stderr}")
        return False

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
            if binary in self.SPECIAL_CASES:
                module = binary
            else:
                module = self._module_path(os.path.join(bin_dir, binary)) or binary
            results.append(self._try_install_package(binary, module))
        return all(results)

    def list_packages(self) -> Optional[list[str]]:
        """Return Go module paths for all binaries installed in GOPATH/bin."""
        if not self.is_available():
            return None
        bin_dir = self._bin_dir()
        if bin_dir is None:
            return None
        if not os.path.isdir(bin_dir):
            return []

        packages = []
        for binary in self._installed_binaries(bin_dir):
            if binary in self.SPECIAL_CASES:
                packages.append(self.SPECIAL_CASES[binary])
            else:
                packages.append(
                    self._module_path(os.path.join(bin_dir, binary)) or binary
                )
        return packages

    def install_package(self, name: str) -> bool:
        """Install a Go package by module path using go install."""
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
