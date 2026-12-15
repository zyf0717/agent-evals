"""Harbor adapter for the locked Codex agent from Scale's tooling directory."""

from locked_codex import LockedCodex

from .recovery_agents import UbuntuArchiveMixin


class ArchiveCodex(UbuntuArchiveMixin, LockedCodex):
    pass
