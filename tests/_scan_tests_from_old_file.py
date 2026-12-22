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
