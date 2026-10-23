"""Reproducibility and uncertainty contracts for derived entities."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from math import isfinite

from reconstellate_core.identifiers import EntityId

ScalarParameter = str | int | float | bool | None
UNCERTAINTY_V2_SCHEMA_VERSION = 2


@dataclass(frozen=True, slots=True)
class Parameter:
    name: str
    value: ScalarParameter

    def __post_init__(self) -> None:
        if not self.name or self.name.isspace():
            raise ValueError("Parameter name must not be empty")
        if isinstance(self.value, float) and not isfinite(self.value):
            raise ValueError("Floating-point parameter values must be finite")


@dataclass(frozen=True, slots=True)
class Uncertainty:
    confidence: float | None = None
    standard_deviation: float | None = None
    note: str | None = None

    def __post_init__(self) -> None:
        if self.confidence is not None and not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Confidence must be between 0 and 1")
        if self.standard_deviation is not None:
            if not isfinite(self.standard_deviation) or self.standard_deviation < 0.0:
                raise ValueError("Standard deviation must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class UncertaintyComponent:
    name: str
    value: float
    unit: str

    def __post_init__(self) -> None:
        if not self.name or self.name.isspace():
            raise ValueError("Uncertainty component name must not be empty")
        if not isfinite(self.value) or self.value < 0.0:
            raise ValueError("Uncertainty component value must be finite and non-negative")
        if not self.unit or self.unit.isspace():
            raise ValueError("Uncertainty component unit must not be empty")


@dataclass(frozen=True, slots=True)
class UncertaintyV2:
    components: tuple[UncertaintyComponent, ...]
    confidence: float | None = None
    note: str | None = None
    schema_version: int = UNCERTAINTY_V2_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != UNCERTAINTY_V2_SCHEMA_VERSION:
            raise ValueError(f"Unsupported UncertaintyV2 schema version: {self.schema_version}")
        if not self.components:
            raise ValueError("UncertaintyV2 requires typed components")
        names = tuple(component.name for component in self.components)
        if len(names) != len(set(names)):
            raise ValueError("UncertaintyV2 component names must be unique")
        if self.confidence is not None and not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Confidence must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class Provenance:
    """Immutable record of how a derived entity was produced."""

    method_id: str
    implementation_id: str
    parent_ids: tuple[EntityId, ...] = ()
    implementation_version: str | None = None
    parameters: tuple[Parameter, ...] = ()
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    manual_history_id: EntityId | None = None
    uncertainty: Uncertainty | UncertaintyV2 | None = None
    external_reference: str | None = None

    def __post_init__(self) -> None:
        if not self.method_id or self.method_id.isspace():
            raise ValueError("Provenance method_id must not be empty")
        if not self.implementation_id or self.implementation_id.isspace():
            raise ValueError("Provenance implementation_id must not be empty")
        if self.created_at.tzinfo is None or self.created_at.utcoffset() is None:
            raise ValueError("Provenance created_at must be timezone-aware")
        parameter_names = [parameter.name for parameter in self.parameters]
        if len(parameter_names) != len(set(parameter_names)):
            raise ValueError("Provenance parameter names must be unique")
