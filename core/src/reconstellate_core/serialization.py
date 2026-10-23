"""Stable v1 serialisation for foundational persisted contracts."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from reconstellate_core.contour_evidence import (
    PROFILE_CONTOUR_EVIDENCE_SCHEMA_VERSION,
    ContourSegmentEvidence,
    ContourSegmentOrigin,
    ProfileContourEvidence,
)
from reconstellate_core.digitisation import (
    CANDIDATE_SCORE_SCHEMA_VERSION,
    RASTER_DIGITISATION_RUN_SCHEMA_VERSION,
    RASTER_PROFILE_CANDIDATE_SCHEMA_VERSION,
    CandidateScore,
    RasterDigitisationOutcome,
    RasterDigitisationRun,
    RasterProfileCandidate,
)
from reconstellate_core.evidence import (
    RASTER_PROFILE_EVIDENCE_SCHEMA_VERSION,
    RasterProfileEvidence,
)
from reconstellate_core.frames import (
    COORDINATE_FRAME2D_SCHEMA_VERSION,
    COORDINATE_TRANSFORM2D_SCHEMA_VERSION,
    AxisOrientation2D,
    CoordinateFrame2D,
    CoordinateHandedness2D,
    CoordinateTransform2D,
)
from reconstellate_core.geometry2d import (
    AXIS2D_SCHEMA_VERSION,
    PROFILE2D_SCHEMA_VERSION,
    PROFILE_CONTOUR2D_SCHEMA_VERSION,
    Axis2D,
    Curve2D,
    CurveChain2D,
    CurveLoop2D,
    CurveTopology,
    Point2D,
    Profile2D,
    ProfileContour2D,
    ProfileExtent,
)
from reconstellate_core.geometry3d import (
    TRANSFORM3D_SCHEMA_VERSION,
    Point3D,
    Quaternion,
    Transform3D,
)
from reconstellate_core.ground_truth import (
    GROUND_TRUTH_SCHEMA_VERSION,
    GroundTruthAssembly,
    GroundTruthFragment,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.material import (
    MATERIAL_BOUNDARY_REVISION_SCHEMA_VERSION,
    THICKNESS_MEASUREMENT_SCHEMA_VERSION,
    THICKNESS_SERIES_SCHEMA_VERSION,
    BoundarySupportInterval,
    BoundarySupportStatus,
    MaterialBoundaryRevision,
    MaterialBoundaryRole,
    ThicknessMeasurement,
    ThicknessSeries,
)
from reconstellate_core.pages import (
    RASTER_PAGE_REFERENCE_SCHEMA_VERSION,
    AffineTransform2D,
    RasterisationSnapshot,
    RasterPageReference,
)
from reconstellate_core.profile_lifecycle import (
    PROFILE_LIFECYCLE_SCHEMA_VERSION,
    EvidenceKind,
    EvidenceRef,
    ManualEditHistory,
    ManualEditOperation,
    ManualEditOperationKind,
    ObservedProfileV2,
    ReferenceProfileV2,
)
from reconstellate_core.provenance import (
    UNCERTAINTY_V2_SCHEMA_VERSION,
    Parameter,
    Provenance,
    Uncertainty,
    UncertaintyComponent,
    UncertaintyV2,
)
from reconstellate_core.raster import (
    CALIBRATION_REVISION_SCHEMA_VERSION,
    RASTER_PROFILE_AXIS_EVIDENCE_SCHEMA_VERSION,
    RASTER_REGION_REVISION_SCHEMA_VERSION,
    CalibrationRevision,
    PixelPoint,
    ProfileSectionSide,
    RasterProfileAxisEvidence,
    RasterRegionRevision,
    RasterRegionRole,
)
from reconstellate_core.review import (
    PROFILE_REVIEW_DECISION_SCHEMA_VERSION,
    ProfileReviewDecision,
    ProfileReviewOutcome,
)
from reconstellate_core.section_evidence import (
    SECTION_PROFILE_EVIDENCE_SCHEMA_VERSION,
    SectionProfileEvidence,
)
from reconstellate_core.sources import (
    EXTERNAL_SOURCE_SCHEMA_VERSION,
    ExternalSource,
    SourceAvailability,
    SourceFingerprint,
)
from reconstellate_core.units import LengthUnit


class UnsupportedSchemaVersionError(ValueError):
    """Raised when persisted data targets an unknown contract version."""


def profile_review_decision_to_dict(decision: ProfileReviewDecision) -> dict[str, Any]:
    return {
        "schema_version": decision.schema_version,
        "id": str(decision.id),
        "candidate_id": str(decision.candidate_id),
        "outcome": decision.outcome.value,
        "decided_at": decision.decided_at.isoformat(),
        "provenance": provenance_to_dict(decision.provenance),
        "sequence": decision.sequence,
        "resulting_profile_id": _entity_id_to_value(decision.resulting_profile_id),
        "note": decision.note,
        "supersedes_decision_id": _entity_id_to_value(decision.supersedes_decision_id),
    }


def profile_review_decision_from_dict(payload: Mapping[str, Any]) -> ProfileReviewDecision:
    version = _required_int(payload, "schema_version")
    if version != PROFILE_REVIEW_DECISION_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported ProfileReviewDecision schema version: {version}"
        )
    raw_provenance = _required_mapping(payload, "provenance")
    note = payload.get("note")
    if note is not None and not isinstance(note, str):
        raise ValueError("Profile review decision note must be a string or null")
    return ProfileReviewDecision(
        id=EntityId(_required_string(payload, "id")),
        candidate_id=EntityId(_required_string(payload, "candidate_id")),
        outcome=ProfileReviewOutcome(_required_string(payload, "outcome")),
        decided_at=datetime.fromisoformat(_required_string(payload, "decided_at")),
        provenance=provenance_from_dict(raw_provenance),
        sequence=_required_int(payload, "sequence"),
        resulting_profile_id=_optional_entity_id(payload, "resulting_profile_id"),
        note=note,
        supersedes_decision_id=_optional_entity_id(payload, "supersedes_decision_id"),
        schema_version=version,
    )


def manual_edit_history_to_dict(history: ManualEditHistory) -> dict[str, Any]:
    return {
        "schema_version": history.schema_version,
        "id": str(history.id),
        "parent_entity_id": str(history.parent_entity_id),
        "operations": [_manual_edit_operation_to_dict(item) for item in history.operations],
        "provenance": provenance_to_dict(history.provenance),
    }


def manual_edit_history_from_dict(payload: Mapping[str, Any]) -> ManualEditHistory:
    version = _required_lifecycle_version(payload)
    raw_operations = payload.get("operations")
    if not isinstance(raw_operations, list):
        raise ValueError("Manual edit history operations must be a list")
    return ManualEditHistory(
        id=EntityId(_required_string(payload, "id")),
        parent_entity_id=EntityId(_required_string(payload, "parent_entity_id")),
        operations=tuple(_manual_edit_operation_from_dict(item) for item in raw_operations),
        provenance=provenance_from_dict(_required_mapping(payload, "provenance")),
        schema_version=version,
    )


def observed_profile_v2_to_dict(observed: ObservedProfileV2) -> dict[str, Any]:
    return {
        "schema_version": observed.schema_version,
        "id": str(observed.id),
        "profile": profile2d_to_dict(observed.profile),
        "evidence": _evidence_ref_to_dict(observed.evidence),
        "provenance": provenance_to_dict(observed.provenance),
    }


def observed_profile_v2_from_dict(payload: Mapping[str, Any]) -> ObservedProfileV2:
    version = _required_lifecycle_version(payload)
    return ObservedProfileV2(
        id=EntityId(_required_string(payload, "id")),
        profile=profile2d_from_dict(_required_mapping(payload, "profile")),
        evidence=_evidence_ref_from_dict(_required_mapping(payload, "evidence")),
        provenance=provenance_from_dict(_required_mapping(payload, "provenance")),
        schema_version=version,
    )


def reference_profile_v2_to_dict(reference: ReferenceProfileV2) -> dict[str, Any]:
    return {
        "schema_version": reference.schema_version,
        "id": str(reference.id),
        "observed_profile_id": _entity_id_to_value(reference.observed_profile_id),
        "profile": None if reference.profile is None else profile2d_to_dict(reference.profile),
        "provenance": provenance_to_dict(reference.provenance),
    }


def reference_profile_v2_from_dict(payload: Mapping[str, Any]) -> ReferenceProfileV2:
    version = _required_lifecycle_version(payload)
    raw_profile = payload.get("profile")
    if raw_profile is not None and not isinstance(raw_profile, Mapping):
        raise ValueError("Reference profile geometry must be an object or null")
    return ReferenceProfileV2(
        id=EntityId(_required_string(payload, "id")),
        observed_profile_id=_optional_entity_id(payload, "observed_profile_id"),
        profile=None if raw_profile is None else profile2d_from_dict(raw_profile),
        provenance=provenance_from_dict(_required_mapping(payload, "provenance")),
        schema_version=version,
    )


def section_profile_evidence_to_dict(evidence: SectionProfileEvidence) -> dict[str, Any]:
    return {
        "schema_version": evidence.schema_version,
        "id": str(evidence.id),
        "source_entity_id": str(evidence.source_entity_id),
        "source_revision_id": str(evidence.source_revision_id),
        "section_definition_id": str(evidence.section_definition_id),
        "section_definition_revision_id": str(evidence.section_definition_revision_id),
        "source_frame_id": str(evidence.source_frame_id),
        "profile_frame_id": str(evidence.profile_frame_id),
        "coordinate_transform_id": str(evidence.coordinate_transform_id),
        "provenance": provenance_to_dict(evidence.provenance),
    }


def section_profile_evidence_from_dict(
    payload: Mapping[str, Any],
) -> SectionProfileEvidence:
    version = _required_int(payload, "schema_version")
    if version != SECTION_PROFILE_EVIDENCE_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported SectionProfileEvidence schema version: {version}"
        )
    return SectionProfileEvidence(
        id=EntityId(_required_string(payload, "id")),
        source_entity_id=EntityId(_required_string(payload, "source_entity_id")),
        source_revision_id=EntityId(_required_string(payload, "source_revision_id")),
        section_definition_id=EntityId(_required_string(payload, "section_definition_id")),
        section_definition_revision_id=EntityId(
            _required_string(payload, "section_definition_revision_id")
        ),
        source_frame_id=EntityId(_required_string(payload, "source_frame_id")),
        profile_frame_id=EntityId(_required_string(payload, "profile_frame_id")),
        coordinate_transform_id=EntityId(_required_string(payload, "coordinate_transform_id")),
        provenance=provenance_from_dict(_required_mapping(payload, "provenance")),
        schema_version=version,
    )


def material_boundary_revision_to_dict(
    boundary: MaterialBoundaryRevision,
) -> dict[str, Any]:
    return {
        "schema_version": boundary.schema_version,
        "boundary_id": str(boundary.boundary_id),
        "revision_id": str(boundary.revision_id),
        "profile_id": str(boundary.profile_id),
        "role": boundary.role.value,
        "curve": (
            None
            if boundary.curve is None
            else {"points": [_point2d_to_dict(point) for point in boundary.curve.points]}
        ),
        "support_intervals": [
            {
                "start_coordinate": interval.start_coordinate,
                "end_coordinate": interval.end_coordinate,
                "unit": interval.unit.value,
                "status": interval.status.value,
            }
            for interval in boundary.support_intervals
        ],
        "revision": boundary.revision,
        "provenance": provenance_to_dict(boundary.provenance),
        "supersedes_revision_id": _entity_id_to_value(boundary.supersedes_revision_id),
    }


def material_boundary_revision_from_dict(
    payload: Mapping[str, Any],
) -> MaterialBoundaryRevision:
    version = _required_int(payload, "schema_version")
    if version != MATERIAL_BOUNDARY_REVISION_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported MaterialBoundaryRevision schema version: {version}"
        )
    raw_curve = payload.get("curve")
    if raw_curve is not None and not isinstance(raw_curve, Mapping):
        raise ValueError("Material boundary curve must be an object or null")
    curve: CurveChain2D | None = None
    if raw_curve is not None:
        raw_points = raw_curve.get("points")
        if not isinstance(raw_points, list):
            raise ValueError("Material boundary curve points must be a list")
        curve = CurveChain2D(
            tuple(_point2d_from_dict(_ensure_mapping(point, "curve point")) for point in raw_points)
        )
    raw_intervals = payload.get("support_intervals")
    if not isinstance(raw_intervals, list):
        raise ValueError("Material boundary support_intervals must be a list")
    return MaterialBoundaryRevision(
        boundary_id=EntityId(_required_string(payload, "boundary_id")),
        revision_id=EntityId(_required_string(payload, "revision_id")),
        profile_id=EntityId(_required_string(payload, "profile_id")),
        role=MaterialBoundaryRole(_required_string(payload, "role")),
        curve=curve,
        support_intervals=tuple(
            _boundary_support_interval_from_dict(
                _ensure_mapping(interval, "boundary support interval")
            )
            for interval in raw_intervals
        ),
        revision=_required_int(payload, "revision"),
        provenance=provenance_from_dict(_required_mapping(payload, "provenance")),
        supersedes_revision_id=_optional_entity_id(payload, "supersedes_revision_id"),
        schema_version=version,
    )


def thickness_measurement_to_dict(measurement: ThicknessMeasurement) -> dict[str, Any]:
    return {
        "schema_version": measurement.schema_version,
        "id": str(measurement.id),
        "profile_id": str(measurement.profile_id),
        "sampling_coordinate": measurement.sampling_coordinate,
        "sampling_unit": measurement.sampling_unit.value,
        "value": measurement.value,
        "unit": measurement.unit.value,
        "exterior_boundary_revision_id": str(measurement.exterior_boundary_revision_id),
        "interior_boundary_revision_id": str(measurement.interior_boundary_revision_id),
        "provenance": provenance_to_dict(measurement.provenance),
        "value_uncertainty": measurement.value_uncertainty,
    }


def thickness_measurement_from_dict(
    payload: Mapping[str, Any],
) -> ThicknessMeasurement:
    version = _required_int(payload, "schema_version")
    if version != THICKNESS_MEASUREMENT_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported ThicknessMeasurement schema version: {version}"
        )
    raw_uncertainty = payload.get("value_uncertainty")
    if raw_uncertainty is not None and (
        isinstance(raw_uncertainty, bool) or not isinstance(raw_uncertainty, int | float)
    ):
        raise ValueError("Thickness value_uncertainty must be a number or null")
    return ThicknessMeasurement(
        id=EntityId(_required_string(payload, "id")),
        profile_id=EntityId(_required_string(payload, "profile_id")),
        sampling_coordinate=_required_float(payload, "sampling_coordinate"),
        sampling_unit=LengthUnit(_required_string(payload, "sampling_unit")),
        value=_required_float(payload, "value"),
        unit=LengthUnit(_required_string(payload, "unit")),
        exterior_boundary_revision_id=EntityId(
            _required_string(payload, "exterior_boundary_revision_id")
        ),
        interior_boundary_revision_id=EntityId(
            _required_string(payload, "interior_boundary_revision_id")
        ),
        provenance=provenance_from_dict(_required_mapping(payload, "provenance")),
        value_uncertainty=None if raw_uncertainty is None else float(raw_uncertainty),
        schema_version=version,
    )


def thickness_series_to_dict(series: ThicknessSeries) -> dict[str, Any]:
    return {
        "schema_version": series.schema_version,
        "id": str(series.id),
        "profile_id": str(series.profile_id),
        "measurements": [thickness_measurement_to_dict(item) for item in series.measurements],
        "provenance": provenance_to_dict(series.provenance),
    }


def thickness_series_from_dict(payload: Mapping[str, Any]) -> ThicknessSeries:
    version = _required_int(payload, "schema_version")
    if version != THICKNESS_SERIES_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(f"Unsupported ThicknessSeries version: {version}")
    raw_measurements = payload.get("measurements")
    if not isinstance(raw_measurements, list):
        raise ValueError("Thickness series measurements must be a list")
    return ThicknessSeries(
        id=EntityId(_required_string(payload, "id")),
        profile_id=EntityId(_required_string(payload, "profile_id")),
        measurements=tuple(
            thickness_measurement_from_dict(_ensure_mapping(item, "thickness measurement"))
            for item in raw_measurements
        ),
        provenance=provenance_from_dict(_required_mapping(payload, "provenance")),
        schema_version=version,
    )


def profile_contour_evidence_to_dict(evidence: ProfileContourEvidence) -> dict[str, Any]:
    return {
        "schema_version": evidence.schema_version,
        "id": str(evidence.id),
        "contour_id": str(evidence.contour_id),
        "observed_side": evidence.observed_side.value,
        "geometry_side": evidence.geometry_side.value,
        "mirrored_from_observed_side": evidence.mirrored_from_observed_side,
        "segments": [
            {
                "segment_index": item.segment_index,
                "origin": item.origin.value,
                "source_boundary_revision_id": _entity_id_to_value(
                    item.source_boundary_revision_id
                ),
            }
            for item in evidence.segments
        ],
    }


def profile_contour_evidence_from_dict(
    payload: Mapping[str, Any],
) -> ProfileContourEvidence:
    version = _required_int(payload, "schema_version")
    if version != PROFILE_CONTOUR_EVIDENCE_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported ProfileContourEvidence version: {version}"
        )
    raw_segments = payload.get("segments")
    if not isinstance(raw_segments, list):
        raise ValueError("Contour evidence segments must be a list")
    mirrored = payload.get("mirrored_from_observed_side")
    if not isinstance(mirrored, bool):
        raise ValueError("mirrored_from_observed_side must be a boolean")
    return ProfileContourEvidence(
        id=EntityId(_required_string(payload, "id")),
        contour_id=EntityId(_required_string(payload, "contour_id")),
        observed_side=ProfileSectionSide(_required_string(payload, "observed_side")),
        geometry_side=ProfileSectionSide(_required_string(payload, "geometry_side")),
        mirrored_from_observed_side=mirrored,
        segments=tuple(
            _contour_segment_evidence_from_dict(_ensure_mapping(item, "contour segment evidence"))
            for item in raw_segments
        ),
        schema_version=version,
    )


def profile2d_to_dict(profile: Profile2D) -> dict[str, Any]:
    return {
        "schema_version": profile.schema_version,
        "id": str(profile.id),
        "unit": profile.unit.value,
        "coordinate_frame_id": str(profile.coordinate_frame_id),
        "geometry": {
            "closed": profile.geometry.closed,
            "points": [{"x": point.x, "y": point.y} for point in profile.geometry.points],
        },
    }


def profile2d_from_dict(payload: Mapping[str, Any]) -> Profile2D:
    version = int(payload["schema_version"])
    if version != PROFILE2D_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(f"Unsupported Profile2D schema version: {version}")
    geometry = payload["geometry"]
    if not isinstance(geometry, Mapping):
        raise ValueError("Profile2D geometry must be an object")
    raw_points = geometry["points"]
    if not isinstance(raw_points, list):
        raise ValueError("Profile2D geometry points must be a list")
    points = tuple(Point2D(float(point["x"]), float(point["y"])) for point in raw_points)
    return Profile2D(
        id=EntityId(str(payload["id"])),
        geometry=Curve2D(points=points, closed=bool(geometry.get("closed", False))),
        unit=LengthUnit(str(payload["unit"])),
        coordinate_frame_id=EntityId(str(payload["coordinate_frame_id"])),
        schema_version=version,
    )


def axis2d_to_dict(axis: Axis2D) -> dict[str, Any]:
    return {
        "schema_version": axis.schema_version,
        "start": _point2d_to_dict(axis.start),
        "end": _point2d_to_dict(axis.end),
    }


def axis2d_from_dict(payload: Mapping[str, Any]) -> Axis2D:
    version = _required_int(payload, "schema_version")
    if version != AXIS2D_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(f"Unsupported Axis2D schema version: {version}")
    raw_start = payload.get("start")
    raw_end = payload.get("end")
    if not isinstance(raw_start, Mapping) or not isinstance(raw_end, Mapping):
        raise ValueError("Axis2D endpoints must be objects")
    return Axis2D(
        start=_point2d_from_dict(raw_start),
        end=_point2d_from_dict(raw_end),
        schema_version=version,
    )


def profile_contour2d_to_dict(contour: ProfileContour2D) -> dict[str, Any]:
    return {
        "schema_version": contour.schema_version,
        "topology": contour.topology.value,
        "extent": contour.extent.value,
        "points": [_point2d_to_dict(point) for point in contour.geometry.points],
    }


def profile_contour2d_from_dict(payload: Mapping[str, Any]) -> ProfileContour2D:
    version = _required_int(payload, "schema_version")
    if version != PROFILE_CONTOUR2D_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported ProfileContour2D schema version: {version}"
        )
    raw_points = payload.get("points")
    topology = CurveTopology(_required_string(payload, "topology"))
    if not isinstance(raw_points, list):
        raise ValueError("ProfileContour2D points must be a list")
    points: list[Point2D] = []
    for raw_point in raw_points:
        if not isinstance(raw_point, Mapping):
            raise ValueError("ProfileContour2D points must contain objects")
        points.append(_point2d_from_dict(raw_point))
    geometry: CurveChain2D | CurveLoop2D
    if topology is CurveTopology.OPEN_CHAIN:
        geometry = CurveChain2D(tuple(points))
    else:
        geometry = CurveLoop2D(tuple(points))
    return ProfileContour2D(
        geometry=geometry,
        extent=ProfileExtent(_required_string(payload, "extent")),
        schema_version=version,
    )


def coordinate_frame2d_to_dict(frame: CoordinateFrame2D) -> dict[str, Any]:
    return {
        "schema_version": frame.schema_version,
        "id": str(frame.id),
        "unit": frame.unit.value,
        "axis_orientation": frame.axis_orientation.value,
        "handedness": frame.handedness.value,
        "parent_frame_id": (None if frame.parent_frame_id is None else str(frame.parent_frame_id)),
    }


def coordinate_frame2d_from_dict(payload: Mapping[str, Any]) -> CoordinateFrame2D:
    version = _required_int(payload, "schema_version")
    if version != COORDINATE_FRAME2D_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported CoordinateFrame2D schema version: {version}"
        )
    raw_parent_frame_id = payload.get("parent_frame_id")
    if raw_parent_frame_id is not None and not isinstance(raw_parent_frame_id, str):
        raise ValueError("CoordinateFrame2D parent_frame_id must be a string or null")
    return CoordinateFrame2D(
        id=EntityId(_required_string(payload, "id")),
        unit=LengthUnit(_required_string(payload, "unit")),
        axis_orientation=AxisOrientation2D(_required_string(payload, "axis_orientation")),
        handedness=CoordinateHandedness2D(_required_string(payload, "handedness")),
        parent_frame_id=(None if raw_parent_frame_id is None else EntityId(raw_parent_frame_id)),
        schema_version=version,
    )


def coordinate_transform2d_to_dict(transform: CoordinateTransform2D) -> dict[str, Any]:
    return {
        "schema_version": transform.schema_version,
        "id": str(transform.id),
        "source_frame_id": str(transform.source_frame_id),
        "target_frame_id": str(transform.target_frame_id),
        "matrix": {
            "xx": transform.xx,
            "xy": transform.xy,
            "yx": transform.yx,
            "yy": transform.yy,
            "tx": transform.tx,
            "ty": transform.ty,
        },
        "provenance": provenance_to_dict(transform.provenance),
    }


def coordinate_transform2d_from_dict(payload: Mapping[str, Any]) -> CoordinateTransform2D:
    version = _required_int(payload, "schema_version")
    if version != COORDINATE_TRANSFORM2D_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported CoordinateTransform2D schema version: {version}"
        )
    raw_matrix = payload.get("matrix")
    raw_provenance = payload.get("provenance")
    if not isinstance(raw_matrix, Mapping):
        raise ValueError("CoordinateTransform2D matrix must be an object")
    if not isinstance(raw_provenance, Mapping):
        raise ValueError("CoordinateTransform2D provenance must be an object")
    return CoordinateTransform2D(
        id=EntityId(_required_string(payload, "id")),
        source_frame_id=EntityId(_required_string(payload, "source_frame_id")),
        target_frame_id=EntityId(_required_string(payload, "target_frame_id")),
        xx=_required_float(raw_matrix, "xx"),
        xy=_required_float(raw_matrix, "xy"),
        yx=_required_float(raw_matrix, "yx"),
        yy=_required_float(raw_matrix, "yy"),
        tx=_required_float(raw_matrix, "tx"),
        ty=_required_float(raw_matrix, "ty"),
        provenance=provenance_from_dict(raw_provenance),
        schema_version=version,
    )


def raster_profile_evidence_to_dict(evidence: RasterProfileEvidence) -> dict[str, Any]:
    return {
        "schema_version": evidence.schema_version,
        "id": str(evidence.id),
        "source_id": str(evidence.source_id),
        "source_fingerprint": _source_fingerprint_to_dict(evidence.source_fingerprint),
        "page_id": str(evidence.page_id),
        "profile_region_id": str(evidence.profile_region_id),
        "profile_region_revision_id": str(evidence.profile_region_revision_id),
        "axis_id": str(evidence.axis_id),
        "axis_revision_id": str(evidence.axis_revision_id),
        "raster_frame_id": str(evidence.raster_frame_id),
        "profile_frame_id": str(evidence.profile_frame_id),
        "coordinate_transform_id": str(evidence.coordinate_transform_id),
        "provenance": provenance_to_dict(evidence.provenance),
        "calibration_id": (
            None if evidence.calibration_id is None else str(evidence.calibration_id)
        ),
        "calibration_revision_id": (
            None
            if evidence.calibration_revision_id is None
            else str(evidence.calibration_revision_id)
        ),
        "scale_region_id": (
            None if evidence.scale_region_id is None else str(evidence.scale_region_id)
        ),
        "scale_region_revision_id": (
            None
            if evidence.scale_region_revision_id is None
            else str(evidence.scale_region_revision_id)
        ),
    }


def raster_profile_evidence_from_dict(payload: Mapping[str, Any]) -> RasterProfileEvidence:
    version = _required_int(payload, "schema_version")
    if version != RASTER_PROFILE_EVIDENCE_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported RasterProfileEvidence schema version: {version}"
        )
    raw_fingerprint = payload.get("source_fingerprint")
    raw_provenance = payload.get("provenance")
    if not isinstance(raw_fingerprint, Mapping):
        raise ValueError("Raster profile evidence source_fingerprint must be an object")
    if not isinstance(raw_provenance, Mapping):
        raise ValueError("Raster profile evidence provenance must be an object")
    optional_ids = (
        "calibration_id",
        "calibration_revision_id",
        "scale_region_id",
        "scale_region_revision_id",
    )
    for field in optional_ids:
        value = payload.get(field)
        if value is not None and not isinstance(value, str):
            raise ValueError(f"Raster profile evidence {field} must be a string or null")
    return RasterProfileEvidence(
        id=EntityId(_required_string(payload, "id")),
        source_id=EntityId(_required_string(payload, "source_id")),
        source_fingerprint=_source_fingerprint_from_dict(raw_fingerprint),
        page_id=EntityId(_required_string(payload, "page_id")),
        profile_region_id=EntityId(_required_string(payload, "profile_region_id")),
        profile_region_revision_id=EntityId(
            _required_string(payload, "profile_region_revision_id")
        ),
        axis_id=EntityId(_required_string(payload, "axis_id")),
        axis_revision_id=EntityId(_required_string(payload, "axis_revision_id")),
        raster_frame_id=EntityId(_required_string(payload, "raster_frame_id")),
        profile_frame_id=EntityId(_required_string(payload, "profile_frame_id")),
        coordinate_transform_id=EntityId(_required_string(payload, "coordinate_transform_id")),
        provenance=provenance_from_dict(raw_provenance),
        calibration_id=_optional_entity_id(payload, "calibration_id"),
        calibration_revision_id=_optional_entity_id(payload, "calibration_revision_id"),
        scale_region_id=_optional_entity_id(payload, "scale_region_id"),
        scale_region_revision_id=_optional_entity_id(payload, "scale_region_revision_id"),
        schema_version=version,
    )


def candidate_score_to_dict(score: CandidateScore) -> dict[str, Any]:
    return {
        "schema_version": score.schema_version,
        "metric_id": score.metric_id,
        "metric_version": score.metric_version,
        "value": score.value,
        "higher_is_better": score.higher_is_better,
    }


def candidate_score_from_dict(payload: Mapping[str, Any]) -> CandidateScore:
    version = _required_int(payload, "schema_version")
    if version != CANDIDATE_SCORE_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(f"Unsupported CandidateScore schema version: {version}")
    higher_is_better = payload.get("higher_is_better")
    if not isinstance(higher_is_better, bool):
        raise ValueError("CandidateScore higher_is_better must be a boolean")
    return CandidateScore(
        metric_id=_required_string(payload, "metric_id"),
        metric_version=_required_string(payload, "metric_version"),
        value=_required_float(payload, "value"),
        higher_is_better=higher_is_better,
        schema_version=version,
    )


def raster_digitisation_run_to_dict(run: RasterDigitisationRun) -> dict[str, Any]:
    return {
        "schema_version": run.schema_version,
        "id": str(run.id),
        "evidence_id": str(run.evidence_id),
        "provenance": provenance_to_dict(run.provenance),
        "started_at": run.started_at.isoformat(),
        "completed_at": run.completed_at.isoformat(),
        "outcome": run.outcome.value,
        "candidate_ids": [str(candidate_id) for candidate_id in run.candidate_ids],
    }


def raster_digitisation_run_from_dict(payload: Mapping[str, Any]) -> RasterDigitisationRun:
    version = _required_int(payload, "schema_version")
    if version != RASTER_DIGITISATION_RUN_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported RasterDigitisationRun schema version: {version}"
        )
    raw_provenance = payload.get("provenance")
    raw_candidate_ids = payload.get("candidate_ids")
    if not isinstance(raw_provenance, Mapping):
        raise ValueError("Raster digitisation run provenance must be an object")
    if not isinstance(raw_candidate_ids, list) or not all(
        isinstance(candidate_id, str) for candidate_id in raw_candidate_ids
    ):
        raise ValueError("Raster digitisation run candidate_ids must be a list of strings")
    return RasterDigitisationRun(
        id=EntityId(_required_string(payload, "id")),
        evidence_id=EntityId(_required_string(payload, "evidence_id")),
        provenance=provenance_from_dict(raw_provenance),
        started_at=datetime.fromisoformat(_required_string(payload, "started_at")),
        completed_at=datetime.fromisoformat(_required_string(payload, "completed_at")),
        outcome=RasterDigitisationOutcome(_required_string(payload, "outcome")),
        candidate_ids=tuple(EntityId(candidate_id) for candidate_id in raw_candidate_ids),
        schema_version=version,
    )


def raster_profile_candidate_to_dict(candidate: RasterProfileCandidate) -> dict[str, Any]:
    return {
        "schema_version": candidate.schema_version,
        "id": str(candidate.id),
        "run_id": str(candidate.run_id),
        "evidence_id": str(candidate.evidence_id),
        "profile": profile2d_to_dict(candidate.profile),
        "rank": candidate.rank,
        "provenance": provenance_to_dict(candidate.provenance),
        "raw_score": (
            None if candidate.raw_score is None else candidate_score_to_dict(candidate.raw_score)
        ),
    }


def raster_profile_candidate_from_dict(payload: Mapping[str, Any]) -> RasterProfileCandidate:
    version = _required_int(payload, "schema_version")
    if version != RASTER_PROFILE_CANDIDATE_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported RasterProfileCandidate schema version: {version}"
        )
    raw_profile = payload.get("profile")
    raw_provenance = payload.get("provenance")
    raw_score = payload.get("raw_score")
    if not isinstance(raw_profile, Mapping) or not isinstance(raw_provenance, Mapping):
        raise ValueError("Raster profile candidate profile and provenance must be objects")
    if raw_score is not None and not isinstance(raw_score, Mapping):
        raise ValueError("Raster profile candidate raw_score must be an object or null")
    return RasterProfileCandidate(
        id=EntityId(_required_string(payload, "id")),
        run_id=EntityId(_required_string(payload, "run_id")),
        evidence_id=EntityId(_required_string(payload, "evidence_id")),
        profile=profile2d_from_dict(raw_profile),
        rank=_required_int(payload, "rank"),
        provenance=provenance_from_dict(raw_provenance),
        raw_score=None if raw_score is None else candidate_score_from_dict(raw_score),
        schema_version=version,
    )


def transform3d_to_dict(transform: Transform3D) -> dict[str, Any]:
    return {
        "schema_version": transform.schema_version,
        "id": str(transform.id),
        "source_frame_id": str(transform.source_frame_id),
        "target_frame_id": str(transform.target_frame_id),
        "translation": {
            "x": transform.translation.x,
            "y": transform.translation.y,
            "z": transform.translation.z,
        },
        "rotation": {
            "w": transform.rotation.w,
            "x": transform.rotation.x,
            "y": transform.rotation.y,
            "z": transform.rotation.z,
        },
    }


def transform3d_from_dict(payload: Mapping[str, Any]) -> Transform3D:
    version = int(payload["schema_version"])
    if version != TRANSFORM3D_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(f"Unsupported Transform3D schema version: {version}")
    translation = payload["translation"]
    rotation = payload["rotation"]
    if not isinstance(translation, Mapping) or not isinstance(rotation, Mapping):
        raise ValueError("Transform3D translation and rotation must be objects")
    return Transform3D(
        id=EntityId(str(payload["id"])),
        source_frame_id=EntityId(str(payload["source_frame_id"])),
        target_frame_id=EntityId(str(payload["target_frame_id"])),
        translation=Point3D(
            float(translation["x"]),
            float(translation["y"]),
            float(translation["z"]),
        ),
        rotation=Quaternion(
            float(rotation["w"]),
            float(rotation["x"]),
            float(rotation["y"]),
            float(rotation["z"]),
        ),
        schema_version=version,
    )


def ground_truth_to_dict(assembly: GroundTruthAssembly) -> dict[str, Any]:
    return {
        "schema_version": assembly.schema_version,
        "id": str(assembly.id),
        "target_frame_id": str(assembly.target_frame_id),
        "length_unit": assembly.length_unit.value,
        "coordinate_convention": assembly.coordinate_convention,
        "source_format": assembly.source_format,
        "fragments": [
            {
                "fragment_id": str(fragment.fragment_id),
                "mesh_reference": fragment.mesh_reference,
                "transform": transform3d_to_dict(fragment.transform),
            }
            for fragment in assembly.fragments
        ],
    }


def ground_truth_from_dict(payload: Mapping[str, Any]) -> GroundTruthAssembly:
    version = int(payload["schema_version"])
    if version != GROUND_TRUTH_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(f"Unsupported ground-truth schema version: {version}")
    raw_fragments = payload["fragments"]
    if not isinstance(raw_fragments, list):
        raise ValueError("Ground-truth fragments must be a list")
    fragments: list[GroundTruthFragment] = []
    for raw_fragment in raw_fragments:
        if not isinstance(raw_fragment, Mapping):
            raise ValueError("Each ground-truth fragment must be an object")
        raw_transform = raw_fragment["transform"]
        if not isinstance(raw_transform, Mapping):
            raise ValueError("Ground-truth transform must be an object")
        fragments.append(
            GroundTruthFragment(
                fragment_id=EntityId(str(raw_fragment["fragment_id"])),
                mesh_reference=str(raw_fragment["mesh_reference"]),
                transform=transform3d_from_dict(raw_transform),
            )
        )
    source_format = payload.get("source_format")
    if source_format is not None and not isinstance(source_format, str):
        raise ValueError("Ground-truth source_format must be a string or null")
    return GroundTruthAssembly(
        id=EntityId(str(payload["id"])),
        target_frame_id=EntityId(str(payload["target_frame_id"])),
        length_unit=LengthUnit(str(payload["length_unit"])),
        coordinate_convention=str(payload["coordinate_convention"]),
        fragments=tuple(fragments),
        source_format=source_format,
        schema_version=version,
    )


def external_source_to_dict(source: ExternalSource) -> dict[str, Any]:
    return {
        "schema_version": source.schema_version,
        "id": str(source.id),
        "path": source.path,
        "fingerprint": {
            "sha256": source.fingerprint.sha256,
            "byte_size": source.fingerprint.byte_size,
            "modified_at": source.fingerprint.modified_at.isoformat(),
        },
        "media_type": source.media_type,
        "availability": source.availability.value,
        "source_uri": source.source_uri,
        "prior_paths": list(source.prior_paths),
    }


def external_source_from_dict(payload: Mapping[str, Any]) -> ExternalSource:
    version = int(payload["schema_version"])
    if version != EXTERNAL_SOURCE_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(f"Unsupported ExternalSource schema version: {version}")
    raw_fingerprint = payload["fingerprint"]
    raw_prior_paths = payload.get("prior_paths", [])
    if not isinstance(raw_fingerprint, Mapping):
        raise ValueError("External source fingerprint must be an object")
    if not isinstance(raw_prior_paths, list) or not all(
        isinstance(path, str) for path in raw_prior_paths
    ):
        raise ValueError("External source prior paths must be a list of strings")
    raw_source_uri = payload.get("source_uri")
    if raw_source_uri is not None and not isinstance(raw_source_uri, str):
        raise ValueError("External source URI must be a string or null")
    return ExternalSource(
        id=EntityId(str(payload["id"])),
        path=str(payload["path"]),
        fingerprint=SourceFingerprint(
            sha256=str(raw_fingerprint["sha256"]),
            byte_size=int(raw_fingerprint["byte_size"]),
            modified_at=datetime.fromisoformat(str(raw_fingerprint["modified_at"])),
        ),
        media_type=str(payload["media_type"]),
        availability=SourceAvailability(str(payload["availability"])),
        source_uri=raw_source_uri,
        prior_paths=tuple(raw_prior_paths),
        schema_version=version,
    )


def raster_page_reference_to_dict(page: RasterPageReference) -> dict[str, Any]:
    return {
        "schema_version": page.schema_version,
        "id": str(page.id),
        "source_id": str(page.source_id),
        "source_fingerprint": _source_fingerprint_to_dict(page.source_fingerprint),
        "page_index": page.page_index,
        "pixel_width": page.pixel_width,
        "pixel_height": page.pixel_height,
        "rasterisation": (
            None
            if page.rasterisation is None
            else _rasterisation_snapshot_to_dict(page.rasterisation)
        ),
    }


def raster_page_reference_from_dict(payload: Mapping[str, Any]) -> RasterPageReference:
    version = _required_int(payload, "schema_version")
    if version != RASTER_PAGE_REFERENCE_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported RasterPageReference schema version: {version}"
        )
    raw_fingerprint = payload.get("source_fingerprint")
    raw_rasterisation = payload.get("rasterisation")
    if not isinstance(raw_fingerprint, Mapping):
        raise ValueError("Raster page source_fingerprint must be an object")
    if raw_rasterisation is not None and not isinstance(raw_rasterisation, Mapping):
        raise ValueError("Raster page rasterisation must be an object or null")
    return RasterPageReference(
        id=EntityId(_required_string(payload, "id")),
        source_id=EntityId(_required_string(payload, "source_id")),
        source_fingerprint=_source_fingerprint_from_dict(raw_fingerprint),
        page_index=_required_int(payload, "page_index"),
        pixel_width=_required_int(payload, "pixel_width"),
        pixel_height=_required_int(payload, "pixel_height"),
        rasterisation=(
            None
            if raw_rasterisation is None
            else _rasterisation_snapshot_from_dict(raw_rasterisation)
        ),
        schema_version=version,
    )


def raster_region_revision_to_dict(region: RasterRegionRevision) -> dict[str, Any]:
    return {
        "schema_version": region.schema_version,
        "region_id": str(region.region_id),
        "revision_id": str(region.revision_id),
        "page_id": str(region.page_id),
        "role": region.role.value,
        "top_left": _pixel_point_to_dict(region.top_left),
        "bottom_right": _pixel_point_to_dict(region.bottom_right),
        "revision": region.revision,
        "label": region.label,
        "supersedes_revision_id": (
            None if region.supersedes_revision_id is None else str(region.supersedes_revision_id)
        ),
    }


def raster_region_revision_from_dict(payload: Mapping[str, Any]) -> RasterRegionRevision:
    version = _required_int(payload, "schema_version")
    if version != RASTER_REGION_REVISION_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported RasterRegionRevision schema version: {version}"
        )
    raw_top_left = payload.get("top_left")
    raw_bottom_right = payload.get("bottom_right")
    raw_label = payload.get("label")
    raw_supersedes_id = payload.get("supersedes_revision_id")
    if not isinstance(raw_top_left, Mapping) or not isinstance(raw_bottom_right, Mapping):
        raise ValueError("Raster region bounds must be objects")
    if raw_label is not None and not isinstance(raw_label, str):
        raise ValueError("Raster region label must be a string or null")
    if raw_supersedes_id is not None and not isinstance(raw_supersedes_id, str):
        raise ValueError("Raster region supersedes_revision_id must be a string or null")
    return RasterRegionRevision(
        region_id=EntityId(_required_string(payload, "region_id")),
        revision_id=EntityId(_required_string(payload, "revision_id")),
        page_id=EntityId(_required_string(payload, "page_id")),
        role=RasterRegionRole(_required_string(payload, "role")),
        top_left=_pixel_point_from_dict(raw_top_left),
        bottom_right=_pixel_point_from_dict(raw_bottom_right),
        revision=_required_int(payload, "revision"),
        label=raw_label,
        supersedes_revision_id=(None if raw_supersedes_id is None else EntityId(raw_supersedes_id)),
        schema_version=version,
    )


def calibration_revision_to_dict(calibration: CalibrationRevision) -> dict[str, Any]:
    return {
        "schema_version": calibration.schema_version,
        "calibration_id": str(calibration.calibration_id),
        "revision_id": str(calibration.revision_id),
        "page_id": str(calibration.page_id),
        "scale_region_id": str(calibration.scale_region_id),
        "scale_region_revision_id": str(calibration.scale_region_revision_id),
        "pixel_start": _pixel_point_to_dict(calibration.pixel_start),
        "pixel_end": _pixel_point_to_dict(calibration.pixel_end),
        "real_length": calibration.real_length,
        "unit": calibration.unit.value,
        "revision": calibration.revision,
        "real_length_uncertainty": calibration.real_length_uncertainty,
        "supersedes_revision_id": (
            None
            if calibration.supersedes_revision_id is None
            else str(calibration.supersedes_revision_id)
        ),
    }


def calibration_revision_from_dict(payload: Mapping[str, Any]) -> CalibrationRevision:
    version = _required_int(payload, "schema_version")
    if version != CALIBRATION_REVISION_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported CalibrationRevision schema version: {version}"
        )
    raw_pixel_start = payload.get("pixel_start")
    raw_pixel_end = payload.get("pixel_end")
    raw_uncertainty = payload.get("real_length_uncertainty")
    raw_supersedes_id = payload.get("supersedes_revision_id")
    if not isinstance(raw_pixel_start, Mapping) or not isinstance(raw_pixel_end, Mapping):
        raise ValueError("Calibration pixel endpoints must be objects")
    if raw_uncertainty is not None and (
        isinstance(raw_uncertainty, bool) or not isinstance(raw_uncertainty, int | float)
    ):
        raise ValueError("Calibration real_length_uncertainty must be a number or null")
    if raw_supersedes_id is not None and not isinstance(raw_supersedes_id, str):
        raise ValueError("Calibration supersedes_revision_id must be a string or null")
    return CalibrationRevision(
        calibration_id=EntityId(_required_string(payload, "calibration_id")),
        revision_id=EntityId(_required_string(payload, "revision_id")),
        page_id=EntityId(_required_string(payload, "page_id")),
        scale_region_id=EntityId(_required_string(payload, "scale_region_id")),
        scale_region_revision_id=EntityId(_required_string(payload, "scale_region_revision_id")),
        pixel_start=_pixel_point_from_dict(raw_pixel_start),
        pixel_end=_pixel_point_from_dict(raw_pixel_end),
        real_length=_required_float(payload, "real_length"),
        unit=LengthUnit(_required_string(payload, "unit")),
        revision=_required_int(payload, "revision"),
        real_length_uncertainty=(None if raw_uncertainty is None else float(raw_uncertainty)),
        supersedes_revision_id=(None if raw_supersedes_id is None else EntityId(raw_supersedes_id)),
        schema_version=version,
    )


def raster_profile_axis_evidence_to_dict(
    evidence: RasterProfileAxisEvidence,
) -> dict[str, Any]:
    return {
        "schema_version": evidence.schema_version,
        "axis_id": str(evidence.axis_id),
        "revision_id": str(evidence.revision_id),
        "page_id": str(evidence.page_id),
        "profile_region_id": str(evidence.profile_region_id),
        "profile_region_revision_id": str(evidence.profile_region_revision_id),
        "pixel_start": _pixel_point_to_dict(evidence.pixel_start),
        "pixel_end": _pixel_point_to_dict(evidence.pixel_end),
        "section_side": evidence.section_side.value,
        "revision": evidence.revision,
        "provenance": provenance_to_dict(evidence.provenance),
        "position_uncertainty_pixels": evidence.position_uncertainty_pixels,
        "supersedes_revision_id": (
            None
            if evidence.supersedes_revision_id is None
            else str(evidence.supersedes_revision_id)
        ),
    }


def raster_profile_axis_evidence_from_dict(
    payload: Mapping[str, Any],
) -> RasterProfileAxisEvidence:
    version = _required_int(payload, "schema_version")
    if version != RASTER_PROFILE_AXIS_EVIDENCE_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported RasterProfileAxisEvidence schema version: {version}"
        )
    raw_pixel_start = payload.get("pixel_start")
    raw_pixel_end = payload.get("pixel_end")
    raw_provenance = payload.get("provenance")
    raw_position_uncertainty = payload.get("position_uncertainty_pixels")
    raw_supersedes_id = payload.get("supersedes_revision_id")
    if not isinstance(raw_pixel_start, Mapping) or not isinstance(raw_pixel_end, Mapping):
        raise ValueError("Raster profile axis pixel endpoints must be objects")
    if not isinstance(raw_provenance, Mapping):
        raise ValueError("Raster profile axis provenance must be an object")
    if raw_position_uncertainty is not None and (
        isinstance(raw_position_uncertainty, bool)
        or not isinstance(raw_position_uncertainty, int | float)
    ):
        raise ValueError("Raster profile axis position_uncertainty_pixels must be a number or null")
    if raw_supersedes_id is not None and not isinstance(raw_supersedes_id, str):
        raise ValueError("Raster profile axis supersedes_revision_id must be a string or null")
    return RasterProfileAxisEvidence(
        axis_id=EntityId(_required_string(payload, "axis_id")),
        revision_id=EntityId(_required_string(payload, "revision_id")),
        page_id=EntityId(_required_string(payload, "page_id")),
        profile_region_id=EntityId(_required_string(payload, "profile_region_id")),
        profile_region_revision_id=EntityId(
            _required_string(payload, "profile_region_revision_id")
        ),
        pixel_start=_pixel_point_from_dict(raw_pixel_start),
        pixel_end=_pixel_point_from_dict(raw_pixel_end),
        section_side=ProfileSectionSide(_required_string(payload, "section_side")),
        revision=_required_int(payload, "revision"),
        provenance=provenance_from_dict(raw_provenance),
        position_uncertainty_pixels=(
            None if raw_position_uncertainty is None else float(raw_position_uncertainty)
        ),
        supersedes_revision_id=(None if raw_supersedes_id is None else EntityId(raw_supersedes_id)),
        schema_version=version,
    )


def provenance_to_dict(provenance: Provenance) -> dict[str, Any]:
    return {
        "method_id": provenance.method_id,
        "implementation_id": provenance.implementation_id,
        "parent_ids": [str(parent_id) for parent_id in provenance.parent_ids],
        "implementation_version": provenance.implementation_version,
        "parameters": [
            {"name": parameter.name, "value": parameter.value}
            for parameter in provenance.parameters
        ],
        "created_at": provenance.created_at.isoformat(),
        "manual_history_id": (
            None if provenance.manual_history_id is None else str(provenance.manual_history_id)
        ),
        "uncertainty": _uncertainty_to_dict(provenance.uncertainty),
        "external_reference": provenance.external_reference,
    }


def provenance_from_dict(payload: Mapping[str, Any]) -> Provenance:
    raw_parent_ids = payload.get("parent_ids")
    raw_implementation_version = payload.get("implementation_version")
    raw_parameters = payload.get("parameters")
    raw_manual_history_id = payload.get("manual_history_id")
    raw_uncertainty = payload.get("uncertainty")
    raw_external_reference = payload.get("external_reference")
    if not isinstance(raw_parent_ids, list) or not all(
        isinstance(item, str) for item in raw_parent_ids
    ):
        raise ValueError("Provenance parent_ids must be a list of strings")
    if raw_implementation_version is not None and not isinstance(raw_implementation_version, str):
        raise ValueError("Provenance implementation_version must be a string or null")
    if not isinstance(raw_parameters, list):
        raise ValueError("Provenance parameters must be a list")
    if raw_manual_history_id is not None and not isinstance(raw_manual_history_id, str):
        raise ValueError("Provenance manual_history_id must be a string or null")
    if raw_uncertainty is not None and not isinstance(raw_uncertainty, Mapping):
        raise ValueError("Provenance uncertainty must be an object or null")
    if raw_external_reference is not None and not isinstance(raw_external_reference, str):
        raise ValueError("Provenance external_reference must be a string or null")
    return Provenance(
        method_id=_required_string(payload, "method_id"),
        implementation_id=_required_string(payload, "implementation_id"),
        parent_ids=tuple(EntityId(parent_id) for parent_id in raw_parent_ids),
        implementation_version=raw_implementation_version,
        parameters=_parameters_from_list(raw_parameters),
        created_at=datetime.fromisoformat(_required_string(payload, "created_at")),
        manual_history_id=(
            None if raw_manual_history_id is None else EntityId(raw_manual_history_id)
        ),
        uncertainty=(None if raw_uncertainty is None else _uncertainty_from_dict(raw_uncertainty)),
        external_reference=raw_external_reference,
    )


def uncertainty_to_dict(
    uncertainty: Uncertainty | UncertaintyV2,
) -> dict[str, Any]:
    result = _uncertainty_to_dict(uncertainty)
    assert result is not None
    return result


def uncertainty_from_dict(payload: Mapping[str, Any]) -> Uncertainty | UncertaintyV2:
    return _uncertainty_from_dict(payload)


def _source_fingerprint_to_dict(fingerprint: SourceFingerprint) -> dict[str, Any]:
    return {
        "sha256": fingerprint.sha256,
        "byte_size": fingerprint.byte_size,
        "modified_at": fingerprint.modified_at.isoformat(),
    }


def _pixel_point_to_dict(point: PixelPoint) -> dict[str, Any]:
    return {"x": point.x, "y": point.y}


def _point2d_to_dict(point: Point2D) -> dict[str, Any]:
    return {"x": point.x, "y": point.y}


def _pixel_point_from_dict(payload: Mapping[str, Any]) -> PixelPoint:
    return PixelPoint(
        x=_required_float(payload, "x"),
        y=_required_float(payload, "y"),
    )


def _point2d_from_dict(payload: Mapping[str, Any]) -> Point2D:
    return Point2D(
        x=_required_float(payload, "x"),
        y=_required_float(payload, "y"),
    )


def _boundary_support_interval_from_dict(
    payload: Mapping[str, Any],
) -> BoundarySupportInterval:
    return BoundarySupportInterval(
        start_coordinate=_required_float(payload, "start_coordinate"),
        end_coordinate=_required_float(payload, "end_coordinate"),
        unit=LengthUnit(_required_string(payload, "unit")),
        status=BoundarySupportStatus(_required_string(payload, "status")),
    )


def _contour_segment_evidence_from_dict(
    payload: Mapping[str, Any],
) -> ContourSegmentEvidence:
    return ContourSegmentEvidence(
        segment_index=_required_int(payload, "segment_index"),
        origin=ContourSegmentOrigin(_required_string(payload, "origin")),
        source_boundary_revision_id=_optional_entity_id(payload, "source_boundary_revision_id"),
    )


def _ensure_mapping(value: object, label: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be an object")
    return value


def _evidence_ref_to_dict(reference: EvidenceRef) -> dict[str, Any]:
    return {"kind": reference.kind.value, "evidence_id": str(reference.evidence_id)}


def _evidence_ref_from_dict(payload: Mapping[str, Any]) -> EvidenceRef:
    return EvidenceRef(
        kind=EvidenceKind(_required_string(payload, "kind")),
        evidence_id=EntityId(_required_string(payload, "evidence_id")),
    )


def _manual_edit_operation_to_dict(operation: ManualEditOperation) -> dict[str, Any]:
    return {
        "sequence": operation.sequence,
        "kind": operation.kind.value,
        "index": operation.index,
        "before": None if operation.before is None else _point2d_to_dict(operation.before),
        "after": None if operation.after is None else _point2d_to_dict(operation.after),
    }


def _manual_edit_operation_from_dict(payload: Any) -> ManualEditOperation:
    if not isinstance(payload, Mapping):
        raise ValueError("Manual edit operations must be objects")
    raw_before = payload.get("before")
    raw_after = payload.get("after")
    if raw_before is not None and not isinstance(raw_before, Mapping):
        raise ValueError("Manual edit before point must be an object or null")
    if raw_after is not None and not isinstance(raw_after, Mapping):
        raise ValueError("Manual edit after point must be an object or null")
    return ManualEditOperation(
        sequence=_required_int(payload, "sequence"),
        kind=ManualEditOperationKind(_required_string(payload, "kind")),
        index=_required_int(payload, "index"),
        before=None if raw_before is None else _point2d_from_dict(raw_before),
        after=None if raw_after is None else _point2d_from_dict(raw_after),
    )


def _parameters_from_list(payload: list[Any]) -> tuple[Parameter, ...]:
    parameters: list[Parameter] = []
    for raw_parameter in payload:
        if not isinstance(raw_parameter, Mapping):
            raise ValueError("Parameters must contain objects")
        value = raw_parameter.get("value")
        if not isinstance(value, str | int | float | bool | type(None)):
            raise ValueError("Parameter values must be scalar or null")
        parameters.append(Parameter(name=_required_string(raw_parameter, "name"), value=value))
    return tuple(parameters)


def _uncertainty_to_dict(
    uncertainty: Uncertainty | UncertaintyV2 | None,
) -> dict[str, Any] | None:
    if uncertainty is None:
        return None
    if isinstance(uncertainty, UncertaintyV2):
        return {
            "schema_version": uncertainty.schema_version,
            "confidence": uncertainty.confidence,
            "components": [
                {"name": item.name, "value": item.value, "unit": item.unit}
                for item in uncertainty.components
            ],
            "note": uncertainty.note,
        }
    return {
        "confidence": uncertainty.confidence,
        "standard_deviation": uncertainty.standard_deviation,
        "note": uncertainty.note,
    }


def _uncertainty_from_dict(payload: Mapping[str, Any]) -> Uncertainty | UncertaintyV2:
    if "schema_version" in payload:
        version = _required_int(payload, "schema_version")
        if version != UNCERTAINTY_V2_SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(f"Unsupported uncertainty version: {version}")
        raw_components = payload.get("components")
        raw_confidence = payload.get("confidence")
        raw_note = payload.get("note")
        if not isinstance(raw_components, list):
            raise ValueError("UncertaintyV2 components must be a list")
        if raw_confidence is not None and (
            isinstance(raw_confidence, bool) or not isinstance(raw_confidence, int | float)
        ):
            raise ValueError("UncertaintyV2 confidence must be a number or null")
        if raw_note is not None and not isinstance(raw_note, str):
            raise ValueError("UncertaintyV2 note must be a string or null")
        return UncertaintyV2(
            components=tuple(
                UncertaintyComponent(
                    name=_required_string(_ensure_mapping(item, "uncertainty component"), "name"),
                    value=_required_float(_ensure_mapping(item, "uncertainty component"), "value"),
                    unit=_required_string(_ensure_mapping(item, "uncertainty component"), "unit"),
                )
                for item in raw_components
            ),
            confidence=None if raw_confidence is None else float(raw_confidence),
            note=raw_note,
            schema_version=version,
        )
    raw_confidence = payload.get("confidence")
    raw_standard_deviation = payload.get("standard_deviation")
    raw_note = payload.get("note")
    if raw_confidence is not None and (
        isinstance(raw_confidence, bool) or not isinstance(raw_confidence, int | float)
    ):
        raise ValueError("Uncertainty confidence must be a number or null")
    if raw_standard_deviation is not None and (
        isinstance(raw_standard_deviation, bool)
        or not isinstance(raw_standard_deviation, int | float)
    ):
        raise ValueError("Uncertainty standard_deviation must be a number or null")
    if raw_note is not None and not isinstance(raw_note, str):
        raise ValueError("Uncertainty note must be a string or null")
    return Uncertainty(
        confidence=None if raw_confidence is None else float(raw_confidence),
        standard_deviation=(
            None if raw_standard_deviation is None else float(raw_standard_deviation)
        ),
        note=raw_note,
    )


def _source_fingerprint_from_dict(payload: Mapping[str, Any]) -> SourceFingerprint:
    return SourceFingerprint(
        sha256=_required_string(payload, "sha256"),
        byte_size=_required_int(payload, "byte_size"),
        modified_at=datetime.fromisoformat(_required_string(payload, "modified_at")),
    )


def _rasterisation_snapshot_to_dict(snapshot: RasterisationSnapshot) -> dict[str, Any]:
    return {
        "renderer_id": snapshot.renderer_id,
        "renderer_version": snapshot.renderer_version,
        "resolution_x_dpi": snapshot.resolution_x_dpi,
        "resolution_y_dpi": snapshot.resolution_y_dpi,
        "raster_to_page": {
            "xx": snapshot.raster_to_page.xx,
            "xy": snapshot.raster_to_page.xy,
            "yx": snapshot.raster_to_page.yx,
            "yy": snapshot.raster_to_page.yy,
            "tx": snapshot.raster_to_page.tx,
            "ty": snapshot.raster_to_page.ty,
        },
        "parameters": [
            {"name": parameter.name, "value": parameter.value} for parameter in snapshot.parameters
        ],
    }


def _rasterisation_snapshot_from_dict(payload: Mapping[str, Any]) -> RasterisationSnapshot:
    raw_transform = payload.get("raster_to_page")
    raw_parameters = payload.get("parameters")
    if not isinstance(raw_transform, Mapping):
        raise ValueError("Rasterisation raster_to_page must be an object")
    if not isinstance(raw_parameters, list):
        raise ValueError("Rasterisation parameters must be a list")
    parameters: list[Parameter] = []
    for raw_parameter in raw_parameters:
        if not isinstance(raw_parameter, Mapping):
            raise ValueError("Rasterisation parameters must contain objects")
        value = raw_parameter.get("value")
        if not isinstance(value, str | int | float | bool | type(None)):
            raise ValueError("Rasterisation parameter values must be scalar or null")
        parameters.append(Parameter(name=_required_string(raw_parameter, "name"), value=value))
    return RasterisationSnapshot(
        renderer_id=_required_string(payload, "renderer_id"),
        renderer_version=_required_string(payload, "renderer_version"),
        resolution_x_dpi=_required_float(payload, "resolution_x_dpi"),
        resolution_y_dpi=_required_float(payload, "resolution_y_dpi"),
        raster_to_page=AffineTransform2D(
            xx=_required_float(raw_transform, "xx"),
            xy=_required_float(raw_transform, "xy"),
            yx=_required_float(raw_transform, "yx"),
            yy=_required_float(raw_transform, "yy"),
            tx=_required_float(raw_transform, "tx"),
            ty=_required_float(raw_transform, "ty"),
        ),
        parameters=tuple(parameters),
    )


def _required_string(payload: Mapping[str, Any], field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    return value


def _required_mapping(payload: Mapping[str, Any], field: str) -> Mapping[str, Any]:
    value = payload.get(field)
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be an object")
    return value


def _required_lifecycle_version(payload: Mapping[str, Any]) -> int:
    version = _required_int(payload, "schema_version")
    if version != PROFILE_LIFECYCLE_SCHEMA_VERSION:
        raise UnsupportedSchemaVersionError(
            f"Unsupported profile lifecycle schema version: {version}"
        )
    return version


def _entity_id_to_value(entity_id: EntityId | None) -> str | None:
    return None if entity_id is None else str(entity_id)


def _optional_entity_id(payload: Mapping[str, Any], field: str) -> EntityId | None:
    value = payload.get(field)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string or null")
    return EntityId(value)


def _required_int(payload: Mapping[str, Any], field: str) -> int:
    value = payload.get(field)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} must be an integer")
    return value


def _required_float(payload: Mapping[str, Any], field: str) -> float:
    value = payload.get(field)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{field} must be a number")
    return float(value)
