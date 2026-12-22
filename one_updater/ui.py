"""Summary table and run log for upgrade runs."""

from pathlib import Path

from rich.console import Console
from rich.table import Table

from one_updater.runner import Result

LOG_PATH = Path.home() / ".local" / "state" / "one-updater" / "last-run.log"


def write_log(results: list[Result], path: Path = LOG_PATH) -> None:
    """Write the full output of every manager to the run log (overwritten)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    sections = [
        f"=== {r.name} ({'ok' if r.ok else 'failed'}, {r.duration:.1f}s) ===\n{r.output}"
        for r in results
    ]
    path.write_text("\n\n".join(sections) + "\n", encoding="utf-8")


def print_summary(
    results: list[Result],
    not_installed: list[str],
    console: Console,
    log_path: Path = LOG_PATH,
) -> None:
    """Print the results table, skipped managers, and output of failed managers."""
    table = Table(title="Upgrade summary")
    table.add_column("Manager", style="cyan")
    table.add_column("Status")
    table.add_column("Time", justify="right")
    for result in results:
        status = "[green]✓ upgraded[/green]" if result.ok else "[red]✗ failed[/red]"
        table.add_row(result.name, status, f"{result.duration:.1f}s")
    console.print(table)

    if not_installed:
        console.print(f"[dim]Skipped (not installed): {', '.join(not_installed)}[/dim]")

    for result in results:
        if not result.ok:
            console.print(f"\n[red]--- {result.name} output ---[/red]")
            console.print(result.output, markup=False, highlight=False)

    console.print(f"[dim]Full log: {log_path}[/dim]")
