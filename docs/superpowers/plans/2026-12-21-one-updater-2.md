# one-updater 2.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the config-driven updater with a detect-and-skip tool controlled by flags, with one upgrade verb, a results table, one log file, and a scoped export/import.

**Architecture:** `PackageManager` becomes a small declarative base (`name`, `binary`, `upgrade_commands`, `interactive`). A manager overrides `upgrade()` only when it needs real logic. `registry.py` is a plain list of classes plus selection/validation. `runner.py` runs upgrades, `ui.py` prints the table and writes the log, `transfer.py` holds export/import, `cli.py` is argparse and dispatch only.

**Tech Stack:** Python 3.11+, rich, pyyaml, pytest, uv, black + isort (the repo's CI uses black; the ruff migration is a separate chore, out of scope).

Spec: `docs/superpowers/specs/2026-12-21-one-updater-2-design.md`

---

## Ground rules (apply to every task)

- Run everything from the repo root with `uv run ...`. First time: `uv sync --all-extras --dev`.
- Every function and class gets type hints and a docstring (repo rule).
- Before every commit run `uv run isort --profile black one_updater tests && uv run black one_updater tests`. The pre-commit `black`/`isort` hooks otherwise reformat and fail the first commit attempt.
- Commit trailer on every commit: `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Do not skip the Sourcery hook. If it fails because it is not authenticated, stop and report it.
- Tasks 1-5 and 7-9 leave `cli.py` temporarily broken (it still imports removed APIs). Run only the test files named in each task until Task 9 rewrites `cli.py`.

## Deletions that need your OK before execution

- `one_updater/configs/all_config.yaml`, `one_updater/configs/default_config.yaml` (config is gone)
- `tests/conftest.py` (its only fixture builds a config file)
- `tests/test_export_import.py` (split into `tests/test_managers.py` and `tests/test_transfer.py`, then removed)

## Behavior changes to know about (decided here, flag if you disagree)

| Change | Why |
|---|---|
| `cargo` no longer runs `rustup update`; the new `rustup` manager does | one tool, one job |
| `uv` upgrades tools only; no `uv self update` | `uv self update` fails for brew/pip-installed uv and would show a permanent failure |
| `dnf`: `sudo dnf upgrade -y` only | `dnf check-update` exits 100 when updates exist, which reads as failure |
| `pacman`: `sudo pacman -Syu --noconfirm` | separate `-Sy` then `-Su` is an unsupported partial-upgrade pattern |
| Multi-step managers run every step and fail if any step failed | matches the old behavior where update and upgrade ran independently (`gem update --system` fails on brew-managed ruby and must not block `gem update`) |
| `pip` upgrades the `pip` on PATH only | virtualenv/pyenv dropped. PEP 668 "externally managed" Pythons will show a failure with the pip error in the output |
| Export errors (unknown, unsupported, or not-installed manager named with `-m`) instead of warning | fail fast |

---

### Task 0: Amend the spec for decisions made while planning

**Files:**
- Modify: `docs/superpowers/specs/2026-12-21-one-updater-2-design.md`

- [ ] **Step 1: Replace the Architecture file tree**

Replace the fenced tree under `## Architecture` (the block starting `one_updater/` and ending at the `<one module per manager...>` line) with:

````markdown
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
````

- [ ] **Step 2: Replace the Migration section**

Replace the whole `## Migration` section with:

```markdown
## Migration

- Released as 2.0 (breaking). The final commit uses `feat!:` plus a `BREAKING CHANGE:` footer so semantic-release bumps the major and writes the CHANGELOG entry (CHANGELOG.md is generated; do not edit it by hand).
- README states that the config file is removed and how `-o`/`-x` replace it.
- black/isort stay for now (CI runs `black --check`). The ruff migration is a separate `chore:` commit, out of scope.
```

- [ ] **Step 3: Append a "Decisions made during planning" section at the end**

```markdown
## Decisions made during planning

- Multi-step managers run every step and fail if any step failed (they do not stop at the first failure).
- `cargo` no longer runs `rustup update`; `rustup` is its own manager. `uv self update` is dropped (fails for brew-installed uv). `dnf` runs `sudo dnf upgrade -y` only; `pacman` runs `sudo pacman -Syu --noconfirm`.
- Managers that need a password prompt (`sudo ...`, brew) have `interactive = True` and inherit the terminal; everything else is captured to the log and shown in a spinner.
- Export progress lines go to stderr so `one-updater export > file.yaml` stays clean YAML on stdout.
- `export -m X` errors if X is unknown, not export-capable, or not installed.
- The new managers are upgrade-only (no export/import).
```

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers/specs/2026-12-21-one-updater-2-design.md
git commit -m "docs: amend 2.0 spec with planning decisions

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 1: Rewrite the `PackageManager` base class

**Files:**
- Modify (full rewrite): `one_updater/package_managers/base.py`
- Create: `tests/test_base.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_base.py`:

```python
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


def test_stream_output_inherits_terminal() -> None:
    """With stream_output set (-v), output is not captured."""
    manager = Dummy()
    manager.stream_output = True
    with patch("one_updater.package_managers.base.subprocess.run") as run:
        assert manager.run_command(["x"]) is True
    assert "capture_output" not in run.call_args.kwargs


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
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_base.py -q`
Expected: failures/errors (old `PackageManager.__init__` requires `config`; `Dummy()` raises `TypeError`).

- [ ] **Step 3: Rewrite `base.py`**

Replace the whole file `one_updater/package_managers/base.py` with:

```python
"""Base class for all package managers."""

import shutil
import subprocess
from typing import ClassVar, Optional


class PackageManager:
    """A package manager that can be detected, upgraded, and optionally exported.

    Subclasses set ``name``, ``binary`` and ``upgrade_commands``. Override
    ``upgrade`` only when upgrading needs real logic. Override
    ``list_packages``/``install_package``/``is_package_installed`` to support
    export/import.
    """

    name: ClassVar[str]
    binary: ClassVar[str]
    upgrade_commands: ClassVar[list[list[str]]] = []
    # True for managers that may prompt for a password (sudo, brew casks).
    interactive: ClassVar[bool] = False

    def __init__(self) -> None:
        """Create a manager with an empty output log."""
        self.output: list[str] = []
        self.stream_output = False

    def is_available(self) -> bool:
        """Return True if this manager's binary is on PATH."""
        return shutil.which(self.binary) is not None

    def run_command(self, command: list[str]) -> bool:
        """Run a command, record its output in ``self.output``, return success."""
        if not command:
            return True
        self.output.append(f"$ {' '.join(command)}")
        passthrough = (
            self.interactive or self.stream_output or command[0] == "sudo"
        )
        try:
            if passthrough:
                subprocess.run(command, check=True)
            else:
                result = subprocess.run(
                    command, capture_output=True, text=True, check=True
                )
                self.output.extend(filter(None, [result.stdout, result.stderr]))
            return True
        except subprocess.CalledProcessError as exc:
            if not passthrough:
                self.output.extend(filter(None, [exc.stdout, exc.stderr]))
            self.output.append(f"exit code {exc.returncode}")
            return False
        except FileNotFoundError:
            self.output.append(f"command not found: {command[0]}")
            return False

    def run_command_with_output(
        self, command: list[str]
    ) -> tuple[bool, Optional[str], Optional[str]]:
        """Run a read-only command and return ``(ok, stdout, stderr)``."""
        try:
            result = subprocess.run(
                command, capture_output=True, text=True, check=True
            )
            return True, result.stdout, result.stderr
        except subprocess.CalledProcessError as exc:
            return False, exc.stdout, exc.stderr
        except FileNotFoundError:
            return False, "", f"command not found: {command[0]}"

    def upgrade(self) -> bool:
        """Run every upgrade command; True only if all of them succeeded."""
        results = [self.run_command(command) for command in self.upgrade_commands]
        return all(results)

    def list_packages(self) -> Optional[list[str]]:
        """Return installed package names, or None if unsupported."""
        return None

    def install_package(self, _name: str) -> bool:
        """Install a single package by name. Returns False if unsupported."""
        return False

    def is_package_installed(self, _name: str) -> bool:
        """Check whether a package is already installed (False if unsupported)."""
        return False

    def list_managed_binaries(self) -> list[str]:
        """Return executable names this manager places in bin directories.

        Used to filter binaries whose package name differs from the executable
        name (e.g. ``bin`` stores URLs but installs executables).
        """
        return []
```

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/test_base.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
uv run isort --profile black one_updater tests && uv run black one_updater tests
git add one_updater/package_managers/base.py tests/test_base.py
git commit -m "refactor(managers): rewrite base class as declarative detect-and-run

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 2: Convert the simple existing managers to declarative form

Each manager below loses `__init__`, `_check_available`, `is_available`, `update` and `upgrade`, and gains class attributes. All other methods (`list_packages`, `install_package`, `is_package_installed`, `list_managed_binaries`, helpers) stay byte-for-byte unchanged. Tests come in Task 5 (they need the registry); each file here is checked by an import smoke test.

**Files (all Modify):** `one_updater/package_managers/{apt,bin,brew,dnf,flatpak,gem,ghcli,krew,micro,npm,pacman,pipx,pkgx,snap,tldr,uv,vagrant}.py`

- [ ] **Step 1: `apt.py`**

Replace from the `class AptManager` line up to (not including) `def list_packages` with:

```python
class AptManager(PackageManager):
    """Manager for apt packages."""

    name = "apt"
    binary = "apt"
    interactive = True
    upgrade_commands = [
        ["sudo", "apt-get", "update"],
        ["sudo", "apt-get", "upgrade", "-y"],
    ]

```

- [ ] **Step 2: `bin.py`**

Replace from `class BinManager` up to (not including) `@staticmethod` / `def _parse_bin_ls` with:

```python
class BinManager(PackageManager):
    """Manager for binaries installed with bin (https://github.com/marcosnils/bin)."""

    name = "bin"
    binary = "bin"
    upgrade_commands = [["bin", "update"]]

```

- [ ] **Step 3: `brew.py`**

Delete the lines `import subprocess` and `import sys`. Replace from `class HomebrewManager` up to (not including) `def list_packages` with:

```python
class HomebrewManager(PackageManager):
    """Manager for Homebrew packages."""

    name = "brew"
    binary = "brew"
    interactive = True
    upgrade_commands = [["brew", "update"], ["brew", "upgrade"]]

```

- [ ] **Step 4: `dnf.py`**

Delete `import logging`. Replace from `class DnfManager` up to (not including) `def list_packages` with:

```python
class DnfManager(PackageManager):
    """Package manager for RHEL/Fedora systems using DNF."""

    name = "dnf"
    binary = "dnf"
    interactive = True
    upgrade_commands = [["sudo", "dnf", "upgrade", "-y"]]

```

- [ ] **Step 5: `flatpak.py`**

Delete `import logging`. Replace from `class FlatpakManager` up to (not including) `def list_packages` with:

```python
class FlatpakManager(PackageManager):
    """Package manager for Flatpak applications."""

    name = "flatpak"
    binary = "flatpak"
    upgrade_commands = [["flatpak", "update", "-y"]]

```

- [ ] **Step 6: `gem.py`**

Delete `import logging`. Replace from `class GemManager` up to (not including) `def list_packages` with:

```python
class GemManager(PackageManager):
    """Manager for gem packages."""

    name = "gem"
    binary = "gem"
    upgrade_commands = [["gem", "update", "--system"], ["gem", "update"]]

```

- [ ] **Step 7: `ghcli.py`**

Replace from `class GhCliManager` up to (not including) `def list_packages` with:

```python
class GhCliManager(PackageManager):
    """Manager for GitHub CLI extensions."""

    name = "gh-cli"
    binary = "gh"
    upgrade_commands = [["gh", "extension", "upgrade", "--all"]]

```

- [ ] **Step 8: `krew.py`**

Replace from `class KubectlKrewManager` up to (not including) `def list_packages` with:

```python
class KubectlKrewManager(PackageManager):
    """Manager for kubectl-krew packages."""

    name = "krew"
    binary = "kubectl-krew"
    upgrade_commands = [["kubectl", "krew", "update"], ["kubectl", "krew", "upgrade"]]

```

- [ ] **Step 9: `micro.py`**

Replace from `class MicroEditorManager` up to (not including) `def list_packages` with:

```python
class MicroEditorManager(PackageManager):
    """Manager for micro-editor plugins."""

    name = "micro"
    binary = "micro"
    upgrade_commands = [["micro", "-plugin", "update"]]

```

- [ ] **Step 10: `npm.py`**

Replace from `class NpmManager` up to (not including) `def list_packages` with:

```python
class NpmManager(PackageManager):
    """Manager for global npm packages."""

    name = "npm"
    binary = "npm"
    upgrade_commands = [["npm", "update", "-g"]]

```

- [ ] **Step 11: `pacman.py`**

Delete `import logging`. Replace from `class PacmanManager` up to (not including) `def list_packages` with:

```python
class PacmanManager(PackageManager):
    """Package manager for Arch Linux systems using Pacman."""

    name = "pacman"
    binary = "pacman"
    interactive = True
    upgrade_commands = [["sudo", "pacman", "-Syu", "--noconfirm"]]

```

- [ ] **Step 12: `pipx.py`**

Replace from `class PipxManager` up to (not including) `def list_packages` with:

```python
class PipxManager(PackageManager):
    """Manager for pipx packages."""

    name = "pipx"
    binary = "pipx"
    upgrade_commands = [["pipx", "upgrade-all"]]

```

- [ ] **Step 13: `snap.py`**

Replace from `class SnapManager` up to (not including) `def list_packages` with:

```python
class SnapManager(PackageManager):
    """Manager for snap packages."""

    name = "snap"
    binary = "snap"
    interactive = True
    upgrade_commands = [["sudo", "snap", "refresh"]]

```

- [ ] **Step 14: `uv.py`**

Replace from `class UvManager` up to (not including) `def list_packages` with:

```python
class UvManager(PackageManager):
    """Manager for uv tools (``uv tool``)."""

    name = "uv"
    binary = "uv"
    upgrade_commands = [["uv", "tool", "upgrade", "--all"]]

```

- [ ] **Step 15: `vagrant.py`**

Replace from `class VagrantPluginManager` up to (not including) `def list_packages` with:

```python
class VagrantPluginManager(PackageManager):
    """Manager for vagrant plugins."""

    name = "vagrant"
    binary = "vagrant"
    upgrade_commands = [["vagrant", "plugin", "update"]]

```

- [ ] **Step 16: `pkgx.py` and `tldr.py` (full replacement; they have no list/install methods)**

`one_updater/package_managers/pkgx.py`:

```python
"""pkgx package manager implementation."""

from .base import PackageManager


class PkgxManager(PackageManager):
    """Manager for pkgx packages."""

    name = "pkgx"
    binary = "pkgx"
    upgrade_commands = [["pkgx", "mash", "pkgx/cache", "upgrade"]]
```

`one_updater/package_managers/tldr.py`:

```python
"""tldr package manager implementation."""

from .base import PackageManager


class TldrManager(PackageManager):
    """Manager for the tldr pages cache."""

    name = "tldr"
    binary = "tldr"
    upgrade_commands = [["tldr", "--update"]]
```

- [ ] **Step 17: Import smoke test**

Run:

```bash
uv run python - <<'EOF'
import importlib
for mod in "apt bin brew dnf flatpak gem ghcli krew micro npm pacman pipx pkgx snap tldr uv vagrant".split():
    importlib.import_module(f"one_updater.package_managers.{mod}")
print("ok")
EOF
```
Expected: `ok`. (The package `__init__.py` still imports `basher`, `cargo`, `go`, `pip`; those are rewritten in Task 3 and `__init__.py` in Task 5, so if this fails with an `ImportError` from `__init__`, do Task 3 first and rerun.)

- [ ] **Step 18: Commit**

```bash
uv run isort --profile black one_updater tests && uv run black one_updater tests
git add one_updater/package_managers
git commit -m "refactor(managers): make simple managers declarative

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 3: Rewrite the managers with real logic (basher, cargo, go, pip)

**Files:**
- Modify (full rewrite): `one_updater/package_managers/{basher,cargo,go,pip}.py`
- Create: `tests/test_custom_managers.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_custom_managers.py`:

```python
"""Tests for managers that override upgrade() with real logic."""

import json
from unittest.mock import patch

from one_updater.package_managers.basher import BasherManager
from one_updater.package_managers.cargo import CargoManager
from one_updater.package_managers.go import GoManager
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
        with (
            patch.object(manager, "list_packages", return_value=["ripgrep", "bat"]),
            patch.object(manager, "run_command", return_value=True) as run,
        ):
            assert manager.upgrade() is True
        assert _commands(run) == [
            ["cargo", "install", "ripgrep"],
            ["cargo", "install", "bat"],
        ]

    def test_one_failure_still_attempts_the_rest(self) -> None:
        manager = CargoManager()
        with (
            patch.object(manager, "list_packages", return_value=["a", "b"]),
            patch.object(manager, "run_command", side_effect=[False, True]) as run,
        ):
            assert manager.upgrade() is False
        assert len(run.call_args_list) == 2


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

    def test_failure_is_not_masked_by_a_later_special_case_success(
        self, tmp_path
    ) -> None:
        """Regression: a special-case success used to overwrite an earlier failure."""
        manager = self._manager_with_bin_dir(tmp_path, ["aaa", "yamlfmt"])

        def fake(command: list[str]):
            if command[:2] == ["go", "install"] and "example.com/aaa" in command[2]:
                return False, "", "boom"
            return True, "", ""

        with (
            patch.object(manager, "_module_path", return_value="example.com/aaa"),
            patch.object(manager, "run_command_with_output", side_effect=fake),
        ):
            assert manager.upgrade() is False

    def test_all_success(self, tmp_path) -> None:
        manager = self._manager_with_bin_dir(tmp_path, ["tool"])
        with (
            patch.object(manager, "_module_path", return_value="example.com/tool"),
            patch.object(
                manager, "run_command_with_output", return_value=(True, "", "")
            ) as run,
        ):
            assert manager.upgrade() is True
        run.assert_called_once_with(["go", "install", "example.com/tool@latest"])

    def test_special_case_uses_known_path(self, tmp_path) -> None:
        manager = self._manager_with_bin_dir(tmp_path, ["staticcheck"])
        with patch.object(
            manager, "run_command_with_output", return_value=(True, "", "")
        ) as run:
            assert manager.upgrade() is True
        run.assert_called_once_with(
            ["go", "install", "honnef.co/go/tools/cmd/staticcheck@latest"]
        )

    def test_retries_with_cmd_path_when_root_has_no_package(self, tmp_path) -> None:
        manager = self._manager_with_bin_dir(tmp_path, ["tool"])
        responses = [
            (False, "", "module does not contain package example.com/tool"),
            (True, "", ""),
        ]
        with (
            patch.object(manager, "_module_path", return_value="example.com/tool"),
            patch.object(
                manager, "run_command_with_output", side_effect=responses
            ) as run,
        ):
            assert manager.upgrade() is True
        assert run.call_args_list[1].args[0] == [
            "go",
            "install",
            "example.com/tool/cmd/tool@latest",
        ]

    def test_missing_bin_dir_is_success(self, tmp_path) -> None:
        manager = GoManager()
        manager._bin_dir = lambda: str(tmp_path / "nope")  # type: ignore[method-assign]
        assert manager.upgrade() is True

    def test_gopath_lookup_failure_is_reported(self) -> None:
        manager = GoManager()
        manager._bin_dir = lambda: None  # type: ignore[method-assign]
        assert manager.upgrade() is False

    def test_list_packages_uses_module_paths(self, tmp_path) -> None:
        manager = self._manager_with_bin_dir(tmp_path, ["tool", "staticcheck", "odd"])
        modules = {"tool": "example.com/tool", "odd": None}
        with (
            patch.object(manager, "is_available", return_value=True),
            patch.object(
                manager,
                "_module_path",
                side_effect=lambda path: modules[path.rsplit("/", 1)[-1]],
            ),
        ):
            result = manager.list_packages()
        assert result == [
            "odd",
            "honnef.co/go/tools/cmd/staticcheck",
            "example.com/tool",
        ]

    def test_is_package_installed_strips_cmd_suffix(self, tmp_path) -> None:
        manager = self._manager_with_bin_dir(tmp_path, ["tool"])
        with patch.object(manager, "is_available", return_value=True):
            assert manager.is_package_installed("example.com/repo/cmd/tool") is True
            assert manager.is_package_installed("example.com/repo/other") is False
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_custom_managers.py -q`
Expected: collection/import errors or failures (old classes take `config`, have no `_bin_dir`).

- [ ] **Step 3: Rewrite `basher.py`**

```python
"""basher package manager implementation."""

import os

from .base import PackageManager


class BasherManager(PackageManager):
    """Manager for basher packages."""

    name = "basher"
    binary = "basher"

    def upgrade(self) -> bool:
        """Pull basher itself, then upgrade each outdated package."""
        if not self.run_command(["bash", "-c", "cd ~/.basher && git pull"]):
            return False
        ok, stdout, _ = self.run_command_with_output(["basher", "outdated"])
        if not ok:
            self.output.append("basher outdated failed")
            return False
        outdated = [line.strip() for line in (stdout or "").splitlines() if line.strip()]
        results = [
            self.run_command(["basher", "upgrade", package]) for package in outdated
        ]
        return all(results)

    def list_packages(self) -> list[str] | None:
        """Return all basher-installed packages as user/package strings."""
        if not self.is_available():
            return None
        cellar = os.path.expanduser("~/.basher/cellar/packages")
        if not os.path.isdir(cellar):
            return []
        return [
            f"{user}/{pkg}"
            for user in os.listdir(cellar)
            if os.path.isdir(user_dir := os.path.join(cellar, user))
            for pkg in os.listdir(user_dir)
            if os.path.isdir(os.path.join(user_dir, pkg))
        ]

    def install_package(self, name: str) -> bool:
        """Install a basher package by user/package identifier."""
        if not self.is_available():
            return False
        return self.run_command(["basher", "install", name])

    def is_package_installed(self, name: str) -> bool:
        """Check whether a basher package is installed."""
        if "/" not in name:
            return False
        user, pkg = name.split("/", 1)
        path = os.path.expanduser(f"~/.basher/cellar/packages/{user}/{pkg}")
        return os.path.isdir(path)
```

- [ ] **Step 4: Rewrite `cargo.py`**

```python
"""cargo package manager implementation."""

from typing import Optional

from .base import PackageManager


class CargoManager(PackageManager):
    """Manager for cargo-installed packages (``cargo install``)."""

    name = "cargo"
    binary = "cargo"

    def upgrade(self) -> bool:
        """Reinstall every cargo-installed package to pick up new versions."""
        packages = self.list_packages() or []
        results = [self.run_command(["cargo", "install", pkg]) for pkg in packages]
        return all(results)

    def list_packages(self) -> Optional[list[str]]:
        """Return all cargo-installed package names."""
        if not self.is_available():
            return None
        ok, stdout, _ = self.run_command_with_output(["cargo", "install", "--list"])
        if not ok or not stdout:
            return []
        return [line.split()[0] for line in stdout.splitlines() if ":" in line]

    def install_package(self, name: str) -> bool:
        """Install a cargo package by name."""
        if not self.is_available():
            return False
        return self.run_command(["cargo", "install", name])

    def is_package_installed(self, name: str) -> bool:
        """Check whether a cargo package is installed."""
        packages = self.list_packages()
        return packages is not None and name in packages
```

- [ ] **Step 5: Rewrite `pip.py`**

```python
"""pip package manager implementation."""

import json
from typing import Optional

from .base import PackageManager


class PipManager(PackageManager):
    """Manager for the pip on PATH."""

    name = "pip"
    binary = "pip"

    def upgrade(self) -> bool:
        """Upgrade every outdated package."""
        ok, stdout, _ = self.run_command_with_output(
            ["pip", "list", "--outdated", "--format=json"]
        )
        if not ok:
            self.output.append("pip list --outdated failed")
            return False
        try:
            outdated = json.loads(stdout or "[]")
        except json.JSONDecodeError as exc:
            self.output.append(f"could not parse pip output: {exc}")
            return False
        results = [
            self.run_command(["pip", "install", "--upgrade", package["name"]])
            for package in outdated
        ]
        return all(results)

    def list_packages(self) -> Optional[list[str]]:
        """Return all pip-installed packages using the system pip."""
        ok, stdout, _ = self.run_command_with_output(["pip", "list", "--format=json"])
        if not ok or not stdout:
            return []
        try:
            packages = json.loads(stdout)
            return [pkg["name"] for pkg in packages]
        except (json.JSONDecodeError, KeyError):
            return []

    def install_package(self, name: str) -> bool:
        """Install a pip package by name."""
        return self.run_command(["pip", "install", name])

    def is_package_installed(self, name: str) -> bool:
        """Check whether a pip package is installed."""
        ok, _, _ = self.run_command_with_output(["pip", "show", name])
        return ok
```

- [ ] **Step 6: Rewrite `go.py`**

```python
"""Go package manager implementation."""

import os
from typing import Optional

from .base import PackageManager


class GoManager(PackageManager):
    """Manager for Go binaries installed with ``go install``."""

    name = "go"
    binary = "go"

    # Known special cases where the install path differs from the module path
    SPECIAL_CASES = {
        "staticcheck": "honnef.co/go/tools/cmd/staticcheck",
        "kube-linter": "golang.stackrox.io/kube-linter/cmd/kube-linter",
        "yamlfmt": "github.com/google/yamlfmt/cmd/yamlfmt",
        "bunster": "github.com/yassinebenaid/bunster/cmd/bunster",
    }

    def _bin_dir(self) -> Optional[str]:
        """Return GOPATH/bin, or None if ``go env GOPATH`` fails."""
        ok, stdout, _ = self.run_command_with_output(["go", "env", "GOPATH"])
        if not ok:
            return None
        return os.path.join((stdout or "").strip() or os.path.expanduser("~/go"), "bin")

    @staticmethod
    def _installed_binaries(bin_dir: str) -> list[str]:
        """Return the sorted regular files in a bin directory (no dotfiles)."""
        return sorted(
            name
            for name in os.listdir(bin_dir)
            if not name.startswith(".") and os.path.isfile(os.path.join(bin_dir, name))
        )

    def _module_path(self, binary_path: str) -> Optional[str]:
        """Return the module path recorded in a Go binary, if any."""
        ok, stdout, _ = self.run_command_with_output(
            ["go", "version", "-m", binary_path]
        )
        if not ok or not stdout:
            return None
        return next(
            (
                line.strip().split("\t")[1]
                for line in stdout.split("\n")
                if line.strip().startswith("mod\t")
            ),
            None,
        )

    def _try_install_package(
        self, binary: str, package_path: str, is_retry: bool = False
    ) -> bool:
        """Install ``package_path@latest``, retrying with common path variants."""
        if binary in self.SPECIAL_CASES:
            package_path = self.SPECIAL_CASES[binary]

        ok, _, stderr = self.run_command_with_output(
            ["go", "install", f"{package_path}@latest"]
        )
        if ok:
            return True

        stderr = (stderr or "").replace("\n", " ")
        if not is_retry:
            if "does not contain package" in stderr:
                if "/cmd/" not in package_path:
                    return self._try_install_package(
                        binary, f"{package_path}/cmd/{binary}", True
                    )
                if package_path.endswith(f"/cmd/{binary}"):
                    return self._try_install_package(
                        binary, package_path.replace(f"/cmd/{binary}", ""), True
                    )
            elif (
                "build constraints exclude all Go files" in stderr
                and "tools" in package_path
            ):
                return self._try_install_package(
                    binary, f"{package_path}/cmd/{binary}", True
                )

        self.output.append(f"Failed to install {package_path}: {stderr}")
        return False

    def upgrade(self) -> bool:
        """Reinstall every binary in GOPATH/bin at its latest version."""
        bin_dir = self._bin_dir()
        if bin_dir is None:
            self.output.append("go env GOPATH failed")
            return False
        if not os.path.isdir(bin_dir):
            return True

        results = []
        for binary in self._installed_binaries(bin_dir):
            if binary in self.SPECIAL_CASES:
                module = binary
            else:
                module = self._module_path(os.path.join(bin_dir, binary)) or binary
            results.append(self._try_install_package(binary, module))
        return all(results)

    def list_packages(self) -> Optional[list[str]]:
        """Return Go module paths for all binaries installed in GOPATH/bin."""
        if not self.is_available():
            return None
        bin_dir = self._bin_dir()
        if bin_dir is None:
            return None
        if not os.path.isdir(bin_dir):
            return []

        packages = []
        for binary in self._installed_binaries(bin_dir):
            if binary in self.SPECIAL_CASES:
                packages.append(self.SPECIAL_CASES[binary])
            else:
                packages.append(
                    self._module_path(os.path.join(bin_dir, binary)) or binary
                )
        return packages

    def install_package(self, name: str) -> bool:
        """Install a Go package by module path using go install."""
        if not self.is_available():
            return False
        return self.run_command(["go", "install", f"{name}@latest"])

    def is_package_installed(self, name: str) -> bool:
        """Check whether a Go package is installed (binary present in GOPATH/bin)."""
        if not self.is_available():
            return False
        bin_dir = self._bin_dir()
        if bin_dir is None:
            return False
        stripped = name.rstrip("/")
        # Handle paths like example.com/repo/cmd/tool: strip the /cmd/<bin> pattern
        if "/cmd/" in stripped:
            stripped = stripped.split("/cmd/")[-1]
        return os.path.isfile(os.path.join(bin_dir, os.path.basename(stripped)))
```

Note: `list_packages` order is now sorted by binary name (it was `os.listdir` order, which is unspecified), which makes exports deterministic.

- [ ] **Step 7: Run to verify pass**

Run: `uv run pytest tests/test_custom_managers.py -q`
Expected: all pass. If `test_list_packages_uses_module_paths` fails on ordering, the expected list in the test is already in sorted-binary order (`odd`, `staticcheck`, `tool`).

- [ ] **Step 8: Commit**

```bash
uv run isort --profile black one_updater tests && uv run black one_updater tests
git add one_updater/package_managers tests/test_custom_managers.py
git commit -m "refactor(managers): rewrite basher, cargo, go and pip without config

pip drops virtualenv/pyenv support. go drops the success-variable
shadowing that let a special-case success hide an earlier failure.

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Add the new managers (mise, rustup, winget, bun, helm)

**Verified locally on 2026-12-21:** `rustup update` (exists), `bun upgrade` (upgrades bun itself), `bun update -g` (the `-g/--global` flag is listed in `bun update --help`), `helm plugin update <plugin>...` (multiple names allowed), `helm plugin list` (tab-separated, header row starting `NAME`).
**Not verified (tool not installed on this machine):** `mise upgrade`, and the `winget upgrade --all ...` flags. Before merging, run `mise upgrade --help` and `winget upgrade --help` on a machine that has them and confirm the argv in the tests below.

**Files:**
- Create: `one_updater/package_managers/{mise,rustup,winget,bun,helm}.py`
- Modify: `tests/test_custom_managers.py` (append the helm tests)

- [ ] **Step 1: Append the failing helm tests to `tests/test_custom_managers.py`**

Add to the imports at the top: `from one_updater.package_managers.helm import HelmManager`, then append:

```python
class TestHelm:
    """helm upgrades all installed plugins in one command."""

    def test_updates_every_listed_plugin(self) -> None:
        manager = HelmManager()
        listing = "NAME\tVERSION\tDESCRIPTION\ndiff\t3.9\tdiff plugin\nsecrets\t4.5\ts\n"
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
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_custom_managers.py -q -k Helm`
Expected: ImportError for `one_updater.package_managers.helm`.

- [ ] **Step 3: Create the five managers**

`one_updater/package_managers/mise.py`:

```python
"""mise package manager implementation."""

from .base import PackageManager


class MiseManager(PackageManager):
    """Manager for tools installed with mise."""

    name = "mise"
    binary = "mise"
    upgrade_commands = [["mise", "upgrade"]]
```

`one_updater/package_managers/rustup.py`:

```python
"""rustup package manager implementation."""

from .base import PackageManager


class RustupManager(PackageManager):
    """Manager for Rust toolchains installed with rustup."""

    name = "rustup"
    binary = "rustup"
    upgrade_commands = [["rustup", "update"]]
```

`one_updater/package_managers/winget.py`:

```python
"""winget package manager implementation."""

from .base import PackageManager


class WingetManager(PackageManager):
    """Manager for Windows Package Manager (winget) applications."""

    name = "winget"
    binary = "winget"
    upgrade_commands = [
        [
            "winget",
            "upgrade",
            "--all",
            "--silent",
            "--accept-source-agreements",
            "--accept-package-agreements",
        ]
    ]
```

`one_updater/package_managers/bun.py`:

```python
"""bun package manager implementation."""

from .base import PackageManager


class BunManager(PackageManager):
    """Manager for bun itself and its global packages."""

    name = "bun"
    binary = "bun"
    upgrade_commands = [["bun", "upgrade"], ["bun", "update", "-g"]]
```

`one_updater/package_managers/helm.py`:

```python
"""helm plugin manager implementation."""

from .base import PackageManager


class HelmManager(PackageManager):
    """Manager for helm plugins."""

    name = "helm"
    binary = "helm"

    def upgrade(self) -> bool:
        """Update every installed helm plugin in one command."""
        ok, stdout, _ = self.run_command_with_output(["helm", "plugin", "list"])
        if not ok:
            self.output.append("helm plugin list failed")
            return False
        # First line is the NAME/VERSION/... header; the name is the first column.
        plugins = [
            line.split("\t")[0].strip()
            for line in (stdout or "").splitlines()[1:]
            if line.strip()
        ]
        if not plugins:
            return True
        return self.run_command(["helm", "plugin", "update", *plugins])
```

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/test_custom_managers.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
uv run isort --profile black one_updater tests && uv run black one_updater tests
git add one_updater/package_managers tests/test_custom_managers.py
git commit -m "feat(managers): add mise, rustup, winget, bun and helm managers

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Registry, package `__init__`, and the all-managers test

**Files:**
- Modify (full rewrite): `one_updater/package_managers/registry.py`, `one_updater/package_managers/__init__.py`
- Create: `tests/test_registry.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_registry.py`:

```python
"""Tests for the registry and for every manager's declared commands."""

from unittest.mock import patch

import pytest

from one_updater.package_managers.base import PackageManager
from one_updater.package_managers.registry import PackageManagerRegistry

EXPECTED_NAMES = {
    "apt", "basher", "bin", "brew", "bun", "cargo", "dnf", "flatpak", "gem",
    "gh-cli", "go", "helm", "krew", "micro", "mise", "npm", "pacman", "pip",
    "pipx", "pkgx", "rustup", "snap", "tldr", "uv", "vagrant", "winget",
}  # fmt: skip

EXPECTED_EXPORT_SUPPORTED = {
    "apt", "basher", "bin", "brew", "cargo", "dnf", "flatpak", "gem", "gh-cli",
    "go", "krew", "micro", "npm", "pacman", "pip", "pipx", "snap", "uv",
    "vagrant",
}  # fmt: skip

# Managers whose upgrade is just a list of commands.
DECLARATIVE_UPGRADES = {
    "apt": [["sudo", "apt-get", "update"], ["sudo", "apt-get", "upgrade", "-y"]],
    "bin": [["bin", "update"]],
    "brew": [["brew", "update"], ["brew", "upgrade"]],
    "bun": [["bun", "upgrade"], ["bun", "update", "-g"]],
    "dnf": [["sudo", "dnf", "upgrade", "-y"]],
    "flatpak": [["flatpak", "update", "-y"]],
    "gem": [["gem", "update", "--system"], ["gem", "update"]],
    "gh-cli": [["gh", "extension", "upgrade", "--all"]],
    "krew": [["kubectl", "krew", "update"], ["kubectl", "krew", "upgrade"]],
    "micro": [["micro", "-plugin", "update"]],
    "mise": [["mise", "upgrade"]],
    "npm": [["npm", "update", "-g"]],
    "pacman": [["sudo", "pacman", "-Syu", "--noconfirm"]],
    "pipx": [["pipx", "upgrade-all"]],
    "pkgx": [["pkgx", "mash", "pkgx/cache", "upgrade"]],
    "rustup": [["rustup", "update"]],
    "snap": [["sudo", "snap", "refresh"]],
    "tldr": [["tldr", "--update"]],
    "uv": [["uv", "tool", "upgrade", "--all"]],
    "vagrant": [["vagrant", "plugin", "update"]],
    "winget": [
        [
            "winget", "upgrade", "--all", "--silent",
            "--accept-source-agreements", "--accept-package-agreements",
        ]
    ],
}  # fmt: skip


def test_registry_contains_exactly_the_expected_managers() -> None:
    assert set(PackageManagerRegistry.names()) == EXPECTED_NAMES


def test_names_are_sorted_and_unique() -> None:
    names = PackageManagerRegistry.names()
    assert names == sorted(set(names))


def test_export_supported_is_derived_from_list_packages_overrides() -> None:
    assert PackageManagerRegistry.EXPORT_SUPPORTED == EXPECTED_EXPORT_SUPPORTED


def test_get_manager_unknown_raises() -> None:
    with pytest.raises(ValueError, match="Unknown package manager: nope"):
        PackageManagerRegistry.get_manager("nope")


@pytest.mark.parametrize("name", sorted(EXPECTED_NAMES))
def test_every_manager_is_detected_by_its_binary(name: str) -> None:
    manager = PackageManagerRegistry.get_manager(name)
    with patch("shutil.which", return_value=None) as which:
        assert manager.is_available() is False
    which.assert_called_once_with(manager.binary)
    with patch("shutil.which", return_value="/usr/bin/x"):
        assert manager.is_available() is True


@pytest.mark.parametrize("name, commands", sorted(DECLARATIVE_UPGRADES.items()))
def test_declarative_upgrade_commands(name: str, commands: list[list[str]]) -> None:
    manager = PackageManagerRegistry.get_manager(name)
    with patch.object(manager, "run_command", return_value=True) as run:
        assert manager.upgrade() is True
    assert [call.args[0] for call in run.call_args_list] == commands


@pytest.mark.parametrize("name", ["apt", "brew", "dnf", "pacman", "snap"])
def test_password_prompting_managers_are_interactive(name: str) -> None:
    assert PackageManagerRegistry.get_manager(name).interactive is True


def _which_only(*binaries: str):
    """Return a shutil.which stand-in that finds only the given binaries."""
    return lambda binary: f"/bin/{binary}" if binary in binaries else None


class TestSelect:
    """select() resolves --only/--skip into runnable managers."""

    def test_default_selects_every_installed_manager(self) -> None:
        with patch("shutil.which", side_effect=_which_only("brew", "npm")):
            managers, not_installed = PackageManagerRegistry.select(None, None)
        assert [m.name for m in managers] == ["brew", "npm"]
        assert "apt" in not_installed
        assert "brew" not in not_installed

    def test_only_selects_named_managers(self) -> None:
        with patch("shutil.which", side_effect=_which_only("brew", "npm")):
            managers, _ = PackageManagerRegistry.select(["npm"], None)
        assert [m.name for m in managers] == ["npm"]

    def test_only_with_missing_manager_raises(self) -> None:
        with patch("shutil.which", return_value=None):
            with pytest.raises(ValueError, match="npm is not installed"):
                PackageManagerRegistry.select(["npm"], None)

    def test_skip_excludes_managers(self) -> None:
        with patch("shutil.which", side_effect=_which_only("brew", "npm")):
            managers, not_installed = PackageManagerRegistry.select(None, ["npm"])
        assert [m.name for m in managers] == ["brew"]
        assert "npm" not in not_installed

    def test_unknown_name_raises_with_valid_names(self) -> None:
        with pytest.raises(ValueError, match="Unknown package manager: nope.*apt"):
            PackageManagerRegistry.select(["nope"], None)
        with pytest.raises(ValueError, match="Unknown package manager: nope"):
            PackageManagerRegistry.select(None, ["nope"])

    def test_returns_fresh_instances(self) -> None:
        with patch("shutil.which", return_value="/bin/x"):
            first, _ = PackageManagerRegistry.select(["npm"], None)
            second, _ = PackageManagerRegistry.select(["npm"], None)
        assert isinstance(first[0], PackageManager)
        assert first[0] is not second[0]
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_registry.py -q`
Expected: import errors (`names`, `select` do not exist; `__init__` imports removed names).

- [ ] **Step 3: Rewrite `one_updater/package_managers/__init__.py`**

```python
"""Package manager implementations and their registry."""

from .base import PackageManager
from .registry import PackageManagerRegistry

__all__ = ["PackageManager", "PackageManagerRegistry"]
```

- [ ] **Step 4: Rewrite `one_updater/package_managers/registry.py`**

```python
"""Registry of every supported package manager."""

from typing import Optional

from .apt import AptManager
from .base import PackageManager
from .basher import BasherManager
from .bin import BinManager
from .brew import HomebrewManager
from .bun import BunManager
from .cargo import CargoManager
from .dnf import DnfManager
from .flatpak import FlatpakManager
from .gem import GemManager
from .ghcli import GhCliManager
from .go import GoManager
from .helm import HelmManager
from .krew import KubectlKrewManager
from .micro import MicroEditorManager
from .mise import MiseManager
from .npm import NpmManager
from .pacman import PacmanManager
from .pip import PipManager
from .pipx import PipxManager
from .pkgx import PkgxManager
from .rustup import RustupManager
from .snap import SnapManager
from .tldr import TldrManager
from .uv import UvManager
from .vagrant import VagrantPluginManager
from .winget import WingetManager

_MANAGER_CLASSES: list[type[PackageManager]] = [
    AptManager,
    BasherManager,
    BinManager,
    HomebrewManager,
    BunManager,
    CargoManager,
    DnfManager,
    FlatpakManager,
    GemManager,
    GhCliManager,
    GoManager,
    HelmManager,
    KubectlKrewManager,
    MicroEditorManager,
    MiseManager,
    NpmManager,
    PacmanManager,
    PipManager,
    PipxManager,
    PkgxManager,
    RustupManager,
    SnapManager,
    TldrManager,
    UvManager,
    VagrantPluginManager,
    WingetManager,
]

_MANAGERS: dict[str, type[PackageManager]] = {
    cls.name: cls for cls in _MANAGER_CLASSES
}


class PackageManagerRegistry:
    """Lookup, validation and selection of package managers."""

    # A manager supports export when it overrides list_packages.
    EXPORT_SUPPORTED: frozenset[str] = frozenset(
        name
        for name, cls in _MANAGERS.items()
        if cls.list_packages is not PackageManager.list_packages
    )

    @classmethod
    def names(cls) -> list[str]:
        """Return every manager name, sorted."""
        return sorted(_MANAGERS)

    @classmethod
    def get_manager(cls, name: str) -> PackageManager:
        """Return a new instance of the named manager."""
        if name not in _MANAGERS:
            raise ValueError(f"Unknown package manager: {name}")
        return _MANAGERS[name]()

    @classmethod
    def validate_names(cls, names: Optional[list[str]]) -> None:
        """Raise ValueError if any name is not a known manager."""
        for name in names or []:
            if name not in _MANAGERS:
                valid = ", ".join(cls.names())
                raise ValueError(f"Unknown package manager: {name}. Valid: {valid}")

    @classmethod
    def select(
        cls, only: Optional[list[str]], skip: Optional[list[str]]
    ) -> tuple[list[PackageManager], list[str]]:
        """Resolve --only/--skip into (installed managers, not-installed names).

        A manager named in ``only`` that is not installed is an error; without
        ``only``, missing managers are reported back so the UI can list them.
        """
        cls.validate_names(only)
        cls.validate_names(skip)
        selected = only or [name for name in cls.names() if name not in (skip or [])]
        managers: list[PackageManager] = []
        not_installed: list[str] = []
        for name in selected:
            manager = cls.get_manager(name)
            if manager.is_available():
                managers.append(manager)
            elif only:
                raise ValueError(f"{name} is not installed")
            else:
                not_installed.append(name)
        return managers, not_installed
```

- [ ] **Step 5: Run to verify pass**

Run: `uv run pytest tests/test_registry.py tests/test_base.py tests/test_custom_managers.py -q`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
uv run isort --profile black one_updater tests && uv run black one_updater tests
git add one_updater/package_managers tests/test_registry.py
git commit -m "refactor(registry): derive export support and add manager selection

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 6: Split the old export/import tests

The old `tests/test_export_import.py` mixes three things. Lines 1-427 are manager list/install tests (keep, adapt), lines 534-601 are `scan_unmanaged_binaries` tests (keep, move to Task 8's file), everything else tests the removed config-based export/import (rewritten in Task 8).

**Files:**
- Create: `tests/test_managers.py` (from old lines 1-427)
- Create: `tests/_scan_tests_from_old_file.py` (temporary; consumed in Task 8)
- Delete: `tests/test_export_import.py`, `tests/conftest.py`

- [ ] **Step 1: Split with sed**

```bash
sed -n '1,427p' tests/test_export_import.py > tests/test_managers.py
sed -n '534,601p' tests/test_export_import.py > tests/_scan_tests_from_old_file.py
sed -i '' 's/Manager({})/Manager()/g' tests/test_managers.py
```

(macOS `sed -i ''`. On Linux use `sed -i`.)

- [ ] **Step 2: Fix the header of `tests/test_managers.py`**

Replace the top of the file (everything from the module docstring through the end of the `_make_pm` helper, i.e. up to the first `# ---` comment line before `class TestHomebrewMethods`) with:

```python
"""Tests for export/import methods of individual package managers."""

from unittest.mock import patch

from one_updater.package_managers.bin import BinManager
from one_updater.package_managers.brew import HomebrewManager
from one_updater.package_managers.cargo import CargoManager
from one_updater.package_managers.pipx import PipxManager

```

Then run `grep -n "json\.\|yaml\.\|pytest\.\|MagicMock\|_make_pm" tests/test_managers.py`. For every remaining hit, add the matching import (`import json`, `import yaml`, `import pytest`, `from unittest.mock import MagicMock, patch`). Expected: no hits for `_make_pm`.

- [ ] **Step 3: Run the manager tests**

Run: `uv run pytest tests/test_managers.py -q`
Expected: all pass. If a test patches `mgr.run_command` for `install_package` and asserts `assert_called_once_with([...])`, it passes unchanged (the base still has `run_command`).

- [ ] **Step 4: Remove the old files**

```bash
git rm tests/test_export_import.py tests/conftest.py
```

- [ ] **Step 5: Commit**

```bash
uv run isort --profile black one_updater tests && uv run black one_updater tests
git add tests
git commit -m "test: split manager tests out of the export/import test file

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

(`tests/_scan_tests_from_old_file.py` is committed temporarily so Task 8 can consume it; it is deleted there.)

---

### Task 7: Runner and UI

**Files:**
- Create: `one_updater/runner.py`, `one_updater/ui.py`
- Create: `tests/test_runner_ui.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_runner_ui.py`:

```python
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
    write_log(
        [Result("a", True, 1.2, "out a"), Result("b", False, 0.5, "out b")], path
    )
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
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_runner_ui.py -q`
Expected: `ModuleNotFoundError: one_updater.runner`.

- [ ] **Step 3: Create `one_updater/runner.py`**

```python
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
```

- [ ] **Step 4: Create `one_updater/ui.py`**

```python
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
```

- [ ] **Step 5: Run to verify pass**

Run: `uv run pytest tests/test_runner_ui.py -q`
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
uv run isort --profile black one_updater tests && uv run black one_updater tests
git add one_updater/runner.py one_updater/ui.py tests/test_runner_ui.py
git commit -m "feat(ui): add upgrade runner, summary table and run log

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 8: Export/import module

**Files:**
- Create: `one_updater/transfer.py`, `tests/test_transfer.py`
- Delete: `tests/_scan_tests_from_old_file.py` (merged into `tests/test_transfer.py`)

- [ ] **Step 1: Write the failing tests**

Create `tests/test_transfer.py` with the content below, then append the contents of `tests/_scan_tests_from_old_file.py` to the end of it (it holds `class TestScanUnmanagedBinaries`, which already imports nothing beyond `scan_unmanaged_binaries`, now imported at the top of this file). Finally `git rm -f tests/_scan_tests_from_old_file.py`.

```python
"""Tests for export/import (one_updater.transfer)."""

import json
from unittest.mock import MagicMock, patch

import pytest
import yaml

from one_updater.package_managers.registry import PackageManagerRegistry
from one_updater.transfer import (
    PackageImportError,
    export_packages,
    import_packages,
    scan_unmanaged_binaries,
)


def _make_pm(
    available: bool,
    packages: list[str] | None,
    failed_packages: set[str] | None = None,
) -> MagicMock:
    """Return a mock PackageManager with configured behaviour."""
    pm = MagicMock()
    pm.is_available.return_value = available
    pm.list_packages.return_value = packages
    pm.list_managed_binaries.return_value = []
    pm.is_package_installed.side_effect = lambda name: name in (packages or [])
    if failed_packages:
        pm.install_package.side_effect = lambda name: name not in failed_packages
    else:
        pm.install_package.return_value = True
    return pm


def _patch_registry(pm: MagicMock):
    """Patch the registry so every manager lookup returns ``pm``."""
    return patch.object(PackageManagerRegistry, "get_manager", return_value=pm)


class TestExportPackages:
    """export_packages writes a flat manager -> packages map."""

    def test_stdout_yaml_is_clean(self, capsys) -> None:
        with _patch_registry(_make_pm(True, ["git", "vim"])):
            export_packages(["brew"], None, "yaml")
        captured = capsys.readouterr()
        assert yaml.safe_load(captured.out) == {"brew": ["git", "vim"]}
        assert "brew" in captured.err  # progress goes to stderr

    def test_file_json(self, tmp_path) -> None:
        out = tmp_path / "packages.json"
        with _patch_registry(_make_pm(True, ["ripgrep"])):
            export_packages(["cargo"], str(out), "json")
        assert json.loads(out.read_text(encoding="utf-8")) == {"cargo": ["ripgrep"]}

    def test_file_yaml(self, tmp_path) -> None:
        out = tmp_path / "packages.yaml"
        with _patch_registry(_make_pm(True, ["ruff", "black"])):
            export_packages(["pipx"], str(out), "yaml")
        assert yaml.safe_load(out.read_text(encoding="utf-8")) == {
            "pipx": ["black", "ruff"]
        }

    def test_scoped_export_touches_only_the_requested_manager(self, capsys) -> None:
        """Regression: export -m go must not include other managers or unmanaged tools."""
        seen: list[str] = []

        def get_manager(name: str) -> MagicMock:
            seen.append(name)
            return _make_pm(True, ["example.com/tool"])

        with (
            patch.object(PackageManagerRegistry, "get_manager", side_effect=get_manager),
            patch("one_updater.transfer.scan_unmanaged_binaries") as scan,
        ):
            export_packages(["go"], None, "yaml")
        assert seen == ["go"]
        scan.assert_not_called()
        assert yaml.safe_load(capsys.readouterr().out) == {
            "go": ["example.com/tool"]
        }

    def test_default_skips_uninstalled_managers_silently(self, capsys) -> None:
        with _patch_registry(_make_pm(False, None)):
            export_packages(None, None, "yaml")
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "No packages found" in captured.err

    def test_named_manager_not_installed_raises(self) -> None:
        with _patch_registry(_make_pm(False, None)):
            with pytest.raises(ValueError, match="brew is not installed"):
                export_packages(["brew"], None, "yaml")

    def test_unknown_manager_raises(self) -> None:
        with pytest.raises(ValueError, match="Unknown package manager: nope"):
            export_packages(["nope"], None, "yaml")

    def test_manager_without_export_support_raises(self) -> None:
        with pytest.raises(ValueError, match="tldr does not support export"):
            export_packages(["tldr"], None, "yaml")

    def test_include_unmanaged_adds_key_and_filters_managed_names(
        self, capsys
    ) -> None:
        pm = _make_pm(True, ["git"])
        pm.list_managed_binaries.return_value = ["managed-bin"]
        with (
            _patch_registry(pm),
            patch(
                "one_updater.transfer.scan_unmanaged_binaries",
                return_value=["mystery"],
            ) as scan,
        ):
            export_packages(["brew"], None, "yaml", include_unmanaged=True)
        names = scan.call_args.args[0]
        assert {"git", "managed-bin"} <= names
        assert yaml.safe_load(capsys.readouterr().out) == {
            "brew": ["git"],
            "unmanaged": ["mystery"],
        }

    def test_include_unmanaged_without_findings_adds_no_key(self, capsys) -> None:
        with (
            _patch_registry(_make_pm(True, ["git"])),
            patch("one_updater.transfer.scan_unmanaged_binaries", return_value=[]),
        ):
            export_packages(["brew"], None, "yaml", include_unmanaged=True)
        assert yaml.safe_load(capsys.readouterr().out) == {"brew": ["git"]}


class TestImportPackages:
    """import_packages installs what is missing for detected managers."""

    def _write(self, tmp_path, data: dict, fmt: str = "yaml") -> str:
        """Write an export file and return its path."""
        path = tmp_path / f"packages.{fmt}"
        path.write_text(json.dumps(data) if fmt == "json" else yaml.dump(data))
        return str(path)

    def test_skips_already_installed(self, tmp_path) -> None:
        pm = _make_pm(True, ["git", "vim"])
        with _patch_registry(pm):
            import_packages(self._write(tmp_path, {"brew": ["git", "vim"]}))
        pm.install_package.assert_not_called()

    def test_installs_missing(self, tmp_path) -> None:
        pm = _make_pm(True, ["git"])
        with _patch_registry(pm):
            import_packages(self._write(tmp_path, {"brew": ["git", "ripgrep"]}))
        pm.install_package.assert_called_once_with("ripgrep")

    def test_dry_run_does_not_install(self, tmp_path) -> None:
        pm = _make_pm(True, [])
        with _patch_registry(pm):
            import_packages(
                self._write(tmp_path, {"cargo": ["bat"]}), dry_run=True
            )
        pm.install_package.assert_not_called()

    def test_reads_json(self, tmp_path) -> None:
        pm = _make_pm(True, [])
        with _patch_registry(pm):
            import_packages(self._write(tmp_path, {"cargo": ["bat"]}, "json"))
        pm.install_package.assert_called_once_with("bat")

    def test_unmanaged_key_is_ignored_silently(self, tmp_path, capsys) -> None:
        pm = _make_pm(True, [])
        data = {"brew": ["git"], "unmanaged": ["mystery"]}
        with _patch_registry(pm):
            import_packages(self._write(tmp_path, data))
        assert "unmanaged" not in capsys.readouterr().err
        pm.install_package.assert_called_once_with("git")

    def test_unknown_key_warns(self, tmp_path, capsys) -> None:
        with _patch_registry(_make_pm(True, [])):
            import_packages(self._write(tmp_path, {"tldr": ["x"], "brew": []}))
        assert "tldr" in capsys.readouterr().err

    def test_failed_install_is_counted(self, tmp_path, capsys) -> None:
        pm = _make_pm(True, [], failed_packages={"fd"})
        with _patch_registry(pm):
            import_packages(self._write(tmp_path, {"cargo": ["bat", "fd"]}))
        assert "1 failed" in capsys.readouterr().out

    def test_manager_filter(self, tmp_path) -> None:
        brew, cargo = _make_pm(True, []), _make_pm(True, [])
        with patch.object(
            PackageManagerRegistry,
            "get_manager",
            side_effect=lambda name: {"brew": brew, "cargo": cargo}[name],
        ):
            import_packages(
                self._write(tmp_path, {"brew": ["a"], "cargo": ["b"]}),
                managers=["cargo"],
            )
        brew.install_package.assert_not_called()
        cargo.install_package.assert_called_once_with("b")

    def test_unknown_manager_filter_raises(self, tmp_path) -> None:
        with pytest.raises(ValueError, match="Unknown package manager: nope"):
            import_packages(self._write(tmp_path, {"brew": ["a"]}), managers=["nope"])

    def test_not_installed_manager_is_skipped(self, tmp_path, capsys) -> None:
        pm = _make_pm(False, None)
        with _patch_registry(pm):
            import_packages(self._write(tmp_path, {"brew": ["git"]}))
        pm.install_package.assert_not_called()
        assert "brew not installed" in capsys.readouterr().err

    def test_non_list_value_warns(self, tmp_path, capsys) -> None:
        with _patch_registry(_make_pm(True, [])):
            import_packages(self._write(tmp_path, {"brew": "git"}))
        assert "expected list" in capsys.readouterr().err

    def test_non_string_entries_are_rejected(self, tmp_path, capsys) -> None:
        pm = _make_pm(True, [])
        with _patch_registry(pm):
            import_packages(self._write(tmp_path, {"brew": ["git", 5]}))
        pm.install_package.assert_not_called()
        assert "non-string" in capsys.readouterr().err

    def test_file_not_found_raises(self, tmp_path) -> None:
        with pytest.raises(PackageImportError, match="File not found"):
            import_packages(str(tmp_path / "missing.yaml"))

    def test_invalid_json_raises(self, tmp_path) -> None:
        path = tmp_path / "bad.json"
        path.write_text("{not json")
        with pytest.raises(PackageImportError, match="Invalid JSON"):
            import_packages(str(path))

    def test_non_mapping_top_level_raises(self, tmp_path) -> None:
        path = tmp_path / "list.yaml"
        path.write_text("- a\n- b\n")
        with pytest.raises(PackageImportError, match="must map manager names"):
            import_packages(str(path))
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_transfer.py -q`
Expected: `ModuleNotFoundError: one_updater.transfer`.

- [ ] **Step 3: Create `one_updater/transfer.py`**

```python
"""Export and import installed packages grouped by package manager."""

import contextlib
import json
import os
from typing import Optional

import yaml
from rich.console import Console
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
            if manager.install_package(package):
                summary[name]["installed"] += 1
                table.add_row(name, package, "[green]installed[/green]")
            else:
                summary[name]["failed"] += 1
                table.add_row(name, package, "[red]failed[/red]")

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
```

Note on `contextlib.suppress(OSError)` in `scan_unmanaged_binaries`: carried over unchanged from 1.x (an unreadable bin directory is skipped). It is the one deliberate exception to "no swallowed errors"; leave it, do not widen it.

- [ ] **Step 4: Run to verify pass**

Run: `uv run pytest tests/test_transfer.py -q`
Expected: all pass. If `test_unknown_key_warns` fails because `brew: []` leaves no summary, that is fine; the assertion only reads stderr for `tldr`.

- [ ] **Step 5: Commit**

```bash
git rm -f tests/_scan_tests_from_old_file.py
uv run isort --profile black one_updater tests && uv run black one_updater tests
git add one_updater/transfer.py tests/test_transfer.py
git commit -m "refactor(transfer): move export/import out of cli and scope them

Export errors on unknown/unsupported/uninstalled named managers, sends
progress to stderr, and scans for unmanaged binaries only on request.

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 9: Rewrite the CLI

**Files:**
- Modify (full rewrite): `one_updater/cli.py`, `tests/test_cli.py`
- Delete: `one_updater/configs/all_config.yaml`, `one_updater/configs/default_config.yaml`

- [ ] **Step 1: Write the failing tests**

Replace `tests/test_cli.py` entirely:

```python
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
                    ["export", "-m", "go", "-m", "brew", "-o", "x.json", "-f", "json",
                     "--include-unmanaged"]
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
```

- [ ] **Step 2: Run to verify failure**

Run: `uv run pytest tests/test_cli.py -q`
Expected: failures (old `cli.py` has no `with_default_command`, `main(argv)` signature differs).

- [ ] **Step 3: Rewrite `one_updater/cli.py`**

```python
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
```

Note: `console` is created at import time; rich resolves `sys.stdout` when printing, so pytest's `capsys` captures it.

- [ ] **Step 4: Delete the config files**

```bash
git rm one_updater/configs/all_config.yaml one_updater/configs/default_config.yaml
```

- [ ] **Step 5: Run the whole suite**

Run: `uv run pytest -q`
Expected: all pass (`test_base`, `test_cli`, `test_custom_managers`, `test_managers`, `test_registry`, `test_runner_ui`, `test_transfer`).

- [ ] **Step 6: Run the CI smoke command**

Run: `PYTHONPATH="./one_updater" uv run one_updater/cli.py version`
Expected: `one-updater version <x.y.z>`.

- [ ] **Step 7: Commit**

```bash
uv run isort --profile black one_updater tests && uv run black one_updater tests
git add -A one_updater tests
git commit -m "refactor(cli)!: replace config file with flags and one upgrade command

BREAKING CHANGE: the config file, init, update and list-managers are
removed. Use -o/--only and -x/--skip to select managers; export -m now
returns only the named manager; unmanaged binaries need
--include-unmanaged.

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

(The `!` and `BREAKING CHANGE:` footer are deliberate: semantic-release reads them for the 2.0 bump. The commit that lands on `main` through the PR needs the same marker; if the PR is squash-merged, put it in the squash message.)

---

### Task 10: README

**Files:**
- Modify (full rewrite): `README.md`

- [ ] **Step 1: Replace `README.md` with**

````markdown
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

A run prints a results table and writes the full output of every manager to
`~/.local/state/one-updater/last-run.log`. Output is shown on screen only for
managers that fail. The exit code is non-zero if any manager failed.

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
````

- [ ] **Step 2: Commit**

```bash
git add README.md
git commit -m "docs: rewrite README for 2.0

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"
```

---

### Task 11: Final verification

- [ ] **Step 1: Format and tests (CI parity)**

Run: `uv run black --check . && uv run pytest -xvvv tests/`
Expected: `All done!` from black and every test passing.

- [ ] **Step 2: Type check (not part of CI; report new findings only)**

Run: `uvx ty check one_updater`
Expected: no new errors in `base.py`, `registry.py`, `runner.py`, `ui.py`, `transfer.py`, `cli.py`. Pre-existing errors in untouched code are out of scope. The `# type: ignore[misc]` comments in `tests/test_runner_ui.py` exist only because the test assigns ClassVars on instances.

- [ ] **Step 3: Read-only smoke tests on this machine**

```bash
uv run one-updater list
uv run one-updater export -m cargo -f json
uv run one-updater export -m nope; echo "exit=$?"
uv run one-updater import packages.yaml --dry-run   # only if you have an export file
```
Expected: `list` shows a table with ✓ for brew, bun, helm, rustup (and others you have); the export prints JSON with only a `cargo` key (or `cargo is not installed` error if absent); `nope` prints `Error: Unknown package manager: nope. Valid: ...` and `exit=1`.

- [ ] **Step 4: Mutating smoke test (YOU run this; it changes tools on your machine)**

```bash
uv run one-updater -o npm      # or any one manager you are comfortable upgrading
cat ~/.local/state/one-updater/last-run.log
```
Expected: spinner, then a one-row table, exit code 0, log file with a `=== npm (ok, N.Ns) ===` section. Then run bare `uv run one-updater` once and confirm sudo/brew prompts are visible and answerable (they run with the real terminal).

- [ ] **Step 5: Confirm the branch state**

Run: `git status --short && git log --oneline main..HEAD`
Expected: clean tree (except the untracked/ignored `.serena/` noise) and the commits from Tasks 0-10 plus the earlier spec/chore commits. Do not push or open a PR without asking.

---

## Self-review against the spec

| Spec requirement | Task |
|---|---|
| No config file; flags `-o/-x`; env var for persistent default | Tasks 5, 9 (env var `ONE_UPDATER_SKIP` was listed as optional in the conversation; **not implemented**, YAGNI until asked) |
| `upgrade` default verb, `list`, `export`, `import`, `version`; `init`/`update` removed | Task 9 |
| `shutil.which` detection, "skipped" for missing, error when named | Tasks 1, 5 |
| `-o` and `-x` mutually exclusive; unknown names error with valid list | Tasks 5, 9 |
| Failure does not stop the run; non-zero exit | Tasks 7, 9 |
| Declarative managers, `upgrade()` override only when needed | Tasks 1-3 |
| npm double-run fixed (single `npm update -g`) | Task 2 step 10 |
| Live line + summary table + one log file, output only for failures, `-v` streams | Tasks 7, 9 |
| Flat export, `export -m go` scoped, `--include-unmanaged`, `unmanaged` key ignored on import | Task 8 |
| Import skips undetected managers | Task 8 |
| New managers mise, rustup, winget, bun, helm | Task 4 |
| Parametrized detection + argv test, `-o/-x`, exit code, scoped export, import skip | Tasks 5, 8, 9 |
| `test_export_import.py` rewritten | Tasks 6, 8 |
| 2.0 breaking commit, README migration notes | Tasks 9, 10 |

**Not in this plan:** the `ONE_UPDATER_SKIP` env var (the conversation floated it; it is a one-line addition in `PackageManagerRegistry.select` if you want it) and the black/isort to ruff migration (separate `chore:` commit per your Python rules).

**Unverified:** `mise upgrade` and the `winget upgrade --all ...` flags (neither tool is installed here); Windows/winget behavior as a whole; Linux package managers (apt, dnf, pacman, snap, flatpak) were converted from the old config defaults but not run on Linux.
