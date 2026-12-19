"""Unit contracts used by geometry without depending on a numerical backend."""

from enum import StrEnum


class LengthUnit(StrEnum):
    MILLIMETRE = "mm"
    CENTIMETRE = "cm"
    METRE = "m"
    PIXEL = "px"
    UNITLESS = "unitless"


_MILLIMETRES_PER_UNIT = {
    LengthUnit.MILLIMETRE: 1.0,
    LengthUnit.CENTIMETRE: 10.0,
    LengthUnit.METRE: 1000.0,
}


def millimetres_per_unit(unit: LengthUnit) -> float | None:
    """How many millimetres one of ``unit`` holds; ``None`` where it has no physical scale."""
    return _MILLIMETRES_PER_UNIT.get(unit)
