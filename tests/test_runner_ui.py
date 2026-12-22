"""Tests for the upgrade runner and the summary/log output."""

import io

from rich.console import Console

from one_updater.package_managers.base import PackageManager
from one_updater.runner import Result, run_upgrades
from one_updater.ui import print_summary, write_log


class FakeManager(PackageManager):
    """Manager whose upgrade outcome is injected."""

    binary = "fake"

    def __init__(self, name: str, outcome: object, interactive: bool = False) -> None:
        super().__init__()
        self.name = name  # type: ignore[misc]
        self.interactive = interactive  # type: ignore[misc]
        self._outcome = outcome

    def upgrade(self) -> bool:
        if isinstance(self._outcome, Exception):
            raise self._outcome
        self.output.append("did things")
        return bool(self._outcome)


def _console() -> tuple[Console, io.StringIO]:
    """Return a Console writing to a StringIO and that buffer."""
    buffer = io.StringIO()
    return Console(file=buffer, width=100, force_terminal=False), buffer


def test_run_upgrades_reports_success_and_failure() -> None:
    console, _ = _console()
    results = run_upgrades(
        [FakeManager("good", True), FakeManager("bad", False)], console
    )
    assert [(r.name, r.ok) for r in results] == [("good", True), ("bad", False)]
    assert all(r.duration >= 0 for r in results)
    assert results[0].output == "did things"


def test_run_upgrades_survives_a_crashing_manager() -> None:
    console, _ = _console()
    results = run_upgrades(
        [FakeManager("boom", RuntimeError("kaput")), FakeManager("fine", True)],
        console,
    )
    assert [r.ok for r in results] == [False, True]
    assert "RuntimeError: kaput" in results[0].output


def test_run_upgrades_passes_stream_flag_to_managers() -> None:
    console, _ = _console()
    manager = FakeManager("m", True)
    run_upgrades([manager], console, stream_output=True)
    assert manager.stream_output is True


def test_write_log_has_one_section_per_manager(tmp_path) -> None:
    path = tmp_path / "state" / "last-run.log"
    write_log([Result("a", True, 1.2, "out a"), Result("b", False, 0.5, "out b")], path)
    text = path.read_text(encoding="utf-8")
    assert "=== a (ok, 1.2s) ===\nout a" in text
    assert "=== b (failed, 0.5s) ===\nout b" in text


def test_print_summary_shows_table_skipped_and_failed_output(tmp_path) -> None:
    console, buffer = _console()
    print_summary(
        [Result("good", True, 1.0, "fine"), Result("bad", False, 2.0, "it broke")],
        ["apt", "dnf"],
        console,
        tmp_path / "last-run.log",
    )
    text = buffer.getvalue()
    assert "good" in text and "bad" in text
    assert "Skipped (not installed): apt, dnf" in text
    assert "it broke" in text
    assert "fine" not in text.replace("fine,", "")  # ok output is not echoed
    assert "last-run.log" in text


def test_print_summary_without_skipped_omits_the_line(tmp_path) -> None:
    console, buffer = _console()
    print_summary([Result("good", True, 1.0, "")], [], console, tmp_path / "x.log")
    assert "Skipped" not in buffer.getvalue()
