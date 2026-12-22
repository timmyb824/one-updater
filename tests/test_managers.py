"""Tests for export/import methods of individual package managers."""

from unittest.mock import patch

import pytest

from one_updater.package_managers.bin import BinManager
from one_updater.package_managers.brew import HomebrewManager
from one_updater.package_managers.cargo import CargoManager
from one_updater.package_managers.pipx import PipxManager


class TestHomebrewMethods:
    """Unit tests for HomebrewManager export/import methods."""

    def test_list_packages_unavailable(self) -> None:
        """list_packages returns None when brew is not available."""
        mgr = HomebrewManager()
        with patch.object(mgr, "is_available", return_value=False):
            assert mgr.list_packages() is None

    def test_list_packages_combines_formulae_and_casks(self) -> None:
        """list_packages concatenates formulae and cask results."""
        mgr = HomebrewManager()
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(
                mgr,
                "run_command_with_output",
                side_effect=[
                    (True, "git\nvim\n", ""),
                    (True, "iterm2\n", ""),
                ],
            ),
        ):
            result = mgr.list_packages()
        assert result == ["git", "vim", "iterm2"]

    def test_install_package_calls_brew_install(self) -> None:
        """install_package delegates to brew install <name>."""
        mgr = HomebrewManager()
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(mgr, "run_command", return_value=True) as mock_run,
        ):
            assert mgr.install_package("ripgrep") is True
            mock_run.assert_called_once_with(["brew", "install", "ripgrep"])

    def test_is_package_installed_true(self) -> None:
        """is_package_installed returns True when brew list succeeds."""
        mgr = HomebrewManager()
        with patch.object(
            mgr, "run_command_with_output", return_value=(True, "git\n", "")
        ):
            assert mgr.is_package_installed("git") is True

    def test_is_package_installed_false(self) -> None:
        """is_package_installed returns False when brew list fails."""
        mgr = HomebrewManager()
        with patch.object(mgr, "run_command_with_output", return_value=(False, "", "")):
            assert mgr.is_package_installed("no-such-pkg") is False


class TestPipxMethods:
    """Unit tests for PipxManager export/import methods."""

    def test_list_packages_parses_short_output(self) -> None:
        """list_packages extracts the first token from each line."""
        mgr = PipxManager()
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(
                mgr,
                "run_command_with_output",
                return_value=(True, "black 23.3.0\ncowsay 6.0\n", ""),
            ),
        ):
            result = mgr.list_packages()
        assert result == ["black", "cowsay"]

    def test_is_package_installed_delegates_to_list(self) -> None:
        """is_package_installed checks membership in list_packages result."""
        mgr = PipxManager()
        with patch.object(mgr, "list_packages", return_value=["black", "cowsay"]):
            assert mgr.is_package_installed("black") is True
            assert mgr.is_package_installed("ruff") is False

    def test_is_package_installed_none_returns_false(self) -> None:
        """is_package_installed returns False when list_packages is None."""
        mgr = PipxManager()
        with patch.object(mgr, "list_packages", return_value=None):
            assert mgr.is_package_installed("black") is False


class TestHomebrewNegativePaths:
    """Negative-path tests for HomebrewManager."""

    def test_install_package_unavailable_returns_false(self) -> None:
        """install_package returns False and skips run_command when unavailable."""
        mgr = HomebrewManager()
        with (
            patch.object(mgr, "is_available", return_value=False),
            patch.object(mgr, "run_command") as mock_run,
        ):
            result = mgr.install_package("ripgrep")
        assert result is False
        mock_run.assert_not_called()


class TestPipxNegativePaths:
    """Negative-path tests for PipxManager."""

    def test_list_packages_command_failure_returns_empty(self) -> None:
        """list_packages returns [] when run_command_with_output fails."""
        mgr = PipxManager()
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(mgr, "run_command_with_output", return_value=(False, "", "")),
        ):
            assert mgr.list_packages() == []

    def test_list_packages_empty_stdout_returns_empty(self) -> None:
        """list_packages returns [] when stdout is empty."""
        mgr = PipxManager()
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(mgr, "run_command_with_output", return_value=(True, "", "")),
        ):
            assert mgr.list_packages() == []


