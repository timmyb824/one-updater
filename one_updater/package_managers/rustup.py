"""rustup package manager implementation."""

from .base import PackageManager


class RustupManager(PackageManager):
    """Manager for Rust toolchains installed with rustup."""

    name = "rustup"
    binary = "rustup"
    upgrade_commands = [["rustup", "update"]]
