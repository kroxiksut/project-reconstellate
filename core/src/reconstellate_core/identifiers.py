"""Stable entity identifiers shared by all core contracts."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4


@dataclass(frozen=True, slots=True, order=True)
class EntityId:
    """Opaque stable identifier that does not expose storage implementation details."""

    value: str

    def __post_init__(self) -> None:
        if not self.value or self.value.isspace():
            raise ValueError("EntityId must not be empty")

    @classmethod
    def new(cls) -> EntityId:
        return cls(str(uuid4()))

    def __str__(self) -> str:
        return self.value
