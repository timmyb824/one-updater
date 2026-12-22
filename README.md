# One Updater

Upgrade every package manager on your machine with one command. Managers that
are not installed are skipped automatically; there is no config file.

## Supported package managers

apt, basher, bin, brew, bun, cargo, dnf, flatpak, gem, gh (extensions), go,
helm (plugins), krew, micro (plugins), mise, npm, pacman, pip, pipx, pkgx,
rustup, snap, tldr, uv (tools), vagrant (plugins), winget.

## Installation

```bash
uv tool install one-updater
# or
pip install one-updater
```

Upgrade with `uv tool upgrade one-updater` (or `pip install --upgrade one-updater`).

## Usage

```bash
one-updater                    # upgrade everything that is installed
one-updater -o brew -o npm     # only these managers
one-updater -x pip             # everything except these
one-updater -v                 # stream command output live
one-updater list               # show which managers were detected
```

A run prints a results table and writes the output of every manager to
`~/.local/state/one-updater/last-run.log`. Output is shown on screen only for
managers that fail. Managers that prompt for a password (sudo, brew) use your
real terminal, so the log holds only their commands and exit codes. The exit code is non-zero if any manager failed.

Naming a manager with `-o` that is not installed is an error; the default run
just lists missing managers as skipped.

### Export and import

```bash
one-updater export -o packages.yaml     # all managers that support export
one-updater export -m go                # only go packages
one-updater export --include-unmanaged  # also list binaries no manager owns
one-updater import packages.yaml        # install what is missing
one-updater import packages.yaml -m brew --dry-run
```

The export file is a flat map of manager to package list (YAML, or JSON with
`-f json`). Export progress goes to stderr, so
`one-updater export > packages.yaml` stays clean.

Managers that support export/import: apt, basher, bin, brew, cargo, dnf,
flatpak, gem, gh, go, krew, micro, npm, pacman, pip, pipx, snap, uv, vagrant.

## Upgrading from 1.x

- The config file (`~/.config/one-updater/config.yaml`) and `init` are gone.
  Remove the file; use `-o`/`-x` instead of `enabled:` flags.
- `update` and `upgrade` are one command; `list-managers` is now `list`.
- Custom per-manager `commands:` are not supported.
- pip virtualenv/pyenv support is removed; use uv.
- `cargo` no longer runs `rustup update`; `rustup` is its own manager.
- `uv` upgrades tools only (no `uv self update`).
- `export` no longer prints unmanaged binaries unless you pass
  `--include-unmanaged`, and `export -m go` returns only go packages.

## Contributing

A new manager is usually about ten lines: subclass `PackageManager`, set
`name`, `binary` and `upgrade_commands`, and add the class to
`one_updater/package_managers/registry.py` and to the table in
`tests/test_registry.py`. Override `upgrade()` only when the upgrade needs real
logic, and override `list_packages`/`install_package`/`is_package_installed`
to support export/import.

```bash
uv sync --all-extras --dev
uv run pytest
uv run black .
```

## License

MIT License
