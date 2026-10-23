"""Application workflow and dependency-free surface-of-revolution baseline."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from math import cos, hypot, pi, sin
from typing import Protocol

from reconstellate_core.geometry2d import (
    Axis2D,
    CurveLoop2D,
    Point2D,
    ProfileContour2D,
    ProfileExtent,
)
from reconstellate_core.geometry3d import Point3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.mesh_workspace import MeshGeometry, bounds_for_points
from reconstellate_core.profile_lifecycle import ObservedProfileV2
from reconstellate_core.profile_matching import ReferenceSearchContext
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty
from reconstellate_core.reconstruction import (
    ConfirmedReconstruction,
    GeneratedGeometryReference,
    ReconstructionCapabilityReport,
    ReconstructionConstraintCheck,
    ReconstructionConstraintStatus,
    ReconstructionHypothesis,
    ReconstructionHypothesisStatus,
    ReconstructionInputSnapshot,
    ReconstructionMethodKind,
    ReconstructionMethodSpec,
    ReconstructionMetric,
    ReconstructionPreview,
    ReconstructionPreviewStatus,
    ReconstructionSetup,
)
from reconstellate_core.units import LengthUnit

SURFACE_OF_REVOLUTION_V1 = ReconstructionMethodSpec(
    "surface-of-revolution",
    "1.0",
    ReconstructionMethodKind.SURFACE_OF_REVOLUTION,
    True,
    True,
    ("closed_material_section",),
    tuple(sorted(("derived_triangle_mesh", "explicit_axis", "transient_preview"))),
)


class ReconstructionBackend(Protocol):
    backend_id: str
    backend_version: str
    method: ReconstructionMethodSpec

    def generate(self, setup: ReconstructionSetup) -> MeshGeometry: ...


class SurfaceOfRevolutionBackend:
    backend_id = "reconstellate-surface-of-revolution"
    backend_version = "1.0"
    method = SURFACE_OF_REVOLUTION_V1

    def generate(self, setup: ReconstructionSetup) -> MeshGeometry:
        if not isinstance(setup.contour.geometry, CurveLoop2D):
            raise ValueError("Surface of revolution requires a closed material-section loop")
        local = _profile_coordinates(setup.contour.geometry.points, setup.axis)
        sides = {1 if radius > 1e-9 else -1 for _, radius in local if abs(radius) > 1e-9}
        if len(sides) != 1:
            raise ValueError("Surface-of-revolution contour must stay on one side of the axis")
        vertices = tuple(
            Point3D(
                abs(radius) * cos(2.0 * pi * step / setup.radial_samples),
                abs(radius) * sin(2.0 * pi * step / setup.radial_samples),
                axial,
            )
            for axial, radius in local
            for step in range(setup.radial_samples)
        )
        triangles: list[tuple[int, int, int]] = []
        point_count = len(local)
        for point_index in range(point_count):
            next_point = (point_index + 1) % point_count
            for step in range(setup.radial_samples):
                next_step = (step + 1) % setup.radial_samples
                first = point_index * setup.radial_samples + step
                second = next_point * setup.radial_samples + step
                third = next_point * setup.radial_samples + next_step
                fourth = point_index * setup.radial_samples + next_step
                triangles.extend(((first, second, third), (first, third, fourth)))
        return MeshGeometry(vertices, tuple(triangles), bounds_for_points(vertices))


class ReconstructionService:
    def __init__(
        self,
        backend: ReconstructionBackend | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._backend = backend or SurfaceOfRevolutionBackend()
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create_setup(
        self,
        accepted_profile: ObservedProfileV2,
        profile_revision_id: EntityId,
        acceptance_revision_id: EntityId,
        contour: ProfileContour2D,
        axis_id: EntityId,
        axis_revision_id: EntityId,
        axis: Axis2D,
        *,
        radial_samples: int = 64,
        parameters: tuple[Parameter, ...] = (),
        search_context: ReferenceSearchContext | None = None,
        analogue_reference_ids: tuple[EntityId, ...] = (),
    ) -> ReconstructionSetup:
        return ReconstructionSetup(
            accepted_profile.id,
            profile_revision_id,
            accepted_profile.profile.id,
            accepted_profile.profile.geometry,
            acceptance_revision_id,
            contour,
            axis_id,
            axis_revision_id,
            axis,
            accepted_profile.profile.coordinate_frame_id,
            accepted_profile.profile.unit,
            self._backend.method,
            radial_samples,
            tuple(sorted(parameters, key=lambda item: item.name)),
            search_context,
            tuple(sorted(set(analogue_reference_ids), key=str)),
        )

    def preflight(self, setup: ReconstructionSetup) -> ReconstructionCapabilityReport:
        physical = setup.length_unit not in {LengthUnit.PIXEL, LengthUnit.UNITLESS}
        closed = setup.contour.extent is ProfileExtent.COMPLETE_MATERIAL_SECTION and isinstance(
            setup.contour.geometry, CurveLoop2D
        )
        geometry_matches = _contour_matches_profile(setup)
        one_side = _one_axis_side(setup)
        no_mouth_cap = not _has_axis_to_rim_mouth_cap(setup)
        checks = (
            _check(
                "accepted_geometry",
                setup.acceptance_revision_id != setup.accepted_profile_id,
                "An explicit acceptance revision is present",
            ),
            _check(
                "axis_revision",
                setup.axis_revision_id != setup.axis_id,
                "An explicit axis revision is present",
            ),
            _check(
                "closed_material_section",
                closed,
                "Input is a complete closed material-section loop",
            ),
            _check(
                "no_axis_to_rim_mouth_cap",
                no_mouth_cap,
                "The contour has no synthetic axis-to-rim mouth cap",
            ),
            _check(
                "one_axis_side", one_side, "The material contour remains on one side of the axis"
            ),
            _check("physical_scale", physical, "Input uses a physical length unit"),
            _check(
                "profile_geometry_match",
                geometry_matches,
                "Contour points match the accepted profile geometry",
            ),
            _check(
                "supported_topology",
                "closed_material_section" in setup.method.supported_topologies,
                "The selected method supports the input topology",
            ),
        )
        return ReconstructionCapabilityReport(
            setup.method, tuple(sorted(checks, key=lambda x: x.code))
        )

    def preview(self, setup: ReconstructionSetup) -> ReconstructionPreview:
        now = self._clock()
        key = reconstruction_snapshot_key(setup)
        report = self.preflight(setup)
        if not report.ready:
            failed = ", ".join(
                item.code
                for item in report.checks
                if item.status is ReconstructionConstraintStatus.VIOLATED
            )
            return ReconstructionPreview(
                key,
                self._backend.backend_id,
                self._backend.backend_version,
                setup.method.method_id,
                setup.method.method_version,
                ReconstructionPreviewStatus.FAILED,
                None,
                f"Preflight failed: {failed}",
                now,
            )
        try:
            geometry = self._backend.generate(setup)
        except Exception as error:
            return ReconstructionPreview(
                key,
                self._backend.backend_id,
                self._backend.backend_version,
                setup.method.method_id,
                setup.method.method_version,
                ReconstructionPreviewStatus.FAILED,
                None,
                f"Backend failed: {type(error).__name__}: {error}",
                now,
            )
        return ReconstructionPreview(
            key,
            self._backend.backend_id,
            self._backend.backend_version,
            setup.method.method_id,
            setup.method.method_version,
            ReconstructionPreviewStatus.SUCCEEDED,
            geometry,
            None,
            now,
        )

    def confirm(
        self,
        setup: ReconstructionSetup,
        preview: ReconstructionPreview,
        *,
        uncertainty: Uncertainty,
        placement_ids: tuple[EntityId, ...] = (),
    ) -> ConfirmedReconstruction:
        if preview.status is not ReconstructionPreviewStatus.SUCCEEDED or preview.geometry is None:
            raise ValueError("Only a successful preview can be confirmed")
        if preview.snapshot_key != reconstruction_snapshot_key(setup):
            raise ValueError("Preview no longer matches the effective reconstruction inputs")
        expected = (
            self._backend.backend_id,
            self._backend.backend_version,
            setup.method.method_id,
            setup.method.method_version,
        )
        actual = (
            preview.backend_id,
            preview.backend_version,
            preview.method_id,
            preview.method_version,
        )
        if actual != expected:
            raise ValueError("Preview backend or method differs from the review snapshot")
        now = self._clock()
        input_id = self._id_factory()
        geometric_parents = {
            setup.accepted_profile_id,
            setup.profile_revision_id,
            setup.profile_geometry_id,
            setup.acceptance_revision_id,
            setup.axis_revision_id,
        }
        context_parents = set(setup.analogue_reference_ids)
        if setup.search_context is not None:
            context_parents.add(setup.search_context.id)
        input_snapshot = ReconstructionInputSnapshot(
            input_id,
            setup.accepted_profile_id,
            setup.profile_revision_id,
            setup.profile_geometry_id,
            setup.acceptance_revision_id,
            setup.contour,
            setup.axis_id,
            setup.axis_revision_id,
            setup.axis,
            setup.coordinate_frame_id,
            setup.length_unit,
            setup.method.method_id,
            setup.method.method_version,
            setup.radial_samples,
            setup.parameters,
            None if setup.search_context is None else setup.search_context.id,
            setup.analogue_reference_ids,
            Provenance(
                "reconstruction.input-snapshot",
                self._backend.backend_id,
                parent_ids=tuple(sorted(geometric_parents | context_parents, key=str)),
                implementation_version=self._backend.backend_version,
                parameters=setup.parameters,
                created_at=now,
            ),
            now,
        )
        geometry_id = self._id_factory()
        geometry_hash = _geometry_hash(preview.geometry)
        geometry_reference = GeneratedGeometryReference(
            geometry_id,
            input_snapshot.id,
            setup.coordinate_frame_id,
            setup.length_unit,
            f"derived/reconstruction/{geometry_id}.mesh-v1.json",
            geometry_hash,
            len(preview.geometry.vertices),
            len(preview.geometry.triangles),
            preview.geometry.bounds,
            Provenance(
                "reconstruction.generate-geometry",
                self._backend.backend_id,
                parent_ids=(input_snapshot.id,),
                implementation_version=self._backend.backend_version,
                parameters=setup.parameters,
                uncertainty=uncertainty,
                created_at=now,
            ),
            now,
        )
        ordered_placements = tuple(sorted(set(placement_ids), key=str))
        metrics = tuple(
            sorted(
                (
                    ReconstructionMetric("radial_samples", float(setup.radial_samples), "count"),
                    ReconstructionMetric(
                        "triangle_count", float(len(preview.geometry.triangles)), "count"
                    ),
                    ReconstructionMetric(
                        "vertex_count", float(len(preview.geometry.vertices)), "count"
                    ),
                ),
                key=lambda item: item.name,
            )
        )
        hypothesis = ReconstructionHypothesis(
            self._id_factory(),
            input_snapshot.id,
            setup.method.method_id,
            setup.method.method_version,
            geometry_reference.id,
            ordered_placements,
            metrics,
            uncertainty,
            ReconstructionHypothesisStatus.CANDIDATE,
            Provenance(
                "reconstruction.confirm",
                self._backend.backend_id,
                parent_ids=(input_snapshot.id, geometry_reference.id, *ordered_placements),
                implementation_version=self._backend.backend_version,
                uncertainty=uncertainty,
                created_at=now,
            ),
            now,
        )
        return ConfirmedReconstruction(
            input_snapshot, geometry_reference, preview.geometry, hypothesis
        )

    @staticmethod
    def cancel(setup: ReconstructionSetup) -> None:
        del setup
        return None


def reconstruction_snapshot_key(setup: ReconstructionSetup) -> str:
    payload = {
        "profile": str(setup.accepted_profile_id),
        "profile_revision": str(setup.profile_revision_id),
        "profile_geometry": str(setup.profile_geometry_id),
        "profile_curve": [[point.x, point.y] for point in setup.profile_curve.points],
        "acceptance_revision": str(setup.acceptance_revision_id),
        "contour": [[point.x, point.y] for point in setup.contour.geometry.points],
        "extent": setup.contour.extent.value,
        "axis_id": str(setup.axis_id),
        "axis_revision": str(setup.axis_revision_id),
        "axis": [[setup.axis.start.x, setup.axis.start.y], [setup.axis.end.x, setup.axis.end.y]],
        "frame": str(setup.coordinate_frame_id),
        "unit": setup.length_unit.value,
        "method": [setup.method.method_id, setup.method.method_version],
        "radial_samples": setup.radial_samples,
        "parameters": [[item.name, item.value] for item in setup.parameters],
        "search_context": None if setup.search_context is None else str(setup.search_context.id),
        "analogues": [str(item) for item in setup.analogue_reference_ids],
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _check(code: str, satisfied: bool, detail: str) -> ReconstructionConstraintCheck:
    return ReconstructionConstraintCheck(
        code,
        ReconstructionConstraintStatus.SATISFIED
        if satisfied
        else ReconstructionConstraintStatus.VIOLATED,
        detail,
    )


def _contour_matches_profile(setup: ReconstructionSetup) -> bool:
    profile = setup.profile_curve.points
    if setup.profile_curve.closed and profile[0] == profile[-1]:
        profile = profile[:-1]
    return setup.profile_curve.closed and profile == setup.contour.geometry.points


def _profile_coordinates(
    points: tuple[Point2D, ...], axis: Axis2D
) -> tuple[tuple[float, float], ...]:
    dx = axis.end.x - axis.start.x
    dy = axis.end.y - axis.start.y
    length = hypot(dx, dy)
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    return tuple(
        (
            (point.x - axis.start.x) * ux + (point.y - axis.start.y) * uy,
            (point.x - axis.start.x) * nx + (point.y - axis.start.y) * ny,
        )
        for point in points
    )


def _one_axis_side(setup: ReconstructionSetup) -> bool:
    radii = tuple(
        radius for _, radius in _profile_coordinates(setup.contour.geometry.points, setup.axis)
    )
    has_positive = any(value > 1e-9 for value in radii)
    has_negative = any(value < -1e-9 for value in radii)
    return has_positive != has_negative


def _has_axis_to_rim_mouth_cap(setup: ReconstructionSetup) -> bool:
    if not isinstance(setup.contour.geometry, CurveLoop2D):
        return False
    local = _profile_coordinates(setup.contour.geometry.points, setup.axis)
    maximum = max(axial for axial, _ in local)
    tolerance = max(1e-9, (maximum - min(axial for axial, _ in local)) * 1e-8)
    for first, second in zip(local, (*local[1:], local[0]), strict=True):
        same_top = abs(first[0] - second[0]) <= tolerance and abs(first[0] - maximum) <= tolerance
        crosses_axis = (abs(first[1]) <= tolerance) != (abs(second[1]) <= tolerance)
        if same_top and crosses_axis:
            return True
    return False


def _geometry_hash(geometry: MeshGeometry) -> str:
    payload = {
        "vertices": [[point.x, point.y, point.z] for point in geometry.vertices],
        "triangles": [list(item) for item in geometry.triangles],
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("ascii")).hexdigest()
