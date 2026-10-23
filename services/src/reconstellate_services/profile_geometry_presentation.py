"""Presentation contracts for distinct observed, approximated and inferred geometry."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from reconstellate_core.geometry2d import CurveChain2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_approximation import (
    ExtrapolatedSegment,
    ProfileApproximationAlternative,
)


class ProfileGeometryLayerKind(StrEnum):
    OBSERVED = "observed"
    APPROXIMATED = "approximated"
    INFERRED = "inferred"


@dataclass(frozen=True, slots=True)
class ProfileGeometryLayer:
    id: EntityId
    kind: ProfileGeometryLayerKind
    curves: tuple[CurveChain2D, ...]
    source_entity_id: EntityId
    editable: bool
    line_style: str

    def __post_init__(self) -> None:
        if not self.curves:
            raise ValueError("Profile geometry layer requires at least one curve")
        if self.kind is not ProfileGeometryLayerKind.OBSERVED and self.editable:
            raise ValueError("Derived profile geometry layers must be read-only")
        if not self.line_style.strip():
            raise ValueError("Profile geometry layer requires a line style")


@dataclass(frozen=True, slots=True)
class ProfileGeometryPresentation:
    observed: ProfileGeometryLayer
    approximated: ProfileGeometryLayer | None
    inferred: ProfileGeometryLayer | None

    def __post_init__(self) -> None:
        if self.observed.kind is not ProfileGeometryLayerKind.OBSERVED:
            raise ValueError("Observed presentation layer has the wrong kind")
        if (
            self.approximated is not None
            and self.approximated.kind is not ProfileGeometryLayerKind.APPROXIMATED
        ):
            raise ValueError("Approximated presentation layer has the wrong kind")
        if (
            self.inferred is not None
            and self.inferred.kind is not ProfileGeometryLayerKind.INFERRED
        ):
            raise ValueError("Inferred presentation layer has the wrong kind")


class ProfileGeometryPresentationService:
    """Project immutable domain geometry into visually distinct editor layers."""

    def create(
        self,
        observed_id: EntityId,
        observed_curves: tuple[CurveChain2D, ...],
        alternative: ProfileApproximationAlternative | None = None,
    ) -> ProfileGeometryPresentation:
        observed = ProfileGeometryLayer(
            id=observed_id,
            kind=ProfileGeometryLayerKind.OBSERVED,
            curves=observed_curves,
            source_entity_id=observed_id,
            editable=True,
            line_style="solid",
        )
        approximated = None
        inferred = None
        if alternative is not None:
            approximated = ProfileGeometryLayer(
                id=alternative.id,
                kind=ProfileGeometryLayerKind.APPROXIMATED,
                curves=(alternative.outer, alternative.inner),
                source_entity_id=alternative.request_id,
                editable=False,
                line_style="dash",
            )
            inferred_curves = tuple(
                item.geometry for item in _ordered_extrapolations(alternative.extrapolated_segments)
            )
            if inferred_curves:
                inferred = ProfileGeometryLayer(
                    id=alternative.id,
                    kind=ProfileGeometryLayerKind.INFERRED,
                    curves=inferred_curves,
                    source_entity_id=alternative.id,
                    editable=False,
                    line_style="dot",
                )
        return ProfileGeometryPresentation(observed, approximated, inferred)


def _ordered_extrapolations(
    segments: tuple[ExtrapolatedSegment, ...],
) -> tuple[ExtrapolatedSegment, ...]:
    return tuple(sorted(segments, key=lambda item: (item.role.value, not item.at_start)))
