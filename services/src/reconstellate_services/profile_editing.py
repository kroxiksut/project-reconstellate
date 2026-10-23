"""Non-destructive point editing with explicit undo/redo and manual provenance."""

from __future__ import annotations

from dataclasses import dataclass, replace

from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_lifecycle import (
    ManualEditHistory,
    ManualEditOperation,
    ManualEditOperationKind,
)
from reconstellate_core.provenance import Parameter, Provenance

from reconstellate_services.repositories import ProfileRepository


@dataclass(frozen=True, slots=True)
class EditedProfileResult:
    profile: Profile2D
    provenance: Provenance
    history: ManualEditHistory


class ProfileEditSession:
    """In-memory command history for one profile; it never mutates the source profile."""

    def __init__(self, original: Profile2D, parent_entity_id: EntityId | None = None) -> None:
        self._original = original
        self._parent_entity_id = original.id if parent_entity_id is None else parent_entity_id
        self._current_points = original.geometry.points
        self._undo_snapshots: list[tuple[Point2D, ...]] = []
        self._redo_snapshots: list[tuple[Point2D, ...]] = []
        self._operations: list[ManualEditOperation] = []
        self._redo_operations: list[ManualEditOperation] = []
        self.history_id = EntityId.new()

    @property
    def current_points(self) -> tuple[Point2D, ...]:
        return self._current_points

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_snapshots)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo_snapshots)

    def replace_point(self, index: int, point: Point2D) -> None:
        points = list(self._current_points)
        before = points[index]
        points[index] = point
        self._apply(
            tuple(points),
            ManualEditOperation(1, ManualEditOperationKind.REPLACE_POINT, index, before, point),
        )

    def insert_point(self, index: int, point: Point2D) -> None:
        points = list(self._current_points)
        points.insert(index, point)
        self._apply(
            tuple(points),
            ManualEditOperation(1, ManualEditOperationKind.INSERT_POINT, index, None, point),
        )

    def remove_point(self, index: int) -> None:
        if len(self._current_points) <= 2:
            raise ValueError("A profile curve requires at least two points")
        points = list(self._current_points)
        before = points[index]
        del points[index]
        self._apply(
            tuple(points),
            ManualEditOperation(1, ManualEditOperationKind.REMOVE_POINT, index, before, None),
        )

    def undo(self) -> None:
        if not self._undo_snapshots:
            raise ValueError("No profile edit is available to undo")
        self._redo_snapshots.append(self._current_points)
        self._current_points = self._undo_snapshots.pop()
        self._redo_operations.append(self._operations.pop())

    def redo(self) -> None:
        if not self._redo_snapshots:
            raise ValueError("No profile edit is available to redo")
        self._undo_snapshots.append(self._current_points)
        self._current_points = self._redo_snapshots.pop()
        self._operations.append(self._redo_operations.pop())

    def commit(self) -> EditedProfileResult:
        if not self._operations:
            raise ValueError("Profile edit commit requires at least one active operation")
        edited_profile = Profile2D(
            id=EntityId.new(),
            geometry=Curve2D(points=self._current_points, closed=self._original.geometry.closed),
            unit=self._original.unit,
            coordinate_frame_id=self._original.coordinate_frame_id,
        )
        provenance = Provenance(
            method_id="manual-profile-edit",
            implementation_id="baseline-a-profile-editor",
            implementation_version="v1",
            parent_ids=(self._parent_entity_id,),
            parameters=(Parameter("command_count", len(self._operations)),),
            manual_history_id=self.history_id,
        )
        history = ManualEditHistory(
            id=self.history_id,
            parent_entity_id=self._parent_entity_id,
            operations=tuple(
                replace(operation, sequence=index)
                for index, operation in enumerate(self._operations, start=1)
            ),
            provenance=Provenance(
                method_id="manual-profile-edit-history",
                implementation_id="baseline-a-profile-editor",
                implementation_version="v1",
                parent_ids=(self._parent_entity_id,),
            ),
        )
        return EditedProfileResult(profile=edited_profile, provenance=provenance, history=history)

    def _apply(self, points: tuple[Point2D, ...], operation: ManualEditOperation) -> None:
        self._undo_snapshots.append(self._current_points)
        self._current_points = points
        self._redo_snapshots.clear()
        self._operations.append(operation)
        self._redo_operations.clear()


class ProfileEditingService:
    def begin(
        self, profile: Profile2D, parent_entity_id: EntityId | None = None
    ) -> ProfileEditSession:
        return ProfileEditSession(profile, parent_entity_id)

    def commit_and_save(
        self, session: ProfileEditSession, repository: ProfileRepository
    ) -> EditedProfileResult:
        result = session.commit()
        repository.save(result.profile)
        return result
