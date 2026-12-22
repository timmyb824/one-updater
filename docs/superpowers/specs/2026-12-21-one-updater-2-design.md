# one-updater 2.0 design

Date: 2026-12-21
Status: approved in conversation, pending written-spec review

## Goals

- Remove the config file. Behavior is controlled by flags.
- Be opinionated: detect installed package managers, skip the rest.
- One consistent run experience and one logging path.
- Make `export -m <manager>` return only that manager's packages.
- Stay in Python.

## Non-goals

- Backward compatibility with 1.x config files or export files (none in use).
- Custom per-manager commands.
- pip `virtualenv` / `pyenv` support (dropped; uv replaces it).
- Windows support beyond adding `winget`; no other Windows-specific work.

## CLI

| Command | Behavior |
|---|---|
| `one-updater` / `one-updater upgrade` | Upgrade every detected manager. `-o/--only` and `-x/--skip`, both repeatable. |
| `one-updater list` | Show which managers are detected on this machine. |
| `one-updater export` | Export packages. `-m/--manager` limits to one or more managers. `--include-unmanaged` is opt-in. `-f/--format`, `--output` as today if still needed. |
| `one-updater import FILE` | Install packages from an export file. |
| `one-updater version` | Print version. |

Removed: `init`, `update` (merged into `upgrade`), config file, `load_config`, `get_default_config_path`.

Rules:
- `-o NAME` for a manager that is not installed is an error (named explicitly).
- Unknown manager names in `-o`/`-x`/`-m` are an error listing valid names.
- A failing manager does not stop the run. Exit code is non-zero if any manager failed.
- `-o` and `-x` are mutually exclusive.

## Architecture

```
one_updater/
  cli.py        argparse + dispatch only
  runner.py     runs upgrades, returns Result objects
  ui.py         summary table + run log
  transfer.py   export / import
  package_managers/   (directory name kept to avoid rename churn)
    base.py     PackageManager base + run_command helpers
    registry.py plain list of manager classes, selection + validation
    <one module per manager>
```

`PackageManager` base:
- Declarative fields: `name`, `binary`, `upgrade_commands` (list of argv lists run in order).
- Optional: `list_packages()`, `install_package(name)`.
- Managers needing real logic override `upgrade()` (apt/dnf/pacman sudo handling, go, bin).
- `is_available()` is `shutil.which(binary) is not None`. No `which` subprocess.
- One `run(argv)` helper: captures output to the run log, passes the terminal through only for sudo, returns `Result(ok, duration, output)`. No `verbose` flag, no `_status` plumbing.
- Each manager's steps are audited for duplicates (npm currently runs `npm update -g` for both update and upgrade; it becomes a single step).

## Output and logging

- One live status line per manager while running, then a summary table: manager, status (updated / skipped: not installed / failed), duration.
- Full command output goes to one log file (`~/.local/state/one-updater/last-run.log`, overwritten each run).
- Output is printed to the terminal only for failed managers.
- `-v/--verbose` stays only as "stream command output live". No other logging config.

## Export / import format

Flat YAML map of manager to package list:

```yaml
brew: [git, jq]
cargo: [ripgrep]
go: [github.com/x/y]
unmanaged: [foo, bar]   # only with --include-unmanaged; ignored by import
```

- `export -m go` writes only the `go` key and never scans for unmanaged binaries.
- `import` installs only for detected managers; others are reported as skipped.
- `scan_unmanaged_binaries` is kept, called only under `--include-unmanaged`.

## Managers

Existing: homebrew, pip, pipx, uv, npm, cargo, gem, go, apt, dnf, pacman, flatpak, snap, pkgx, bin, basher, krew, ghcli, micro, tldr, vagrant plugins.

Added: `mise`, `rustup`, `winget`, `bun`, `helm` (plugins).

Exact upgrade/list/install commands for the five new managers are unverified and must be confirmed against each tool's docs during planning, not assumed:
- mise: likely `mise upgrade`
- rustup: likely `rustup update`
- winget: likely `winget upgrade --all`
- bun: `bun upgrade` updates bun itself; global packages may need `bun update -g`
- helm: plugin upgrade needs `helm plugin list` parsing then `helm plugin update <name>`

## Testing

- Parametrized test across all managers: detection with patched `shutil.which`, and exact argv asserted.
- Tests for `-o`/`-x` handling and validation, non-zero exit on failure, scoped export (`-m go` has no other keys, no unmanaged scan), import skip path for undetected managers.
- `test_export_import.py` (979 lines) is rewritten against the new format.
- Verification: `uv run pytest`, `ruff`, `ty`.

## Migration

- Released as 2.0 (breaking). The final commit uses `feat!:` plus a `BREAKING CHANGE:` footer so semantic-release bumps the major and writes the CHANGELOG entry (CHANGELOG.md is generated; do not edit it by hand).
- README states that the config file is removed and how `-o`/`-x` replace it.
- black/isort stay for now (CI runs `black --check`). The ruff migration is a separate `chore:` commit, out of scope.

## Risks

- Large diff touching every manager module; mitigated by the parametrized test.
- Windows `winget` support is untested locally (macOS dev machine).
- `bin`, `go`, and `pip` have the most custom logic and the highest regression risk.

## Decisions made during planning

- Multi-step managers run every step and fail if any step failed (they do not stop at the first failure).
- `cargo` no longer runs `rustup update`; `rustup` is its own manager. `uv self update` is dropped (fails for brew-installed uv). `dnf` runs `sudo dnf upgrade -y` only; `pacman` runs `sudo pacman -Syu --noconfirm`.
- Managers that need a password prompt (`sudo ...`, brew) have `interactive = True` and inherit the terminal; everything else is captured to the log and shown in a spinner.
- Export progress lines go to stderr so `one-updater export > file.yaml` stays clean YAML on stdout.
- `export -m X` errors if X is unknown, not export-capable, or not installed.
- The new managers are upgrade-only (no export/import).
