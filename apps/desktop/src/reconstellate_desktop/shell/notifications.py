"""Unified non-domain notification policy for the desktop shell."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from uuid import uuid4

from reconstellate_desktop.localization import tr
from reconstellate_desktop.shell.errors import DesktopErrorCode, map_desktop_error


class NotificationSurface(StrEnum):
    STATUS = "status"
    OPERATIONS = "operations"
    MODAL = "modal"


@dataclass(frozen=True, slots=True)
class ErrorNotification:
    title: str
    message: str
    recovery: str
    technical_details: str
    affected_entity: str | None
    surface: NotificationSurface
    diagnostic_id: str | None = None


class ErrorPresenter:
    def __init__(self, diagnostic_id_factory: Callable[[], str] | None = None) -> None:
        self._diagnostic_id_factory = diagnostic_id_factory or (lambda: uuid4().hex[:12])

    def present(
        self, title: str, error: Exception, *, affected_entity: str | None = None
    ) -> ErrorNotification:
        mapped = map_desktop_error(error)
        unexpected = mapped.code is DesktopErrorCode.UNEXPECTED
        diagnostic_id = self._diagnostic_id_factory() if unexpected else None
        details = mapped.technical_details
        if diagnostic_id is not None:
            details = tr(
                "shell.notifications.diagnostic_id_value0_value1",
                value0=diagnostic_id,
                value1=details,
            )
        return ErrorNotification(
            title=tr("shell.notifications.value0_value1", value0=title, value1=mapped.title),
            message=mapped.message,
            recovery=mapped.recovery,
            technical_details=details,
            affected_entity=affected_entity,
            surface=NotificationSurface.MODAL if unexpected else NotificationSurface.OPERATIONS,
            diagnostic_id=diagnostic_id,
        )