class TestCargoNegativePaths:
    """Negative-path tests for CargoManager."""

    def test_list_packages_command_failure_returns_empty(self) -> None:
        """list_packages returns [] when run_command_with_output fails."""
        mgr = CargoManager()
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(mgr, "run_command_with_output", return_value=(False, "", "")),
        ):
            assert mgr.list_packages() == []

    def test_list_packages_empty_stdout_returns_empty(self) -> None:
        """list_packages returns [] when stdout is empty."""
        mgr = CargoManager()
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(mgr, "run_command_with_output", return_value=(True, "", "")),
        ):
            assert mgr.list_packages() == []


class TestCargoMethods:
    """Unit tests for CargoManager export/import methods."""

    def test_list_packages_parses_install_list(self) -> None:
        """list_packages extracts crate names from cargo install --list."""
        mgr = CargoManager()
        output = "bat v0.23.0:\n" "    bat\n" "ripgrep v13.0.0:\n" "    rg\n"
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(
                mgr,
                "run_command_with_output",
                return_value=(True, output, ""),
            ),
        ):
            result = mgr.list_packages()
        assert result == ["bat", "ripgrep"]

    def test_install_package_calls_cargo_install(self) -> None:
        """install_package delegates to cargo install <name>."""
        mgr = CargoManager()
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(mgr, "run_command", return_value=True) as mock_run,
        ):
            assert mgr.install_package("bat") is True
            mock_run.assert_called_once_with(["cargo", "install", "bat"])


