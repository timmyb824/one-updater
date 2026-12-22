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
    pm.output = []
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
            patch.object(
                PackageManagerRegistry, "get_manager", side_effect=get_manager
            ),
            patch("one_updater.transfer.scan_unmanaged_binaries") as scan,
        ):
            export_packages(["go"], None, "yaml")
        assert seen == ["go"]
        scan.assert_not_called()
        assert yaml.safe_load(capsys.readouterr().out) == {"go": ["example.com/tool"]}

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

    def test_include_unmanaged_adds_key_and_filters_managed_names(self, capsys) -> None:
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
            import_packages(self._write(tmp_path, {"cargo": ["bat"]}), dry_run=True)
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

    def test_failed_install_shows_captured_output(self, tmp_path, capsys) -> None:
        """Regression: a failed install must explain itself."""
        pm = _make_pm(True, [])
        pm.install_package.side_effect = lambda name: pm.output.append("boom") or False
        with _patch_registry(pm):
            import_packages(self._write(tmp_path, {"pip": ["x"]}))
        assert "boom" in capsys.readouterr().err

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

    def test_flag_like_names_are_rejected(self, tmp_path, capsys) -> None:
        """A name starting with '-' must never reach the package manager."""
        pm = _make_pm(True, [])
        with _patch_registry(pm):
            import_packages(self._write(tmp_path, {"pip": ["ok", "--index-url=x"]}))
        pm.install_package.assert_not_called()
        assert "look like flags" in capsys.readouterr().err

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


# ---------------------------------------------------------------------------
# scan_unmanaged_binaries
# ---------------------------------------------------------------------------


class TestScanUnmanagedBinaries:
    """Unit tests for the scan_unmanaged_binaries helper."""

    def test_nonexistent_dir_returns_empty(self) -> None:
        """Returns an empty list when the scan directory does not exist."""
        result = scan_unmanaged_binaries(
            set(), scan_dirs=["/nonexistent/__test_path__"]
        )
        assert result == []

    def test_executable_file_included(self, tmp_path) -> None:
        """An executable file not in managed_names appears in the result."""
        (tmp_path / "mytool").write_text("#!/bin/sh")
        (tmp_path / "mytool").chmod(0o755)
        result = scan_unmanaged_binaries(set(), scan_dirs=[str(tmp_path)])
        assert "mytool" in result

    def test_non_executable_file_excluded(self, tmp_path) -> None:
        """A non-executable regular file is not included."""
        (tmp_path / "readme.txt").write_text("docs")
        (tmp_path / "readme.txt").chmod(0o644)
        result = scan_unmanaged_binaries(set(), scan_dirs=[str(tmp_path)])
        assert "readme.txt" not in result

    def test_directory_entries_excluded(self, tmp_path) -> None:
        """Subdirectories are not included even if they are executable."""
        subdir = tmp_path / "subdir"
        subdir.mkdir(mode=0o755)
        result = scan_unmanaged_binaries(set(), scan_dirs=[str(tmp_path)])
        assert "subdir" not in result

    def test_managed_name_filtered_out(self, tmp_path) -> None:
        """Binaries whose names are in managed_names are excluded."""
        for name in ("gah", "neomd", "git"):
            exe = tmp_path / name
            exe.write_text("#!/bin/sh")
            exe.chmod(0o755)
        result = scan_unmanaged_binaries({"git"}, scan_dirs=[str(tmp_path)])
        assert "git" not in result
        assert "gah" in result
        assert "neomd" in result

    def test_results_are_sorted(self, tmp_path) -> None:
        """Results are returned in sorted alphabetical order."""
        for name in ("zzz", "aaa", "mmm"):
            exe = tmp_path / name
            exe.write_text("#!/bin/sh")
            exe.chmod(0o755)
        result = scan_unmanaged_binaries(set(), scan_dirs=[str(tmp_path)])
        assert result == sorted(result)

    def test_multiple_dirs_combined(self, tmp_path) -> None:
        """Binaries from multiple scan directories are merged and deduplicated."""
        dir_a = tmp_path / "a"
        dir_b = tmp_path / "b"
        dir_a.mkdir()
        dir_b.mkdir()
        for name, d in (("tool1", dir_a), ("tool2", dir_b), ("tool1", dir_b)):
            exe = d / name
            exe.write_text("#!/bin/sh")
            exe.chmod(0o755)
        result = scan_unmanaged_binaries(set(), scan_dirs=[str(dir_a), str(dir_b)])
        assert result == ["tool1", "tool2"]
