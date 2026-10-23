"""Generic non-destructive geometry alignment previews and context adapters."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

from reconstellate_core.alignment import (
    AlignmentCommand,
    AlignmentConstraintCheck,
    AlignmentContextKind,
    AlignmentContextProjection,
    AlignmentDiagnostic,
    AlignmentPreview,
    AlignmentPrimitive3D,
    AlignmentPrimitiveKind,
    AppliedAlignment,
    CameraAlignmentCommand,
    CameraAlignmentResult,
    ConstraintCheckStatus,
    DiagnosticSeverity,
)
from reconstellate_core.geometry3d import Point3D, Transform3D
from reconstellate_core.geometry3d_ops import (
    RotationMatrix3D,
    angle_between,
    apply_rotation,
    apply_transform,
    cross,
    matrix_multiply,
    matrix_transpose,
    norm,
    normalize,
    quaternion_between,
    quaternion_from_rotation_matrix,
    rotation_matrix_from_quaternion,
    scale,
    subtract,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Provenance


class AlignmentService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def primitive_from_three_points(
        self,
        primitive_id: EntityId,
        coordinate_frame_id: EntityId,
        points: tuple[Point3D, Point3D, Point3D],
        evidence_ids: tuple[EntityId, ...],
    ) -> AlignmentPrimitive3D:
        first, second, third = points
        first_axis = normalize(subtract(second, first))
        normal = normalize(cross(subtract(second, first), subtract(third, first)))
        second_axis = normalize(cross(normal, first_axis))
        return AlignmentPrimitive3D(
            primitive_id,
            AlignmentPrimitiveKind.COORDINATE_FRAME,
            coordinate_frame_id,
            first,
            first_axis,
            second_axis,
            None,
            tuple(sorted(evidence_ids, key=str)),
        )

    def preview(self, command: AlignmentCommand) -> AlignmentPreview:
        source, target = command.source, command.target
        diagnostics: list[AlignmentDiagnostic] = []
        alternatives: list[Transform3D] = []
        if source.kind is AlignmentPrimitiveKind.POINT:
            if target.kind is not AlignmentPrimitiveKind.POINT:
                raise ValueError("Point alignment requires point target")
            rotation = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        elif source.kind in {
            AlignmentPrimitiveKind.PRINCIPAL_FRAME_BOUNDS,
            AlignmentPrimitiveKind.COORDINATE_FRAME,
        }:
            if target.kind not in {
                AlignmentPrimitiveKind.PRINCIPAL_FRAME_BOUNDS,
                AlignmentPrimitiveKind.COORDINATE_FRAME,
            }:
                raise ValueError("Frame alignment requires frame target")
            rotation = _frame_rotation(source, target)
        elif source.kind is AlignmentPrimitiveKind.CIRCLE and target.kind in {
            AlignmentPrimitiveKind.PRINCIPAL_FRAME_BOUNDS,
            AlignmentPrimitiveKind.COORDINATE_FRAME,
        }:
            assert source.primary_direction is not None
            assert target.primary_direction is not None
            assert target.secondary_direction is not None
            target_normal = normalize(cross(target.primary_direction, target.secondary_direction))
            quaternion = quaternion_between(source.primary_direction, target_normal)
            rotation = rotation_matrix_from_quaternion(quaternion)
            diagnostics.append(
                AlignmentDiagnostic(
                    "circle_twist_unconstrained",
                    DiagnosticSeverity.WARNING,
                    "Circle center/normal alignment leaves rotation around the normal "
                    "unconstrained.",
                )
            )
        else:
            if source.primary_direction is None or target.primary_direction is None:
                raise ValueError("Directional alignment requires source and target directions")
            quaternion = quaternion_between(source.primary_direction, target.primary_direction)
            rotation = rotation_matrix_from_quaternion(quaternion)
            if source.kind is AlignmentPrimitiveKind.LINE_AXIS:
                alternative_rotation = rotation_matrix_from_quaternion(
                    quaternion_between(
                        scale(source.primary_direction, -1.0), target.primary_direction
                    )
                )
                alternatives.append(
                    _make_transform(self._id_factory(), source, target, alternative_rotation)
                )
                diagnostics.append(
                    AlignmentDiagnostic(
                        "axis_direction_ambiguous",
                        DiagnosticSeverity.WARNING,
                        "An undirected axis admits the opposite source direction.",
                    )
                )
        transform = _make_transform(self._id_factory(), source, target, rotation)
        checks = _checks(source, target, transform)
        now = self._clock()
        provenance = Provenance(
            method_id="mesh.alignment.preview",
            implementation_id="reconstellate-alignment",
            implementation_version="1.0",
            parent_ids=(command.id,),
            created_at=now,
        )
        return AlignmentPreview(
            id=self._id_factory(),
            command_id=command.id,
            transform=transform,
            checks=tuple(sorted(checks, key=lambda item: item.name)),
            diagnostics=tuple(sorted(diagnostics, key=lambda item: item.code)),
            alternatives=tuple(alternatives),
            provenance=provenance,
            created_at=now,
        )

    def apply(self, preview: AlignmentPreview, actor_history_id: EntityId) -> AppliedAlignment:
        if any(item.severity is DiagnosticSeverity.ERROR for item in preview.diagnostics):
            raise ValueError("Alignment preview with error diagnostics cannot be applied")
        now = self._clock()
        transform = Transform3D(
            self._id_factory(),
            preview.transform.source_frame_id,
            preview.transform.target_frame_id,
            preview.transform.translation,
            preview.transform.rotation,
        )
        provenance = Provenance(
            method_id="mesh.alignment.apply",
            implementation_id="reconstellate-alignment",
            implementation_version="1.0",
            parent_ids=(preview.id,),
            created_at=now,
            manual_history_id=actor_history_id,
        )
        return AppliedAlignment(
            self._id_factory(),
            preview.id,
            transform,
            provenance,
            now,
        )

    def adapt_context(
        self,
        preview: AlignmentPreview,
        context_kind: AlignmentContextKind,
        context_parent_id: EntityId,
    ) -> AlignmentContextProjection:
        provenance = Provenance(
            method_id=f"mesh.alignment.context.{context_kind.value}",
            implementation_id="reconstellate-alignment",
            implementation_version="1.0",
            parent_ids=(preview.id, context_parent_id),
            created_at=self._clock(),
        )
        return AlignmentContextProjection(
            self._id_factory(),
            preview.id,
            context_kind,
            context_parent_id,
            preview.transform,
            provenance,
        )

    @staticmethod
    def align_camera(command: CameraAlignmentCommand) -> CameraAlignmentResult:
        return CameraAlignmentResult(
            command.id,
            command.viewport_id,
            command.view_direction,
            command.up_direction,
        )


def _frame_rotation(source: AlignmentPrimitive3D, target: AlignmentPrimitive3D) -> RotationMatrix3D:
    assert source.primary_direction is not None and source.secondary_direction is not None
    assert target.primary_direction is not None and target.secondary_direction is not None
    source_third = normalize(cross(source.primary_direction, source.secondary_direction))
    target_third = normalize(cross(target.primary_direction, target.secondary_direction))
    source_basis = _basis(source.primary_direction, source.secondary_direction, source_third)
    target_basis = _basis(target.primary_direction, target.secondary_direction, target_third)
    return matrix_multiply(target_basis, matrix_transpose(source_basis))


def _basis(first: Point3D, second: Point3D, third: Point3D) -> RotationMatrix3D:
    return (
        (first.x, second.x, third.x),
        (first.y, second.y, third.y),
        (first.z, second.z, third.z),
    )


def _make_transform(
    transform_id: EntityId,
    source: AlignmentPrimitive3D,
    target: AlignmentPrimitive3D,
    rotation: RotationMatrix3D,
) -> Transform3D:
    rotated_anchor = apply_rotation(rotation, source.anchor)
    translation = subtract(target.anchor, rotated_anchor)
    return Transform3D(
        transform_id,
        source.coordinate_frame_id,
        target.coordinate_frame_id,
        translation,
        quaternion_from_rotation_matrix(rotation),
    )


def _checks(
    source: AlignmentPrimitive3D,
    target: AlignmentPrimitive3D,
    transform: Transform3D,
) -> list[AlignmentConstraintCheck]:
    anchor_residual = norm(subtract(apply_transform(transform, source.anchor), target.anchor))
    checks = [
        AlignmentConstraintCheck(
            "anchor",
            ConstraintCheckStatus.SATISFIED
            if anchor_residual <= 1e-9
            else ConstraintCheckStatus.VIOLATED,
            anchor_residual,
            1e-9,
        )
    ]
    target_primary = target.primary_direction
    if (
        source.kind is AlignmentPrimitiveKind.CIRCLE
        and target.kind
        in {
            AlignmentPrimitiveKind.COORDINATE_FRAME,
            AlignmentPrimitiveKind.PRINCIPAL_FRAME_BOUNDS,
        }
        and target.primary_direction is not None
        and target.secondary_direction is not None
    ):
        target_primary = normalize(cross(target.primary_direction, target.secondary_direction))
    if source.primary_direction is not None and target_primary is not None:
        rotated = apply_rotation(
            rotation_matrix_from_quaternion(transform.rotation), source.primary_direction
        )
        angular_residual = angle_between(rotated, target_primary)
        checks.append(
            AlignmentConstraintCheck(
                "primary_direction",
                ConstraintCheckStatus.SATISFIED
                if angular_residual <= 1e-9
                else ConstraintCheckStatus.VIOLATED,
                angular_residual,
                1e-9,
            )
        )
    if source.secondary_direction is not None and target.secondary_direction is not None:
        rotated = apply_rotation(
            rotation_matrix_from_quaternion(transform.rotation), source.secondary_direction
        )
        angular_residual = angle_between(rotated, target.secondary_direction)
        checks.append(
            AlignmentConstraintCheck(
                "secondary_direction",
                ConstraintCheckStatus.SATISFIED
                if angular_residual <= 1e-9
                else ConstraintCheckStatus.VIOLATED,
                angular_residual,
                1e-9,
            )
        )
    return checks
