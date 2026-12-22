#!/usr/bin/env python3
"""Command line interface for one-updater."""

import argparse
import sys
from importlib.metadata import version
from typing import Optional

from rich.console import Console
from rich.markup import escape
from rich.table import Table

from one_updater.package_managers.registry import PackageManagerRegistry
from one_updater.runner import run_upgrades
from one_updater.transfer import PackageImportError, export_packages, import_packages
from one_updater.ui import print_summary, write_log

console = Console()
error_console = Console(stderr=True)

COMMANDS = ("upgrade", "list", "export", "import", "version")

DESCRIPTION = """
One Updater: upgrade every package manager on this machine with one command.
Managers that are not installed are skipped automatically.

Examples:
  %(prog)s                          Upgrade everything that is installed
  %(prog)s -o brew -o npm           Upgrade only brew and npm
  %(prog)s -x pip                   Upgrade everything except pip
  %(prog)s list                     Show which managers were detected
  %(prog)s export -o pkgs.yaml      Export installed packages
  %(prog)s export -m go             Export only go packages
  %(prog)s import pkgs.yaml         Install packages from an export file
"""


def with_default_command(argv: list[str]) -> list[str]:
    """Prepend ``upgrade`` unless argv already starts with a command or -h."""
    if argv and (argv[0] in COMMANDS or argv[0] in ("-h", "--help")):
        return argv
    return ["upgrade", *argv]


def run_upgrade_command(args: argparse.Namespace) -> int:
    """Upgrade the selected managers and return the exit code."""
    managers, not_installed = PackageManagerRegistry.select(args.only, args.skip)
    if not managers:
        console.print("[yellow]No supported package managers found[/yellow]")
        return 0
    results = run_upgrades(managers, console, stream_output=args.verbose)
    write_log(results)
    print_summary(results, not_installed, console)
    return 0 if all(result.ok for result in results) else 1


def run_list_command(_args: argparse.Namespace) -> int:
    """Show every supported manager and whether it was detected."""
    table = Table(title="Package managers")
    table.add_column("Manager", style="cyan")
    table.add_column("Detected")
    for name in PackageManagerRegistry.names():
        found = PackageManagerRegistry.get_manager(name).is_available()
        table.add_row(name, "[green]✓[/green]" if found else "[dim]-[/dim]")
    console.print(table)
    return 0


def run_export_command(args: argparse.Namespace) -> int:
    """Export installed packages."""
    export_packages(args.manager, args.output, args.format, args.include_unmanaged)
    return 0


def run_import_command(args: argparse.Namespace) -> int:
    """Install packages from an export file."""
    import_packages(args.file, args.manager, args.dry_run, args.verbose)
    return 0


def run_version_command(_args: argparse.Namespace) -> int:
    """Print the installed version."""
    console.print(f"[blue]one-updater version {version('one-updater')}[/blue]")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser with all subcommands."""
    parser = argparse.ArgumentParser(
        prog="one-updater",
        description=DESCRIPTION,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    upgrade = subparsers.add_parser(
        "upgrade", help="upgrade installed package managers (default)"
    )
    selection = upgrade.add_mutually_exclusive_group()
    selection.add_argument(
        "-o",
        "--only",
        action="append",
        metavar="NAME",
        help="only upgrade this manager (repeatable)",
    )
    selection.add_argument(
        "-x",
        "--skip",
        action="append",
        metavar="NAME",
        help="skip this manager (repeatable)",
    )
    upgrade.add_argument(
        "-v", "--verbose", action="store_true", help="stream command output live"
    )
    upgrade.set_defaults(run=run_upgrade_command)

    listing = subparsers.add_parser("list", help="show which managers are detected")
    listing.set_defaults(run=run_list_command)

    export = subparsers.add_parser("export", help="export installed packages")
    export.add_argument(
        "-m",
        "--manager",
        action="append",
        metavar="NAME",
        help="only export this manager (repeatable)",
    )
    export.add_argument(
        "-o", "--output", metavar="FILE", help="output file (default: stdout)"
    )
    export.add_argument(
        "-f", "--format", choices=["yaml", "json"], default="yaml", help="output format"
    )
    export.add_argument(
        "--include-unmanaged",
        action="store_true",
        help="also list binaries in /usr/local/bin and ~/.local/bin that no manager owns",
    )
    export.set_defaults(run=run_export_command)

    import_ = subparsers.add_parser("import", help="install packages from an export")
    import_.add_argument("file", metavar="FILE", help="path to the export file")
    import_.add_argument(
        "-m",
        "--manager",
        action="append",
        metavar="NAME",
        help="only import this manager (repeatable)",
    )
    import_.add_argument(
        "--dry-run", action="store_true", help="show what would be installed"
    )
    import_.add_argument(
        "-v", "--verbose", action="store_true", help="also list skipped packages"
    )
    import_.set_defaults(run=run_import_command)

    version_ = subparsers.add_parser("version", help="show the version")
    version_.set_defaults(run=run_version_command)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """Run the CLI and return the process exit code."""
    raw = sys.argv[1:] if argv is None else argv
    args = build_parser().parse_args(with_default_command(raw))
    try:
        return args.run(args)
    except (ValueError, PackageImportError) as exc:
        error_console.print(f"[red]Error: {escape(str(exc))}[/red]")
        return 1


if __name__ == "__main__":
    sys.exit(main())