class TestBinMethods:
    """Unit tests for BinManager export/import methods."""

    # Column widths for simulated bin ls output
    _PATH_W = 45
    _VER_W = 10
    _URL_W = 60

    @classmethod
    def _bin_ls_output(cls, rows: list[tuple[str, str, str]]) -> str:
        """Build properly aligned bin ls table output for tests."""
        header = (
            f"{'Path':<{cls._PATH_W}}{'Version':<{cls._VER_W}}"
            f"{'URL':<{cls._URL_W}}Status\n"
        )
        lines = [header]
        lines.extend(
            f"{path:<{cls._PATH_W}}{version:<{cls._VER_W}}{url:<{cls._URL_W}}OK\n"
            for path, version, url in rows
        )
        return "".join(lines)

    def test_list_packages_unavailable(self) -> None:
        """list_packages returns None when bin is not available."""
        mgr = BinManager()
        with patch.object(mgr, "is_available", return_value=False):
            assert mgr.list_packages() is None

    def test_list_packages_parses_ls_output(self) -> None:
        """list_packages extracts URLs from bin ls table output."""
        mgr = BinManager()
        output = self._bin_ls_output(
            [
                (
                    "/Users/timothybryant/.local/bin/bin",
                    "v0.29.1",
                    "github.com/marcosnils/bin",
                ),
                (
                    "/Users/timothybryant/.local/bin/glab-tui",
                    "v0.9.0",
                    "https://github.com/rcieri/glab-tui",
                ),
                (
                    "/Users/timothybryant/.local/bin/sysinformer",
                    "v1.3.2",
                    "https://github.com/timmyb824/sysinformer/releases/tag/v1.3.2",
                ),
            ]
        )
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(
                mgr,
                "run_command_with_output",
                return_value=(True, output, ""),
            ),
        ):
            result = mgr.list_packages()
        assert result == [
            "github.com/marcosnils/bin",
            "https://github.com/rcieri/glab-tui",
            "https://github.com/timmyb824/sysinformer/releases/tag/v1.3.2",
        ]

    def test_list_packages_command_failure_returns_empty(self) -> None:
        """list_packages returns [] when run_command_with_output fails."""
        mgr = BinManager()
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(mgr, "run_command_with_output", return_value=(False, "", "")),
        ):
            assert mgr.list_packages() == []

    def test_list_packages_empty_stdout_returns_empty(self) -> None:
        """list_packages returns [] when stdout is empty."""
        mgr = BinManager()
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(mgr, "run_command_with_output", return_value=(True, "", "")),
        ):
            assert mgr.list_packages() == []

    def test_install_package_calls_bin_install(self) -> None:
        """install_package delegates to bin install <url>."""
        mgr = BinManager()
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(mgr, "run_command", return_value=True) as mock_run,
        ):
            assert mgr.install_package("github.com/marcosnils/bin") is True
            mock_run.assert_called_once_with(
                ["bin", "install", "github.com/marcosnils/bin"]
            )

    def test_install_package_unavailable_returns_false(self) -> None:
        """install_package returns False when bin is not available."""
        mgr = BinManager()
        with (
            patch.object(mgr, "is_available", return_value=False),
            patch.object(mgr, "run_command") as mock_run,
        ):
            result = mgr.install_package("github.com/marcosnils/bin")
        assert result is False
        mock_run.assert_not_called()

    def test_is_package_installed_true(self) -> None:
        """is_package_installed returns True when URL is in list_packages."""
        mgr = BinManager()
        with patch.object(
            mgr, "list_packages", return_value=["github.com/marcosnils/bin"]
        ):
            assert mgr.is_package_installed("github.com/marcosnils/bin") is True

    def test_is_package_installed_false(self) -> None:
        """is_package_installed returns False when URL is not in list_packages."""
        mgr = BinManager()
        with patch.object(mgr, "list_packages", return_value=[]):
            assert mgr.is_package_installed("github.com/marcosnils/bin") is False

    def test_is_package_installed_none_returns_false(self) -> None:
        """is_package_installed returns False when list_packages is None."""
        mgr = BinManager()
        with patch.object(mgr, "list_packages", return_value=None):
            assert mgr.is_package_installed("github.com/marcosnils/bin") is False

    def test_list_managed_binaries_parses_paths(self) -> None:
        """list_managed_binaries extracts executable names from bin ls paths."""
        mgr = BinManager()
        output = self._bin_ls_output(
            [
                (
                    "/Users/timothybryant/.local/bin/bin",
                    "v0.29.1",
                    "github.com/marcosnils/bin",
                ),
                (
                    "/Users/timothybryant/.local/bin/glab-tui",
                    "v0.9.0",
                    "https://github.com/rcieri/glab-tui",
                ),
                (
                    "/Users/timothybryant/.local/bin/nerdlog",
                    "v1.10.0",
                    "github.com/dimonomid/nerdlog",
                ),
            ]
        )
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(
                mgr,
                "run_command_with_output",
                return_value=(True, output, ""),
            ),
        ):
            result = mgr.list_managed_binaries()
        assert result == ["bin", "glab-tui", "nerdlog"]

    def test_list_managed_binaries_unavailable(self) -> None:
        """list_managed_binaries returns [] when bin is not available."""
        mgr = BinManager()
        with patch.object(mgr, "is_available", return_value=False):
            assert mgr.list_managed_binaries() == []

    def test_list_packages_with_spaces_in_path(self) -> None:
        """list_packages correctly parses URLs when path contains spaces."""
        mgr = BinManager()
        output = self._bin_ls_output(
            [
                (
                    "/Users/timothybryant/.local/bin/my tool",
                    "v1.0.0",
                    "github.com/example/my-tool",
                ),
            ]
        )
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(
                mgr,
                "run_command_with_output",
                return_value=(True, output, ""),
            ),
        ):
            result = mgr.list_packages()
        assert result == ["github.com/example/my-tool"]

    def test_list_managed_binaries_with_spaces_in_path(self) -> None:
        """list_managed_binaries extracts correct name when path has spaces."""
        mgr = BinManager()
        output = self._bin_ls_output(
            [
                (
                    "/Users/timothybryant/.local/bin/my tool",
                    "v1.0.0",
                    "github.com/example/my-tool",
                ),
            ]
        )
        with (
            patch.object(mgr, "is_available", return_value=True),
            patch.object(
                mgr,
                "run_command_with_output",
                return_value=(True, output, ""),
            ),
        ):
            result = mgr.list_managed_binaries()
        assert result == ["my tool"]


@pytest.mark.parametrize(
    "line, expected",
    [
        ("Done updating /usr/local/bin/x to 1.2.0", True),
        ("Error while fetching https://example.com/x: 404", False),
        ("Error while getting latest version of /x: rate limited", False),
        ("release notes: Error while parsing is now fixed", True),
    ],
)
def test_bin_upgrade_fails_when_bin_skips_a_binary(line: str, expected: bool) -> None:
    """bin exits 0 with --continue-on-error, so failures show only in output."""
    manager = BinManager()

    def fake_run_command(command: list[str]) -> bool:
        manager.output.append(line)
        return True

    with patch.object(manager, "run_command", side_effect=fake_run_command):
        assert manager.upgrade() is expected
