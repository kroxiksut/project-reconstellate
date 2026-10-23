"""Small local profile library facade over the storage-agnostic repository port."""

from __future__ import annotations

from reconstellate_core.geometry2d import Profile2D
from reconstellate_core.identifiers import EntityId

from reconstellate_services.repositories import ProfileRepository


class LocalProfileLibrary:
    """Persist and retrieve versioned profile geometry without implementing matching."""

    def __init__(self, repository: ProfileRepository) -> None:
        self._repository = repository

    def add(self, profile: Profile2D) -> None:
        self._repository.save(profile)

    def get(self, profile_id: EntityId) -> Profile2D | None:
        return self._repository.get(profile_id)

    def list_profiles(self) -> tuple[Profile2D, ...]:
        return tuple(
            profile
            for profile_id in self._repository.list_ids()
            if (profile := self._repository.get(profile_id)) is not None
        )
