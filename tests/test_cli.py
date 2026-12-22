"""Tests for the one-updater command line interface."""

from unittest.mock import patch

import pytest

from one_updater import cli
from one_updater.runner import Result


def _which_only(*binaries: str):
    """Return a shutil.which stand-in that finds only the given binaries."""
    return lambda binary: f"/bin/{binary}" if binary in binaries else None


class TestDefaultCommand:
    """A bare invocation means 'upgrade'."""

    @pytest.mark.parametrize(
        "argv, expected",
        [
            ([], ["upgrade"]),
            (["-v"], ["upgrade", "-v"]),
            (["-o", "brew"], ["upgrade", "-o", "brew"]),
            (["list"], ["list"]),
            (["export", "-m", "go"], ["export", "-m", "go"]),
            (["-h"], ["-h"]),
            (["--help"], ["--help"]),
        ],
    )
    def test_with_default_command(self, argv, expected) -> None:
        assert cli.with_default_command(argv) == expected


def test_version(capsys) -> None:
    assert cli.main(["version"]) == 0
    out = capsys.readouterr().out.lower()
    assert "one-updater" in out and "version" in out


def test_list_shows_detected_managers(capsys) -> None:
    with patch("shutil.which", side_effect=_which_only("brew")):
        assert cli.main(["list"]) == 0
    out = capsys.readouterr().out
    assert "brew" in out and "npm" in out


class TestUpgrade:
    """The upgrade command wires selection, running, logging and the summary."""

    def _run(self, argv, results, which=("npm",)):
        with (
            patch("shutil.which", side_effect=_which_only(*which)),
            patch.object(cli, "run_upgrades", return_value=results) as run,
            patch.object(cli, "write_log") as log,
        ):
            code = cli.main(argv)
        return code, run, log

    def test_success_exits_zero_and_logs(self, capsys) -> None:
        code, run, log = self._run([], [Result("npm", True, 1.0, "")])
        assert code == 0
        assert [m.name for m in run.call_args.args[0]] == ["npm"]
        log.assert_called_once()
        assert "npm" in capsys.readouterr().out

    def test_failure_exits_nonzero(self) -> None:
        code, _, _ = self._run([], [Result("npm", False, 1.0, "bad")])
        assert code == 1

    def test_only_flag(self) -> None:
        _, run, _ = self._run(
            ["-o", "npm"], [Result("npm", True, 1.0, "")], which=("npm", "brew")
        )
        assert [m.name for m in run.call_args.args[0]] == ["npm"]

    def test_skip_flag(self) -> None:
        _, run, _ = self._run(
            ["-x", "npm"], [Result("brew", True, 1.0, "")], which=("npm", "brew")
        )
        assert [m.name for m in run.call_args.args[0]] == ["brew"]

    def test_verbose_streams_output(self) -> None:
        _, run, _ = self._run(["-v"], [Result("npm", True, 1.0, "")])
        assert run.call_args.kwargs["stream_output"] is True

    def test_nothing_installed_is_not_an_error(self, capsys) -> None:
        with patch("shutil.which", return_value=None):
            assert cli.main([]) == 0
        assert "No supported package managers" in capsys.readouterr().out

    def test_unknown_manager_exits_one_with_message(self, capsys) -> None:
        assert cli.main(["-o", "nope"]) == 1
        assert "Unknown package manager: nope" in capsys.readouterr().err

    def test_named_manager_not_installed_exits_one(self, capsys) -> None:
        with patch("shutil.which", return_value=None):
            assert cli.main(["-o", "npm"]) == 1
        assert "npm is not installed" in capsys.readouterr().err

    def test_only_and_skip_are_mutually_exclusive(self) -> None:
        with pytest.raises(SystemExit) as exc:
            cli.main(["-o", "npm", "-x", "brew"])
        assert exc.value.code == 2


class TestTransferCommands:
    """export/import pass flags through to the transfer module."""

    def test_export_passes_options(self) -> None:
        with patch.object(cli, "export_packages") as export:
            assert (
                cli.main(
                    [
                        "export",
                        "-m",
                        "go",
                        "-m",
                        "brew",
                        "-o",
                        "x.json",
                        "-f",
                        "json",
                        "--include-unmanaged",
                    ]
                )
                == 0
            )
        export.assert_called_once_with(["go", "brew"], "x.json", "json", True)

    def test_export_defaults(self) -> None:
        with patch.object(cli, "export_packages") as export:
            cli.main(["export"])
        export.assert_called_once_with(None, None, "yaml", False)

    def test_import_passes_options(self) -> None:
        with patch.object(cli, "import_packages") as imp:
            assert cli.main(["import", "f.yaml", "-m", "brew", "--dry-run", "-v"]) == 0
        imp.assert_called_once_with("f.yaml", ["brew"], True, True)

    def test_import_error_exits_one(self, capsys, tmp_path) -> None:
        assert cli.main(["import", str(tmp_path / "missing.yaml")]) == 1
        assert "File not found" in capsys.readouterr().err

    def test_export_error_exits_one(self, capsys) -> None:
        assert cli.main(["export", "-m", "nope"]) == 1
        assert "Unknown package manager: nope" in capsys.readouterr().err
