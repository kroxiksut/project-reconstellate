"""Desktop shell orchestration contracts."""

from reconstellate_desktop.shell.config import WINDOW_SIZE, WINDOW_TITLE
from reconstellate_desktop.shell.project_session import ProjectSession, ProjectSessionFactory
from reconstellate_desktop.shell.selection import SelectionContext, SelectionStore
from reconstellate_desktop.shell.workspaces import WorkspaceDescriptor, WorkspaceRegistry

__all__ = [
    "ProjectSession",
    "ProjectSessionFactory",
    "SelectionContext",
    "SelectionStore",
    "WINDOW_SIZE",
    "WINDOW_TITLE",
    "WorkspaceDescriptor",
    "WorkspaceRegistry",
]
