"""Tests for the PackageManager base class."""

import sys
from unittest.mock import patch

from one_updater.package_managers.base import PackageManager


class Dummy(PackageManager):
    """Minimal manager used to exercise base behavior."""

    name = "dummy"
    binary = "dummy-bin"
    upgrade_commands = [["one"], ["two"], ["three"]]


class InteractiveDummy(Dummy):
    """Manager that needs the real terminal."""

    interactive = True


def test_is_available_uses_which_on_binary() -> None:
    """is_available looks the binary up with shutil.which."""
    with patch("shutil.which", return_value="/usr/bin/dummy-bin") as which:
        assert Dummy().is_available() is True
    which.assert_called_once_with("dummy-bin")


def test_is_available_false_when_binary_missing() -> None:
    """is_available is False when the binary is not on PATH."""
    with patch("shutil.which", return_value=None):
        assert Dummy().is_available() is False


def test_upgrade_runs_every_command_and_reports_failure() -> None:
    """A failing step does not stop later steps, but the result is False."""
    manager = Dummy()
    with patch.object(manager, "run_command", side_effect=[True, False, True]) as run:
        assert manager.upgrade() is False
    assert [call.args[0] for call in run.call_args_list] == [
        ["one"],
        ["two"],
        ["three"],
    ]


def test_upgrade_true_when_every_command_succeeds() -> None:
    """upgrade is True only when all steps succeed."""
    manager = Dummy()
    with patch.object(manager, "run_command", return_value=True):
        assert manager.upgrade() is True


def test_run_command_captures_output() -> None:
    """Captured stdout lands in manager.output."""
    manager = Dummy()
    assert manager.run_command([sys.executable, "-c", "print('hello')"]) is True
    assert "hello" in "\n".join(manager.output)


def test_run_command_failure_records_exit_code_and_stderr() -> None:
    """A failing command returns False and records why."""
    manager = Dummy()
    code = "import sys; sys.stderr.write('boom'); sys.exit(3)"
    assert manager.run_command([sys.executable, "-c", code]) is False
    joined = "\n".join(manager.output)
    assert "boom" in joined
    assert "exit code 3" in joined


def test_run_command_missing_binary() -> None:
    """A missing executable returns False with a clear message."""
    manager = Dummy()
    assert manager.run_command(["definitely-not-a-real-binary-xyz"]) is False
    assert "command not found" in "\n".join(manager.output)


def test_run_command_empty_command_is_noop() -> None:
    """An empty command succeeds without running anything."""
    assert Dummy().run_command([]) is True


def test_interactive_manager_inherits_terminal() -> None:
    """Interactive managers do not capture output."""
    with patch("one_updater.package_managers.base.subprocess.run") as run:
        assert InteractiveDummy().run_command(["x"]) is True
    assert "capture_output" not in run.call_args.kwargs


def test_sudo_command_inherits_terminal() -> None:
    """sudo commands always get the real terminal for the password prompt."""
    with patch("one_updater.package_managers.base.subprocess.run") as run:
        assert Dummy().run_command(["sudo", "x"]) is True
    assert "capture_output" not in run.call_args.kwargs


def test_stream_output_tees_into_log(capsys) -> None:
    """With stream_output set (-v), output is shown live and still logged."""
    manager = Dummy()
    manager.stream_output = True
    assert manager.run_command([sys.executable, "-c", "print('live')"]) is True
    assert "live" in capsys.readouterr().out
    assert "live" in "\n".join(manager.output)


def test_stream_output_failure_is_logged() -> None:
    """A failing streamed command is False with its output and exit code logged."""
    manager = Dummy()
    manager.stream_output = True
    code = "import sys; print('bad'); sys.exit(2)"
    assert manager.run_command([sys.executable, "-c", code]) is False
    joined = "\n".join(manager.output)
    assert "bad" in joined and "exit code 2" in joined


def test_run_command_with_output_returns_stdout() -> None:
    """run_command_with_output returns (ok, stdout, stderr)."""
    ok, stdout, _ = Dummy().run_command_with_output(
        [sys.executable, "-c", "print('x')"]
    )
    assert ok is True
    assert stdout.strip() == "x"


def test_run_command_with_output_missing_binary() -> None:
    """A missing binary yields ok=False with the reason in stderr."""
    ok, stdout, stderr = Dummy().run_command_with_output(["no-such-binary-xyz"])
    assert ok is False
    assert stdout == ""
    assert "command not found" in stderr
