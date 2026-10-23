"""Shell-owned selection state with project and origin validation."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from reconstellate_core.identifiers import EntityId


class SelectionKind(StrEnum):
    SOURCE = "source"
    PAGE = "page"
    REGION = "region"
    AXIS = "axis"
    CALIBRATION = "calibration"
    CANDIDATE = "candidate"
    PROFILE = "profile"
    ASSEMBLY = "assembly"
    HYPOTHESIS = "hypothesis"
    COLLECTION = "collection"
    RUN = "run"


@dataclass(frozen=True, slots=True)
class SelectionContext:
    project_id: EntityId
    kind: SelectionKind
    entity_ids: tuple[EntityId, ...]
    primary_id: EntityId
    origin: str

    def __post_init__(self) -> None:
        if not self.entity_ids or self.primary_id not in self.entity_ids:
            raise ValueError("Selection requires a primary id among selected entities")
        if self.entity_ids != tuple(dict.fromkeys(self.entity_ids)):
            raise ValueError("Selection entity ids must be unique and ordered")
        if not self.origin.strip():
            raise ValueError("Selection origin must not be empty")


SelectionListener = Callable[[SelectionContext | None], None]


class SelectionStore:
    def __init__(self) -> None:
        self._active_project_id: EntityId | None = None
        self._current: SelectionContext | None = None
        self._listeners: list[SelectionListener] = []

    @property
    def current(self) -> SelectionContext | None:
        return self._current

    @property
    def listener_count(self) -> int:
        """Expose subscription ownership for lifecycle diagnostics and tests."""

        return len(self._listeners)

    def bind_project(self, project_id: EntityId | None) -> None:
        if project_id == self._active_project_id:
            return
        self._active_project_id = project_id
        self.clear()

    def subscribe(self, listener: SelectionListener) -> Callable[[], None]:
        self._listeners.append(listener)

        def unsubscribe() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return unsubscribe

    def select(self, context: SelectionContext) -> bool:
        if context.project_id != self._active_project_id:
            raise ValueError("Selection belongs to another project session")
        if context == self._current:
            return False
        self._current = context
        self._publish()
        return True

    def reveal(
        self,
        kind: SelectionKind,
        entity_id: EntityId,
        *,
        origin: str,
    ) -> SelectionContext:
        if self._active_project_id is None:
            raise RuntimeError("Cannot reveal an entity without an open project")
        context = SelectionContext(
            self._active_project_id,
            kind,
            (entity_id,),
            entity_id,
            origin,
        )
        self.select(context)
        return context

    def restore(self, context: SelectionContext | None) -> bool:
        if context is None:
            return self.clear()
        return self.select(context)

    def clear(self) -> bool:
        if self._current is None:
            return False
        self._current = None
        self._publish()
        return True

    def _publish(self) -> None:
        for listener in tuple(self._listeners):
            listener(self._current)
