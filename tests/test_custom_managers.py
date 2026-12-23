"""Tests for managers that override upgrade() with real logic."""

import json
from unittest.mock import patch

import pytest

from one_updater.package_managers.basher import BasherManager
from one_updater.package_managers.cargo import CargoManager
from one_updater.package_managers.gem import GemManager
from one_updater.package_managers.go import GoManager
from one_updater.package_managers.helm import HelmManager
from one_updater.package_managers.pip import PipManager


def _commands(run) -> list[list[str]]:
    """Return the argv lists a patched run_command was called with."""
    return [call.args[0] for call in run.call_args_list]


class TestBasher:
    """basher pulls itself, then upgrades each outdated package."""

    def test_pulls_then_upgrades_outdated(self) -> None:
        manager = BasherManager()
        with (
            patch.object(manager, "run_command", return_value=True) as run,
            patch.object(
                manager,
                "run_command_with_output",
                return_value=(True, "a/b\nc/d\n", ""),
            ),
        ):
            assert manager.upgrade() is True
        assert _commands(run) == [
            ["bash", "-c", "cd ~/.basher && git pull"],
            ["basher", "upgrade", "a/b"],
            ["basher", "upgrade", "c/d"],
        ]

    def test_pull_failure_stops_early(self) -> None:
        manager = BasherManager()
        with patch.object(manager, "run_command", return_value=False) as run:
            assert manager.upgrade() is False
        assert len(run.call_args_list) == 1

    def test_outdated_failure_is_reported(self) -> None:
        manager = BasherManager()
        with (
            patch.object(manager, "run_command", return_value=True),
            patch.object(
                manager, "run_command_with_output", return_value=(False, "", "")
            ),
        ):
            assert manager.upgrade() is False

    def test_no_outdated_packages_is_success(self) -> None:
        manager = BasherManager()
        with (
            patch.object(manager, "run_command", return_value=True) as run,
            patch.object(
                manager, "run_command_with_output", return_value=(True, "", "")
            ),
        ):
            assert manager.upgrade() is True
        assert len(run.call_args_list) == 1


class TestCargo:
    """cargo reinstalls every installed package."""

    def test_reinstalls_each_package(self) -> None:
        manager = CargoManager()
        listing = "ripgrep v1.0.0:\n    rg\nbat v2.0.0:\n    bat\n"
        with (
            patch.object(
                manager, "run_command_with_output", return_value=(True, listing, "")
            ),
            patch.object(manager, "run_command", return_value=True) as run,
        ):
            assert manager.upgrade() is True
        assert _commands(run) == [
            ["cargo", "install", "ripgrep"],
            ["cargo", "install", "bat"],
        ]

    def test_one_failure_still_attempts_the_rest(self) -> None:
        manager = CargoManager()
        listing = "a v1:\n    a\nb v1:\n    b\n"
        with (
            patch.object(
                manager, "run_command_with_output", return_value=(True, listing, "")
            ),
            patch.object(manager, "run_command", side_effect=[False, True]) as run,
        ):
            assert manager.upgrade() is False
        assert len(run.call_args_list) == 2

    def test_listing_failure_is_a_failed_upgrade(self) -> None:
        """Regression: an unreadable crate list used to count as success."""
        manager = CargoManager()
        with patch.object(
            manager, "run_command_with_output", return_value=(False, "", "boom")
        ):
            assert manager.upgrade() is False
        assert "cargo install --list failed" in "\n".join(manager.output)

    def test_no_crates_is_success(self) -> None:
        manager = CargoManager()
        with patch.object(
            manager, "run_command_with_output", return_value=(True, "", "")
        ):
            assert manager.upgrade() is True


