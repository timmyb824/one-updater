"""Export and import installed packages grouped by package manager."""

import contextlib
import json
import os
from typing import Optional

import yaml
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from one_updater.package_managers.registry import PackageManagerRegistry

console = Console()
# Progress and warnings go to stderr so piped export output stays clean.
status_console = Console(stderr=True)

UNMANAGED_KEY = "unmanaged"


class PackageImportError(Exception):
    """Raised by import_packages for fatal input/parse errors."""


def scan_unmanaged_binaries(
    managed_names: set[str],
    scan_dirs: Optional[list[str]] = None,
) -> list[str]:
    """Scan directories for executables not managed by any known package manager.

    Returns a sorted list of binary names found in *scan_dirs* that are
    executable files (or symlinks to them) and whose names are not present
    in *managed_names*.
    """
    if scan_dirs is None:
        scan_dirs = ["/usr/local/bin", os.path.expanduser("~/.local/bin")]

    found: set[str] = set()
    for directory in scan_dirs:
        if not os.path.isdir(directory):
            continue
        with contextlib.suppress(OSError):
            for entry in os.scandir(directory):
                if (
                    not entry.is_dir(follow_symlinks=True)
                    and os.access(entry.path, os.X_OK)
                    and entry.name not in managed_names
                ):
                    found.add(entry.name)
    return sorted(found)


def _managed_names(known: dict[str, list[str]]) -> set[str]:
    """Return every package and binary name owned by an installed manager."""
    names = {package for packages in known.values() for package in packages}
    for name in PackageManagerRegistry.EXPORT_SUPPORTED:
        manager = PackageManagerRegistry.get_manager(name)
        if not manager.is_available():
            continue
        if name not in known:
            names.update(manager.list_packages() or [])
        names.update(manager.list_managed_binaries())
    return names


def _export_targets(managers: Optional[list[str]]) -> list[str]:
    """Return the managers to export, validating any that were named."""
    PackageManagerRegistry.validate_names(managers)
    supported = PackageManagerRegistry.EXPORT_SUPPORTED
    for name in managers or []:
        if name not in supported:
            raise ValueError(f"{name} does not support export")
    return sorted(set(managers)) if managers else sorted(supported)


def export_packages(
    managers: Optional[list[str]],
    output: Optional[str],
    fmt: str,
    include_unmanaged: bool = False,
) -> None:
    """Export installed packages grouped by manager to YAML or JSON.

    Naming a manager that is not installed is an error; without ``managers``
    uninstalled managers are skipped.
    """
    targets = _export_targets(managers)
    result: dict[str, list[str]] = {}
    for name in targets:
        manager = PackageManagerRegistry.get_manager(name)
        if not manager.is_available():
            if managers:
                raise ValueError(f"{name} is not installed")
            continue
        packages = manager.list_packages()
        if not packages:
            status_console.print(f"[dim]- {name}: none found[/dim]")
            continue
        status_console.print(f"[green]✓ {name}[/green]: {len(packages)} package(s)")
        result[name] = sorted(packages)

    if include_unmanaged and (
        unmanaged := scan_unmanaged_binaries(_managed_names(result))
    ):
        result[UNMANAGED_KEY] = unmanaged

    if not result:
        status_console.print("[yellow]No packages found to export[/yellow]")
        return

    if fmt == "json":
        text = json.dumps(result, indent=2)
    else:
        text = yaml.dump(result, default_flow_style=False, sort_keys=True)

    if output:
        with open(output, "w", encoding="utf-8") as handle:
            handle.write(text)
        status_console.print(f"[bold green]Exported to {output}[/bold green]")
    else:
        console.print(text, markup=False, highlight=False, soft_wrap=True)


def _load_export_file(file_path: str) -> dict:
    """Parse a JSON or YAML export file into a manager -> packages mapping."""
    if not os.path.exists(file_path):
        raise PackageImportError(f"File not found: {file_path}")

    with open(file_path, "r", encoding="utf-8") as handle:
        content = handle.read()

    if os.path.splitext(file_path)[1].lower() == ".json":
        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise PackageImportError(f"Invalid JSON: {exc}") from exc
    else:
        try:
            data = yaml.safe_load(content)
        except yaml.YAMLError as exc:
            raise PackageImportError(f"Invalid YAML: {exc}") from exc

    if not isinstance(data, dict):
        raise PackageImportError("export file must map manager names to package lists")
    return data


def import_packages(
    file_path: str,
    managers: Optional[list[str]] = None,
    dry_run: bool = False,
    verbose: bool = False,
) -> None:
    """Read an export file and install every package that is not already present."""
    data = _load_export_file(file_path)
    PackageManagerRegistry.validate_names(managers)

    supported = PackageManagerRegistry.EXPORT_SUPPORTED
    for name in sorted(data):
        if name != UNMANAGED_KEY and name not in supported:
            status_console.print(
                f"[yellow]! {name} is not an exportable package manager, ignoring[/yellow]"
            )
    targets = sorted(name for name in data if name in supported)
    if managers:
        targets = [name for name in targets if name in managers]

    if not targets:
        console.print(
            "[yellow]No packages matched the selected managers;"
            " nothing to import.[/yellow]"
        )
        return

    table = Table(title="Import Results", show_header=True)
    table.add_column("Manager", style="cyan")
    table.add_column("Package", style="white")
    table.add_column("Status")

    summary: dict[str, dict[str, int]] = {}

    for name in targets:
        packages = data[name]
        if not isinstance(packages, list):
            status_console.print(f"[yellow]! {name}: expected list, skipping[/yellow]")
            continue
        if invalid := [pkg for pkg in packages if not isinstance(pkg, str)]:
            status_console.print(
                f"[red]Error: package list for '{name}' contains non-string "
                f"entries: {[type(pkg).__name__ for pkg in invalid]}[/red]"
            )
            continue

        # A leading "-" would be parsed as a flag by the package manager.
        if flagged := [pkg for pkg in packages if pkg.startswith("-")]:
            status_console.print(
                f"[red]Error: package list for '{name}' contains names that look "
                f"like flags: {flagged}[/red]"
            )
            continue

        manager = PackageManagerRegistry.get_manager(name)
        if not manager.is_available():
            status_console.print(f"[yellow]! {name} not installed, skipping[/yellow]")
            continue

        summary[name] = {"installed": 0, "skipped": 0, "failed": 0}
        for package in packages:
            if manager.is_package_installed(package):
                summary[name]["skipped"] += 1
                if verbose:
                    table.add_row(
                        name, package, "[yellow]skipped (already installed)[/yellow]"
                    )
                continue
            if dry_run:
                table.add_row(name, package, "[blue]would install[/blue]")
                continue
            seen = len(manager.output)
            if manager.install_package(package):
                summary[name]["installed"] += 1
                table.add_row(name, package, "[green]installed[/green]")
            else:
                summary[name]["failed"] += 1
                table.add_row(name, package, "[red]failed[/red]")
                status_console.print(
                    f"[red]--- {escape(name)} {escape(package)} output ---[/red]"
                )
                status_console.print(
                    "\n".join(manager.output[seen:]), markup=False, highlight=False
                )

    if not summary:
        console.print(
            "[yellow]Nothing was imported (all packages already installed"
            " or no valid entries).[/yellow]"
        )
        return

    console.print(table)
    console.print("\n[bold]Summary:[/bold]")
    for name, counts in sorted(summary.items()):
        console.print(
            f"  {name}: "
            f"[green]{counts['installed']} installed[/green], "
            f"[yellow]{counts['skipped']} skipped[/yellow], "
            f"[red]{counts['failed']} failed[/red]"
        )
