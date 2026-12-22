"""Run upgrades across package managers and collect results."""

import time
import traceback
from dataclasses import dataclass

from rich.console import Console

from one_updater.package_managers.base import PackageManager


@dataclass
class Result:
    """Outcome of upgrading one package manager."""

    name: str
    ok: bool
    duration: float
    output: str


def _upgrade(manager: PackageManager) -> bool:
    """Run one manager's upgrade; a crash is recorded as a failure with traceback."""
    try:
        return manager.upgrade()
    except Exception:  # noqa: BLE001 - one broken manager must not stop the rest
        manager.output.append(traceback.format_exc())
        return False


def run_upgrades(
    managers: list[PackageManager],
    console: Console,
    *,
    stream_output: bool = False,
) -> list[Result]:
    """Upgrade each manager in turn and return one Result per manager.

    Interactive managers (sudo/brew) and ``stream_output`` runs print a plain
    header and use the real terminal; the rest run under a spinner with their
    output captured for the log.
    """
    results: list[Result] = []
    for manager in managers:
        manager.stream_output = stream_output
        message = f"[bold blue]Upgrading {manager.name}...[/bold blue]"
        started = time.monotonic()
        if manager.interactive or stream_output:
            console.print(message)
            ok = _upgrade(manager)
        else:
            with console.status(message):
                ok = _upgrade(manager)
        results.append(
            Result(
                manager.name,
                ok,
                time.monotonic() - started,
                "\n".join(manager.output),
            )
        )
    return results