class TestCargoNonRegistryCrates:
    """Crates installed from git or a path must not be swapped for crates.io ones."""

    LISTING = (
        "bat v2.0.0:\n    bat\n"
        "a0token v0.1.0 (https://example.com/a0token#abc123):\n    a0token\n"
        "mine v0.1.0 (/src/mine):\n    mine\n"
    )

    def _manager(self):
        manager = CargoManager()
        patch.object(manager, "is_available", return_value=True).start()
        patch.object(
            manager, "run_command_with_output", return_value=(True, self.LISTING, "")
        ).start()
        return manager

    def teardown_method(self) -> None:
        patch.stopall()

    def test_upgrade_skips_them_and_says_so(self) -> None:
        manager = self._manager()
        with patch.object(manager, "run_command", return_value=True) as run:
            assert manager.upgrade() is True
        assert _commands(run) == [["cargo", "install", "bat"]]
        joined = "\n".join(manager.output)
        assert "skipping a0token" in joined
        assert "skipping mine" in joined

    def test_export_omits_them(self) -> None:
        assert self._manager().list_packages() == ["bat"]

    def test_import_still_sees_them_as_installed(self) -> None:
        assert self._manager().is_package_installed("a0token") is True

    def test_name_with_any_non_registry_source_is_skipped(self) -> None:
        """One name from two sources must not be reinstalled from crates.io."""
        manager = CargoManager()
        listing = "x v1.0.0 (/src/x):\n    x-dev\nx v2.0.0:\n    x\n"
        with (
            patch.object(
                manager, "run_command_with_output", return_value=(True, listing, "")
            ),
            patch.object(manager, "run_command") as run,
        ):
            assert manager.upgrade() is True
        run.assert_not_called()

    def test_binaries_of_every_source_are_managed(self) -> None:
        """Skipped crates must not show up as unmanaged binaries in export."""
        assert self._manager().list_managed_binaries() == ["bat", "a0token", "mine"]


class TestGem:
    """gem exits 0 even when some gems fail to install."""

    @pytest.mark.parametrize(
        "line, expected",
        [
            ("Gems updated: rake", True),
            ("ERROR:  Error installing bigdecimal:", False),
        ],
    )
    def test_upgrade_fails_when_a_gem_fails(self, line: str, expected: bool) -> None:
        manager = GemManager()

        def fake_run_command(command: list[str]) -> bool:
            manager.output.append(line)
            return True

        with patch.object(manager, "run_command", side_effect=fake_run_command):
            assert manager.upgrade() is expected


class TestPip:
    """pip upgrades every outdated package of the pip on PATH."""

    def test_upgrades_outdated_packages(self) -> None:
        manager = PipManager()
        outdated = json.dumps([{"name": "requests"}, {"name": "rich"}])
        with (
            patch.object(
                manager, "run_command_with_output", return_value=(True, outdated, "")
            ),
            patch.object(manager, "run_command", return_value=True) as run,
        ):
            assert manager.upgrade() is True
        assert _commands(run) == [
            ["pip", "install", "--upgrade", "requests"],
            ["pip", "install", "--upgrade", "rich"],
        ]

    def test_nothing_outdated_is_success(self) -> None:
        manager = PipManager()
        with (
            patch.object(
                manager, "run_command_with_output", return_value=(True, "[]", "")
            ),
            patch.object(manager, "run_command") as run,
        ):
            assert manager.upgrade() is True
        run.assert_not_called()

    def test_list_failure_is_reported(self) -> None:
        manager = PipManager()
        with patch.object(
            manager, "run_command_with_output", return_value=(False, "", "")
        ):
            assert manager.upgrade() is False

    def test_unparseable_output_is_reported(self) -> None:
        manager = PipManager()
        with patch.object(
            manager, "run_command_with_output", return_value=(True, "not json", "")
        ):
            assert manager.upgrade() is False
        assert "could not parse" in "\n".join(manager.output)


