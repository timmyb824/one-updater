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
    "bin": [["bin", "update", "--yes", "--continue-on-error"]],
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
