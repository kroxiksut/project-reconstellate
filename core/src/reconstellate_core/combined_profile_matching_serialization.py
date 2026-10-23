"""Canonical mappings for combined-profile matching entities."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from reconstellate_core.combined_profile_matching import (
    CombinedContextComponent,
    CombinedPartFit,
    CombinedProfileFitResult,
    CombinedProfileGroupRequest,
    CombinedProfileInput,
    CombinedProfileMatchHypothesis,
    CombinedProfilePairReview,
    MaterialSectionPolicy,
    PlacedProfileInput,
    PlacementRole,
    PlacementValidationState,
    ProfilePlacementAlternative,
    UnobservedProfileGap,
)
from reconstellate_core.combined_profile_workflow import CombinedReviewStatus
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting_serialization import (
    profile_interval_from_dict,
    profile_interval_to_dict,
    rigid_transform2d_from_dict,
    rigid_transform2d_to_dict,
    surface_fit_metrics_from_dict,
    surface_fit_metrics_to_dict,
)
from reconstellate_core.profile_lifecycle import EvidenceKind
from reconstellate_core.provenance import Uncertainty
from reconstellate_core.serialization import provenance_from_dict, provenance_to_dict
from reconstellate_core.units import LengthUnit


def _required(payload: Mapping[str, Any], name: str, expected: type) -> Any:
    value = payload.get(name)
    if not isinstance(value, expected):
        raise ValueError(f"{name} must be {expected.__name__}")
    return value


def _uncertainty_to_dict(value: Uncertainty) -> dict[str, Any]:
    return {
        "confidence": value.confidence,
        "standard_deviation": value.standard_deviation,
        "note": value.note,
    }


def _uncertainty_from_dict(payload: Mapping[str, Any]) -> Uncertainty:
    note = payload.get("note")
    if note is not None and not isinstance(note, str):
        raise ValueError("Uncertainty note must be a string or null")
    return Uncertainty(
        confidence=payload.get("confidence"),
        standard_deviation=payload.get("standard_deviation"),
        note=note,
    )


def _input_to_dict(value: CombinedProfileInput) -> dict[str, Any]:
    return {
        "profile_id": str(value.profile_id),
        "profile_revision_id": str(value.profile_revision_id),
        "evidence_id": str(value.evidence_id),
        "evidence_kind": value.evidence_kind.value,
        "coordinate_frame_id": str(value.coordinate_frame_id),
        "axis_revision_id": (
            None if value.axis_revision_id is None else str(value.axis_revision_id)
        ),
        "calibration_revision_id": (
            None if value.calibration_revision_id is None else str(value.calibration_revision_id)
        ),
        "unit": value.unit.value,
        "material_section_policy": value.material_section_policy.value,
        "provenance": provenance_to_dict(value.provenance),
        "axis_to_rim_cap": value.axis_to_rim_cap,
    }


def _optional_id(payload: Mapping[str, Any], name: str) -> EntityId | None:
    value = payload.get(name)
    if value is not None and not isinstance(value, str):
        raise ValueError(f"{name} must be a string or null")
    return None if value is None else EntityId(value)


def _input_from_dict(payload: Mapping[str, Any]) -> CombinedProfileInput:
    return CombinedProfileInput(
        profile_id=EntityId(_required(payload, "profile_id", str)),
        profile_revision_id=EntityId(_required(payload, "profile_revision_id", str)),
        evidence_id=EntityId(_required(payload, "evidence_id", str)),
        evidence_kind=EvidenceKind(_required(payload, "evidence_kind", str)),
        coordinate_frame_id=EntityId(_required(payload, "coordinate_frame_id", str)),
        axis_revision_id=_optional_id(payload, "axis_revision_id"),
        calibration_revision_id=_optional_id(payload, "calibration_revision_id"),
        unit=LengthUnit(_required(payload, "unit", str)),
        material_section_policy=MaterialSectionPolicy(
            _required(payload, "material_section_policy", str)
        ),
        provenance=provenance_from_dict(_required(payload, "provenance", dict)),
        axis_to_rim_cap=_required(payload, "axis_to_rim_cap", bool),
    )


def combined_profile_group_to_dict(value: CombinedProfileGroupRequest) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "inputs": [_input_to_dict(item) for item in value.inputs],
        "relationship_basis": value.relationship_basis,
        "idempotency_key": value.idempotency_key,
        "actor_id": value.actor_id,
        "created_at": value.created_at.isoformat(),
    }


def combined_profile_group_from_dict(
    payload: Mapping[str, Any],
) -> CombinedProfileGroupRequest:
    inputs = _required(payload, "inputs", list)
    if any(not isinstance(value, Mapping) for value in inputs):
        raise ValueError("Combined inputs must contain objects")
    return CombinedProfileGroupRequest(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        inputs=tuple(_input_from_dict(value) for value in inputs),
        relationship_basis=_required(payload, "relationship_basis", str),
        idempotency_key=_required(payload, "idempotency_key", str),
        actor_id=_required(payload, "actor_id", str),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def _placed_to_dict(value: PlacedProfileInput) -> dict[str, Any]:
    return {
        "profile_revision_id": str(value.profile_revision_id),
        "transform": rigid_transform2d_to_dict(value.transform),
        "role": value.role.value,
        "order": value.order,
        "uncertainty": _uncertainty_to_dict(value.uncertainty),
        "provenance": provenance_to_dict(value.provenance),
        "manual_history_id": (
            None if value.manual_history_id is None else str(value.manual_history_id)
        ),
    }


def _placed_from_dict(payload: Mapping[str, Any]) -> PlacedProfileInput:
    return PlacedProfileInput(
        profile_revision_id=EntityId(_required(payload, "profile_revision_id", str)),
        transform=rigid_transform2d_from_dict(_required(payload, "transform", dict)),
        role=PlacementRole(_required(payload, "role", str)),
        order=int(_required(payload, "order", int)),
        uncertainty=_uncertainty_from_dict(_required(payload, "uncertainty", dict)),
        provenance=provenance_from_dict(_required(payload, "provenance", dict)),
        manual_history_id=_optional_id(payload, "manual_history_id"),
    )


def _gap_to_dict(value: UnobservedProfileGap) -> dict[str, Any]:
    return {
        "id": str(value.id),
        "lower_profile_revision_id": str(value.lower_profile_revision_id),
        "upper_profile_revision_id": str(value.upper_profile_revision_id),
        "start_height": value.start_height,
        "end_height": value.end_height,
        "excluded_from_fit": value.excluded_from_fit,
    }


def _gap_from_dict(payload: Mapping[str, Any]) -> UnobservedProfileGap:
    return UnobservedProfileGap(
        id=EntityId(_required(payload, "id", str)),
        lower_profile_revision_id=EntityId(_required(payload, "lower_profile_revision_id", str)),
        upper_profile_revision_id=EntityId(_required(payload, "upper_profile_revision_id", str)),
        start_height=float(payload["start_height"]),
        end_height=float(payload["end_height"]),
        excluded_from_fit=_required(payload, "excluded_from_fit", bool),
    )


def profile_placement_alternative_to_dict(
    value: ProfilePlacementAlternative,
) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "group_request_id": str(value.group_request_id),
        "common_frame_id": str(value.common_frame_id),
        "placements": [_placed_to_dict(item) for item in value.placements],
        "gaps": [_gap_to_dict(item) for item in value.gaps],
        "validation_state": value.validation_state.value,
        "warnings": list(value.warnings),
        "provenance": provenance_to_dict(value.provenance),
        "created_at": value.created_at.isoformat(),
        "constraint_snapshot_id": (
            None if value.constraint_snapshot_id is None else str(value.constraint_snapshot_id)
        ),
    }


def profile_placement_alternative_from_dict(
    payload: Mapping[str, Any],
) -> ProfilePlacementAlternative:
    placements = _required(payload, "placements", list)
    gaps = _required(payload, "gaps", list)
    warnings = _required(payload, "warnings", list)
    if any(not isinstance(value, Mapping) for value in (*placements, *gaps)):
        raise ValueError("Placement inputs and gaps must contain objects")
    if any(not isinstance(value, str) for value in warnings):
        raise ValueError("Placement warnings must contain strings")
    return ProfilePlacementAlternative(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        group_request_id=EntityId(_required(payload, "group_request_id", str)),
        common_frame_id=EntityId(_required(payload, "common_frame_id", str)),
        placements=tuple(_placed_from_dict(value) for value in placements),
        gaps=tuple(_gap_from_dict(value) for value in gaps),
        validation_state=PlacementValidationState(_required(payload, "validation_state", str)),
        warnings=tuple(warnings),
        provenance=provenance_from_dict(_required(payload, "provenance", dict)),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
        constraint_snapshot_id=_optional_id(payload, "constraint_snapshot_id"),
    )


def _part_fit_to_dict(value: CombinedPartFit) -> dict[str, Any]:
    return {
        "profile_revision_id": str(value.profile_revision_id),
        "transform": rigid_transform2d_to_dict(value.transform),
        "reference_interval": profile_interval_to_dict(value.reference_interval),
        "metrics": [surface_fit_metrics_to_dict(item) for item in value.metrics],
        "geometry_score": value.geometry_score,
        "uncertainty": _uncertainty_to_dict(value.uncertainty),
        "warnings": list(value.warnings),
    }


def _part_fit_from_dict(payload: Mapping[str, Any]) -> CombinedPartFit:
    metrics = _required(payload, "metrics", list)
    warnings = _required(payload, "warnings", list)
    if any(not isinstance(value, Mapping) for value in metrics):
        raise ValueError("Per-input metrics must contain objects")
    if any(not isinstance(value, str) for value in warnings):
        raise ValueError("Per-input warnings must contain strings")
    return CombinedPartFit(
        profile_revision_id=EntityId(_required(payload, "profile_revision_id", str)),
        transform=rigid_transform2d_from_dict(_required(payload, "transform", dict)),
        reference_interval=profile_interval_from_dict(
            _required(payload, "reference_interval", dict)
        ),
        metrics=tuple(surface_fit_metrics_from_dict(value) for value in metrics),
        geometry_score=float(payload["geometry_score"]),
        uncertainty=_uncertainty_from_dict(_required(payload, "uncertainty", dict)),
        warnings=tuple(warnings),
    )


def combined_profile_fit_to_dict(value: CombinedProfileFitResult) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "placement_alternative_id": str(value.placement_alternative_id),
        "reference_profile_id": str(value.reference_profile_id),
        "reference_profile_revision_id": str(value.reference_profile_revision_id),
        "part_fits": [_part_fit_to_dict(item) for item in value.part_fits],
        "combined_geometry_score": value.combined_geometry_score,
        "warnings": list(value.warnings),
        "provenance": provenance_to_dict(value.provenance),
        "created_at": value.created_at.isoformat(),
    }


def combined_profile_fit_from_dict(
    payload: Mapping[str, Any],
) -> CombinedProfileFitResult:
    parts = _required(payload, "part_fits", list)
    warnings = _required(payload, "warnings", list)
    if any(not isinstance(value, Mapping) for value in parts):
        raise ValueError("Combined part fits must contain objects")
    if any(not isinstance(value, str) for value in warnings):
        raise ValueError("Combined fit warnings must contain strings")
    return CombinedProfileFitResult(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        placement_alternative_id=EntityId(_required(payload, "placement_alternative_id", str)),
        reference_profile_id=EntityId(_required(payload, "reference_profile_id", str)),
        reference_profile_revision_id=EntityId(
            _required(payload, "reference_profile_revision_id", str)
        ),
        part_fits=tuple(_part_fit_from_dict(value) for value in parts),
        combined_geometry_score=float(payload["combined_geometry_score"]),
        warnings=tuple(warnings),
        provenance=provenance_from_dict(_required(payload, "provenance", dict)),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
    )


def combined_profile_pair_review_to_dict(
    value: CombinedProfilePairReview,
) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "revision_id": str(value.revision_id),
        "revision": value.revision,
        "supersedes_revision_id": (
            None if value.supersedes_revision_id is None else str(value.supersedes_revision_id)
        ),
        "combined_fit_result_id": str(value.combined_fit_result_id),
        "status": value.status.value,
        "actor_id": value.actor_id,
        "created_at": value.created_at.isoformat(),
        "researcher_confidence": value.researcher_confidence,
        "decision_note": value.decision_note,
    }


def combined_profile_pair_review_from_dict(
    payload: Mapping[str, Any],
) -> CombinedProfilePairReview:
    confidence = payload.get("researcher_confidence")
    return CombinedProfilePairReview(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        revision_id=EntityId(_required(payload, "revision_id", str)),
        revision=int(_required(payload, "revision", int)),
        supersedes_revision_id=_optional_id(payload, "supersedes_revision_id"),
        combined_fit_result_id=EntityId(_required(payload, "combined_fit_result_id", str)),
        status=CombinedReviewStatus(_required(payload, "status", str)),
        actor_id=_required(payload, "actor_id", str),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
        researcher_confidence=None if confidence is None else float(confidence),
        decision_note=payload.get("decision_note"),
    )


def combined_profile_hypothesis_to_dict(
    value: CombinedProfileMatchHypothesis,
) -> dict[str, Any]:
    return {
        "schema_version": value.schema_version,
        "id": str(value.id),
        "combined_fit_result_id": str(value.combined_fit_result_id),
        "review_revision_id": str(value.review_revision_id),
        "placement_alternative_id": str(value.placement_alternative_id),
        "reference_profile_id": str(value.reference_profile_id),
        "reference_profile_revision_id": str(value.reference_profile_revision_id),
        "input_profile_revision_ids": [str(item) for item in value.input_profile_revision_ids],
        "part_fits": [_part_fit_to_dict(item) for item in value.part_fits],
        "combined_geometry_score": value.combined_geometry_score,
        "search_context_id": str(value.search_context_id),
        "archaeological_context_revision_ids": [
            str(item) for item in value.archaeological_context_revision_ids
        ],
        "context_components": [
            {
                "name": item.name,
                "score": item.score,
                "explanation": item.explanation,
            }
            for item in value.context_components
        ],
        "fit_backend_id": value.fit_backend_id,
        "fit_backend_version": value.fit_backend_version,
        "provenance": provenance_to_dict(value.provenance),
        "idempotency_key": value.idempotency_key,
        "actor_id": value.actor_id,
        "created_at": value.created_at.isoformat(),
        "researcher_confidence": value.researcher_confidence,
        "decision_note": value.decision_note,
    }


def combined_profile_hypothesis_from_dict(
    payload: Mapping[str, Any],
) -> CombinedProfileMatchHypothesis:
    input_ids = _required(payload, "input_profile_revision_ids", list)
    context_ids = _required(payload, "archaeological_context_revision_ids", list)
    parts = _required(payload, "part_fits", list)
    components = _required(payload, "context_components", list)
    if any(not isinstance(value, str) for value in (*input_ids, *context_ids)):
        raise ValueError("Combined hypothesis ids must be strings")
    if any(not isinstance(value, Mapping) for value in (*parts, *components)):
        raise ValueError("Combined hypothesis parts/components must contain objects")
    confidence = payload.get("researcher_confidence")
    return CombinedProfileMatchHypothesis(
        schema_version=int(_required(payload, "schema_version", int)),
        id=EntityId(_required(payload, "id", str)),
        combined_fit_result_id=EntityId(_required(payload, "combined_fit_result_id", str)),
        review_revision_id=EntityId(_required(payload, "review_revision_id", str)),
        placement_alternative_id=EntityId(_required(payload, "placement_alternative_id", str)),
        reference_profile_id=EntityId(_required(payload, "reference_profile_id", str)),
        reference_profile_revision_id=EntityId(
            _required(payload, "reference_profile_revision_id", str)
        ),
        input_profile_revision_ids=tuple(EntityId(value) for value in input_ids),
        part_fits=tuple(_part_fit_from_dict(value) for value in parts),
        combined_geometry_score=float(payload["combined_geometry_score"]),
        search_context_id=EntityId(_required(payload, "search_context_id", str)),
        archaeological_context_revision_ids=tuple(EntityId(value) for value in context_ids),
        context_components=tuple(
            CombinedContextComponent(
                name=_required(value, "name", str),
                score=value.get("score"),
                explanation=_required(value, "explanation", str),
            )
            for value in components
        ),
        fit_backend_id=_required(payload, "fit_backend_id", str),
        fit_backend_version=_required(payload, "fit_backend_version", str),
        provenance=provenance_from_dict(_required(payload, "provenance", dict)),
        idempotency_key=_required(payload, "idempotency_key", str),
        actor_id=_required(payload, "actor_id", str),
        created_at=datetime.fromisoformat(_required(payload, "created_at", str)),
        researcher_confidence=None if confidence is None else float(confidence),
        decision_note=payload.get("decision_note"),
    )
