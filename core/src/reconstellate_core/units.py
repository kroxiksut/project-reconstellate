"""Unit contracts used by geometry without depending on a numerical backend."""

from enum import StrEnum


class LengthUnit(StrEnum):
    MILLIMETRE = "mm"
    CENTIMETRE = "cm"
    METRE = "m"
    PIXEL = "px"
    UNITLESS = "unitless"
