"""pkgx package manager implementation."""

from .base import PackageManager


class PkgxManager(PackageManager):
    """Manager for pkgx packages."""

    name = "pkgx"
    binary = "pkgx"
    upgrade_commands = [["pkgx", "mash", "pkgx/cache", "upgrade"]]
