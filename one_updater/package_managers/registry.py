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

_MANAGERS: dict[str, type[PackageManager]] = {cls.name: cls for cls in _MANAGER_CLASSES}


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
