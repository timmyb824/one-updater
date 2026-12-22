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
