"""Application services for non-contacting fragment-placement hypotheses."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from math import cos, sin
from typing import Protocol

from reconstellate_core.alignment import AlignmentContextKind, AlignmentContextProjection
from reconstellate_core.fragment_placement import (
    CommonReferenceFrame,
    FragmentPlacement,
    PlacementConstraint,
    PlacementInterval,
    PlacementMethod,
    PlacementOriginPolicy,
    PlacementPolicySnapshot,
    PlacementProposal,
    PlacementRank,
    PlacementResidual,
    PlacementSetEvaluation,
    PlacementStatus,
)
from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.geometry3d_ops import add, multiply_quaternions, scale
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_match_review import ProfileMatchHypothesis
from reconstellate_core.provenance import Provenance, Uncertainty
from reconstellate_core.units import LengthUnit


class PlacementBackend(Protocol):
    backend_id: str
    backend_version: str

    def propose(
        self,
        subject_entity_id: EntityId,
        subject_revision_id: EntityId,
        orientation_revision_id: EntityId,
        common_frame: CommonReferenceFrame,
        policy: PlacementPolicySnapshot,
    ) -> tuple[PlacementProposal, ...]: ...


class FragmentPlacementService:
    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def create_common_frame(
        self,
        coordinate_frame_id: EntityId,
        origin: Point3D,
        vertical_axis: Point3D,
        radial_axis: Point3D,
        length_unit: LengthUnit,
        evidence_ids: tuple[EntityId, ...],
    ) -> CommonReferenceFrame:
        now = self._clock()
        return CommonReferenceFrame(
            self._id_factory(),
            self._id_factory(),
            coordinate_frame_id,
            origin,
            vertical_axis,
            radial_axis,
            length_unit,
            Provenance(
                "fragment-placement.common-frame",
                "reconstellate-fragment-placement",
                parent_ids=tuple(sorted({coordinate_frame_id, *evidence_ids}, key=str)),
                implementation_version="1.0",
                created_at=now,
            ),
            now,
        )

    def create_policy(
        self,
        constraints: tuple[PlacementConstraint, ...],
        *,
        method_id: str = "fragment-placement.policy",
    ) -> PlacementPolicySnapshot:
        ordered = tuple(sorted(constraints, key=lambda item: str(item.id)))
        now = self._clock()
        return PlacementPolicySnapshot(
            self._id_factory(),
            ordered,
            Provenance(
                method_id,
                "reconstellate-fragment-placement",
                parent_ids=tuple(item.id for item in ordered),
                implementation_version="1.0",
                created_at=now,
            ),
            now,
        )

    def from_alignment_preview(
        self,
        subject_entity_id: EntityId,
        subject_revision_id: EntityId,
        orientation_revision_id: EntityId,
        common_frame: CommonReferenceFrame,
        policy: PlacementPolicySnapshot,
        alignment: AlignmentContextProjection,
        *,
        origin_policy: PlacementOriginPolicy,
        confidence: float,
        uncertainty: Uncertainty,
    ) -> FragmentPlacement:
        if alignment.context_kind is not AlignmentContextKind.FRAGMENT_PLACEMENT:
            raise ValueError("Manual placement requires fragment-placement alignment context")
        if alignment.context_parent_id != subject_revision_id:
            raise ValueError("Placement alignment does not reference the subject revision")
        return self._build(
            self._id_factory(),
            1,
            None,
            subject_entity_id,
            subject_revision_id,
            orientation_revision_id,
            common_frame,
            alignment.transform,
            PlacementMethod.MANUAL,
            origin_policy,
            policy,
            None,
            None,
            None,
            None,
            (),
            confidence,
            uncertainty,
            PlacementStatus.CANDIDATE,
            (alignment.id,),
            "fragment-placement.manual-alignment",
        )

    def from_backend(
        self,
        subject_entity_id: EntityId,
        subject_revision_id: EntityId,
        orientation_revision_id: EntityId,
        common_frame: CommonReferenceFrame,
        policy: PlacementPolicySnapshot,
        backend: PlacementBackend,
    ) -> tuple[FragmentPlacement, ...]:
        proposals = backend.propose(
            subject_entity_id,
            subject_revision_id,
            orientation_revision_id,
            common_frame,
            policy,
        )
        return tuple(
            self._build(
                self._id_factory(),
                1,
                None,
                subject_entity_id,
                subject_revision_id,
                orientation_revision_id,
                common_frame,
                proposal.transform,
                PlacementMethod.CONSTRAINT_BACKEND,
                PlacementOriginPolicy.ALIGN_SELECTED_ANCHOR,
                policy,
                None,
                None,
                None,
                None,
                proposal.residuals,
                proposal.confidence,
                proposal.uncertainty,
                PlacementStatus.CANDIDATE,
                (),
                "fragment-placement.constraint-backend",
                backend_id=proposal.backend_id,
                backend_version=proposal.backend_version,
            )
            for proposal in proposals
        )

    def from_profile_match(
        self,
        subject_entity_id: EntityId,
        subject_revision_id: EntityId,
        orientation_revision_id: EntityId,
        orientation_transform: Transform3D,
        common_frame: CommonReferenceFrame,
        policy: PlacementPolicySnapshot,
        hypothesis: ProfileMatchHypothesis,
        *,
        height_interval: PlacementInterval,
        radius_interval: PlacementInterval,
    ) -> FragmentPlacement:
        if orientation_transform.target_frame_id != common_frame.coordinate_frame_id:
            raise ValueError("Orientation transform must target the common coordinate frame")
        radial_delta = scale(common_frame.radial_axis, hypothesis.transform.translation_x)
        vertical_delta = scale(
            common_frame.vertical_axis,
            hypothesis.reference_height_offset + hypothesis.transform.translation_y,
        )
        angle = hypothesis.transform.rotation_radians / 2.0
        axis = common_frame.vertical_axis
        profile_rotation = Quaternion(
            cos(angle), axis.x * sin(angle), axis.y * sin(angle), axis.z * sin(angle)
        )
        placed_transform = Transform3D(
            self._id_factory(),
            orientation_transform.source_frame_id,
            common_frame.coordinate_frame_id,
            add(orientation_transform.translation, add(radial_delta, vertical_delta)),
            multiply_quaternions(profile_rotation, orientation_transform.rotation),
        )
        return self._build(
            self._id_factory(),
            1,
            None,
            subject_entity_id,
            subject_revision_id,
            orientation_revision_id,
            common_frame,
            placed_transform,
            PlacementMethod.PROFILE_MATCH,
            PlacementOriginPolicy.PROFILE_DERIVED,
            policy,
            height_interval,
            radius_interval,
            hypothesis.id,
            hypothesis.target_profile_revision_id,
            (),
            hypothesis.algorithmic_score,
            hypothesis.algorithmic_uncertainty,
            PlacementStatus.CANDIDATE,
            (hypothesis.review_revision_id, orientation_transform.id),
            "fragment-placement.profile-match",
        )

    def decide(
        self,
        placement: FragmentPlacement,
        status: PlacementStatus,
        manual_history_id: EntityId,
    ) -> FragmentPlacement:
        if status is PlacementStatus.CANDIDATE:
            raise ValueError("Placement decision cannot reset status to candidate")
        now = self._clock()
        parent_ids = tuple(
            sorted(
                {
                    *placement.provenance.parent_ids,
                    placement.revision_id,
                },
                key=str,
            )
        )
        return replace(
            placement,
            revision_id=self._id_factory(),
            revision=placement.revision + 1,
            supersedes_revision_id=placement.revision_id,
            status=status,
            provenance=Provenance(
                "fragment-placement.decision",
                "reconstellate-fragment-placement",
                parent_ids=parent_ids,
                implementation_version="1.0",
                created_at=now,
                manual_history_id=manual_history_id,
                uncertainty=placement.uncertainty,
            ),
            created_at=now,
        )

    def evaluate_set(
        self,
        common_frame: CommonReferenceFrame,
        placements: tuple[FragmentPlacement, ...],
    ) -> PlacementSetEvaluation:
        if len(placements) < 2:
            raise ValueError("Joint placement evaluation requires at least two fragments")
        if any(item.common_frame_revision_id != common_frame.revision_id for item in placements):
            raise ValueError("Joint placements must use one common-frame revision")
        overlap_ids: set[EntityId] = set()
        ordered = sorted(
            placements,
            key=lambda item: (
                float("inf") if item.height_interval is None else item.height_interval.minimum,
                str(item.id),
            ),
        )
        for first, second in zip(ordered, ordered[1:]):
            if first.height_interval is None or second.height_interval is None:
                continue
            if first.height_interval.maximum > second.height_interval.minimum:
                overlap_ids.update((first.id, second.id))
        scored = []
        for placement in placements:
            reasons = [
                f"violated:{item.name}" for item in placement.residuals if not item.satisfied
            ]
            if placement.id in overlap_ids:
                reasons.append("vertical_interval_overlap")
            thickness = next(
                (item for item in placement.residuals if item.name == "thickness_continuity"),
                None,
            )
            penalty = 0.1 * len(reasons)
            if thickness is not None and thickness.tolerance > 0.0:
                penalty += min(0.25, 0.25 * thickness.value / thickness.tolerance)
            scored.append((max(0.0, placement.confidence - penalty), placement, reasons))
        scored.sort(key=lambda item: (-item[0], str(item[1].id)))
        ranks = tuple(
            PlacementRank(item.id, rank, score, tuple(sorted(set(reasons))))
            for rank, (score, item, reasons) in enumerate(scored, start=1)
        )
        now = self._clock()
        provenance = Provenance(
            "fragment-placement.joint-ranking",
            "reconstellate-fragment-placement",
            parent_ids=(common_frame.revision_id, *(item.revision_id for item in placements)),
            implementation_version="1.0",
            created_at=now,
        )
        return PlacementSetEvaluation(
            self._id_factory(), common_frame.revision_id, ranks, provenance, now
        )

    def _build(
        self,
        placement_id: EntityId,
        revision: int,
        predecessor: EntityId | None,
        subject_entity_id: EntityId,
        subject_revision_id: EntityId,
        orientation_revision_id: EntityId,
        common_frame: CommonReferenceFrame,
        transform: Transform3D,
        method: PlacementMethod,
        origin_policy: PlacementOriginPolicy,
        policy: PlacementPolicySnapshot,
        height_interval: PlacementInterval | None,
        radius_interval: PlacementInterval | None,
        profile_match_hypothesis_id: EntityId | None,
        profile_revision_id: EntityId | None,
        residuals: tuple[PlacementResidual, ...],
        confidence: float,
        uncertainty: Uncertainty,
        status: PlacementStatus,
        extra_parents: tuple[EntityId, ...],
        method_id: str,
        *,
        backend_id: str = "reconstellate-fragment-placement",
        backend_version: str = "1.0",
    ) -> FragmentPlacement:
        required = {
            subject_revision_id,
            orientation_revision_id,
            common_frame.revision_id,
            transform.id,
            policy.id,
            *extra_parents,
        }
        if profile_match_hypothesis_id is not None:
            assert profile_revision_id is not None
            required.update((profile_match_hypothesis_id, profile_revision_id))
        now = self._clock()
        return FragmentPlacement(
            placement_id,
            self._id_factory(),
            revision,
            predecessor,
            subject_entity_id,
            subject_revision_id,
            orientation_revision_id,
            common_frame.id,
            common_frame.revision_id,
            common_frame.coordinate_frame_id,
            transform,
            method,
            origin_policy,
            policy.id,
            height_interval,
            radius_interval,
            profile_match_hypothesis_id,
            profile_revision_id,
            tuple(sorted(residuals, key=lambda item: item.name)),
            confidence,
            uncertainty,
            status,
            Provenance(
                method_id,
                backend_id,
                parent_ids=tuple(sorted(required, key=str)),
                implementation_version=backend_version,
                uncertainty=uncertainty,
                created_at=now,
            ),
            now,
        )