class TestGo:
    """go reinstalls every binary in GOPATH/bin at @latest."""

    def _manager_with_bin_dir(self, tmp_path, binaries: list[str]) -> GoManager:
        """Return a GoManager whose GOPATH/bin holds the given files."""
        for binary in binaries:
            (tmp_path / binary).write_text("")
        manager = GoManager()
        manager._bin_dir = lambda: str(tmp_path)  # type: ignore[method-assign]
        return manager

    def test_one_failure_is_not_masked_by_a_later_success(self, tmp_path) -> None:
        manager = self._manager_with_bin_dir(tmp_path, ["aaa", "zzz"])
        with (
            patch.object(manager, "_package_path", return_value="example.com/x"),
            patch.object(
                manager,
                "run_command_with_output",
                side_effect=[(False, "", "boom"), (True, "", "")],
            ) as run,
        ):
            assert manager.upgrade() is False
        assert run.call_count == 2

    def test_installs_the_recorded_package_path(self, tmp_path) -> None:
        """Regression: the module path (golang.org/x/tools) is not installable."""
        manager = self._manager_with_bin_dir(tmp_path, ["goimports"])
        version_output = (
            "/go/bin/goimports: go1.25\n"
            "\tpath\tgolang.org/x/tools/cmd/goimports\n"
            "\tmod\tgolang.org/x/tools\tv0.1.0\th1:x=\n"
        )
        with patch.object(
            manager,
            "run_command_with_output",
            side_effect=[(True, version_output, ""), (True, "", "")],
        ) as run:
            assert manager.upgrade() is True
        assert run.call_args.args[0] == [
            "go",
            "install",
            "golang.org/x/tools/cmd/goimports@latest",
        ]

    def test_install_output_is_logged(self, tmp_path) -> None:
        """Regression: go install output used to be dropped from the run log."""
        manager = self._manager_with_bin_dir(tmp_path, ["tool"])
        with (
            patch.object(manager, "_package_path", return_value="example.com/tool"),
            patch.object(
                manager, "run_command_with_output", return_value=(False, "", "kaboom")
            ),
        ):
            manager.upgrade()
        joined = "\n".join(manager.output)
        assert "$ go install example.com/tool@latest" in joined
        assert "kaboom" in joined

    def test_missing_bin_dir_is_success(self, tmp_path) -> None:
        manager = GoManager()
        manager._bin_dir = lambda: str(tmp_path / "nope")  # type: ignore[method-assign]
        assert manager.upgrade() is True

    def test_gopath_lookup_failure_is_reported(self) -> None:
        manager = GoManager()
        manager._bin_dir = lambda: None  # type: ignore[method-assign]
        assert manager.upgrade() is False

    def test_list_packages_uses_package_paths(self, tmp_path) -> None:
        manager = self._manager_with_bin_dir(tmp_path, ["tool", "odd"])
        paths = {"tool": "example.com/repo/cmd/tool", "odd": None}
        with (
            patch.object(manager, "is_available", return_value=True),
            patch.object(
                manager,
                "_package_path",
                side_effect=lambda path: paths[path.rsplit("/", 1)[-1]],
            ),
        ):
            result = manager.list_packages()
        assert result == ["odd", "example.com/repo/cmd/tool"]

    def test_is_package_installed_strips_cmd_suffix(self, tmp_path) -> None:
        manager = self._manager_with_bin_dir(tmp_path, ["tool"])
        with patch.object(manager, "is_available", return_value=True):
            assert manager.is_package_installed("example.com/repo/cmd/tool") is True
            assert manager.is_package_installed("example.com/repo/other") is False


class TestHelm:
    """helm upgrades all installed plugins in one command."""

    def test_updates_every_listed_plugin(self) -> None:
        manager = HelmManager()
        listing = (
            "NAME\tVERSION\tDESCRIPTION\ndiff\t3.9\tdiff plugin\nsecrets\t4.5\ts\n"
        )
        with (
            patch.object(
                manager, "run_command_with_output", return_value=(True, listing, "")
            ),
            patch.object(manager, "run_command", return_value=True) as run,
        ):
            assert manager.upgrade() is True
        run.assert_called_once_with(["helm", "plugin", "update", "diff", "secrets"])

    def test_no_plugins_is_success(self) -> None:
        manager = HelmManager()
        with (
            patch.object(
                manager,
                "run_command_with_output",
                return_value=(True, "NAME\tVERSION\tDESCRIPTION\n", ""),
            ),
            patch.object(manager, "run_command") as run,
        ):
            assert manager.upgrade() is True
        run.assert_not_called()

    def test_list_failure_is_reported(self) -> None:
        manager = HelmManager()
        with patch.object(
            manager, "run_command_with_output", return_value=(False, "", "")
        ):
            assert manager.upgrade() is False
