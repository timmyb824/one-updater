"""Base class for all package managers."""

import shutil
import subprocess
from typing import ClassVar, Optional


class PackageManager:
    """A package manager that can be detected, upgraded, and optionally exported.

    Subclasses set ``name``, ``binary`` and ``upgrade_commands``. Override
    ``upgrade`` only when upgrading needs real logic. Override
    ``list_packages``/``install_package``/``is_package_installed`` to support
    export/import.
    """

    name: ClassVar[str]
    binary: ClassVar[str]
    upgrade_commands: ClassVar[list[list[str]]] = []
    # True for managers that may prompt for a password (sudo, brew casks).
    interactive: ClassVar[bool] = False

    def __init__(self) -> None:
        """Create a manager with an empty output log."""
        self.output: list[str] = []
        self.stream_output = False

    def is_available(self) -> bool:
        """Return True if this manager's binary is on PATH."""
        return shutil.which(self.binary) is not None

    def run_command(self, command: list[str]) -> bool:
        """Run a command, record its output in ``self.output``, return success."""
        if not command:
            return True
        self.output.append(f"$ {' '.join(command)}")
        passthrough = self.interactive or self.stream_output or command[0] == "sudo"
        try:
            if passthrough:
                subprocess.run(command, check=True)
            else:
                result = subprocess.run(
                    command, capture_output=True, text=True, check=True
                )
                self.output.extend(filter(None, [result.stdout, result.stderr]))
            return True
        except subprocess.CalledProcessError as exc:
            if not passthrough:
                self.output.extend(filter(None, [exc.stdout, exc.stderr]))
            self.output.append(f"exit code {exc.returncode}")
            return False
        except FileNotFoundError:
            self.output.append(f"command not found: {command[0]}")
            return False

    def run_command_with_output(
        self, command: list[str]
    ) -> tuple[bool, Optional[str], Optional[str]]:
        """Run a read-only command and return ``(ok, stdout, stderr)``."""
        try:
            result = subprocess.run(command, capture_output=True, text=True, check=True)
            return True, result.stdout, result.stderr
        except subprocess.CalledProcessError as exc:
            return False, exc.stdout, exc.stderr
        except FileNotFoundError:
            return False, "", f"command not found: {command[0]}"

    def upgrade(self) -> bool:
        """Run every upgrade command; True only if all of them succeeded."""
        results = [self.run_command(command) for command in self.upgrade_commands]
        return all(results)

    def list_packages(self) -> Optional[list[str]]:
        """Return installed package names, or None if unsupported."""
        return None

    def install_package(self, _name: str) -> bool:
        """Install a single package by name. Returns False if unsupported."""
        return False

    def is_package_installed(self, _name: str) -> bool:
        """Check whether a package is already installed (False if unsupported)."""
        return False

    def list_managed_binaries(self) -> list[str]:
        """Return executable names this manager places in bin directories.

        Used to filter binaries whose package name differs from the executable
        name (e.g. ``bin`` stores URLs but installs executables).
        """
        return []
