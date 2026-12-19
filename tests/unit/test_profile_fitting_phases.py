from __future__ import annotations

from dataclasses import replace
from math import inf, nan
from types import SimpleNamespace
from typing import cast

import pytest
from matching_fixtures import Matching, reference_record
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profile_fitting import (
    FitAttemptStatus,
    ProfileInterval,
    ProfileSurfacePolicy,
)
from reconstellate_core.provenance import Parameter
from reconstellate_core.units import LengthUnit
from reconstellate_services.library_sources import ReferenceProfileImportService
from reconstellate_services.profile_fitting import (
    CandidateFitService,
    ProfileFittingService,
)
from reconstellate_services.profile_fitting_backend import (
    CalibratedPolylineIntervalFittingBackend,
)
from reconstellate_services.repositories import ProfileFitRepository
from reconstellate_storage.repositories import SQLiteCombinedProfileMatchingRepository


class GuardedRepository:
    """Repository stand-in that refuses every storage access while armed."""

    def __init__(self, inner: SQLiteCombinedProfileMatchingRepository) -> None:
        self._inner = inner
        self.armed = False

    def __getattr__(self, name: str) -> object:
        if self.armed:
            raise AssertionError(f"worker touched storage: {name}")
        return getattr(self._inner, name)


class ReferencelessRepository:
    """Repository stand-in whose reference record vanished after the request was frozen."""

    def __init__(self, inner: SQLiteCombinedProfileMatchingRepository) -> None:
        self._inner = inner

    def get_reference_profile(self, profile_id: EntityId) -> None:
        del profile_id
        return None

    def __getattr__(self, name: str) -> object:
        return getattr(self._inner, name)


class FailingBackend(CalibratedPolylineIntervalFittingBackend):
    def fit(self, request, target, reference):
        raise RuntimeError("exact fitting unavailable")


class PolicyBlindBackend(CalibratedPolylineIntervalFittingBackend):
    """Answers a material-section request with the profile curve alone."""

    def fit(self, request, target, reference):
        curved = replace(request, surface_policy=ProfileSurfacePolicy.PROFILE_CURVE)
        return super().fit(curved, target, reference)


def _centimetre_bowl(matching: Matching) -> None:
    """Put the bowl into the corpus a second time, drawn in centimetres."""
    record = reference_record(
        ((0.0, 0.0), (5.0, 0.0), (7.0, 2.0), (9.0, 4.5), (9.5, 5.0)),
        "ref-bowl-cm",
        "other-corpus",
    )
    profile = record.reference.profile
    assert profile is not None
    centimetres = replace(record.reference, profile=replace(profile, unit=LengthUnit.CENTIMETRE))
    ReferenceProfileImportService(matching.library).import_profile(
        centimetres,
        display_name=record.display_name,
        source_kind=record.source_kind,
        source_namespace=record.source_namespace,
        source_record_id=record.source_record_id,
        source_citation=record.source_citation,
        origin_fingerprint=record.origin_fingerprint,
        licence_statement=record.licence_statement,
        importer_id="test",
        importer_version="1",
    )
    matching.index.ensure_references()


def _shaped(alternatives) -> list[tuple]:
    """What makes two fit results the same comparison: rank, score and placement per alternative."""
    return [
        (item.rank, item.combined_score, item.transform, item.height_direction)
        for item in alternatives
    ]


def test_fit_phases_persist_each_step_and_match_a_plain_run() -> None:
    matching = Matching()
    try:
        candidate = matching.candidate()
        plain = matching.fitting.run(matching.fit_request(candidate))
        assert plain.attempt.status is FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES

        prepared = matching.fitting.prepare(matching.fit_request(candidate))

        assert prepared.result is None
        assert prepared.attempt.status is FitAttemptStatus.RUNNING
        stored = matching.repository.get_fit_attempt_for_request(prepared.request.id)
        assert stored is not None and stored.status is FitAttemptStatus.RUNNING
        # The pair is loaded here, on the thread that owns the connection.
        assert prepared.target == matching.target.profile
        assert prepared.reference == matching.vessel.reference.profile

        alternatives = matching.fitting.execute(prepared)
        result = matching.fitting.complete(prepared, alternatives)

        assert result.attempt.status is FitAttemptStatus.COMPLETED_WITH_ALTERNATIVES
        assert result.attempt.revision == plain.attempt.revision == 3
        assert _shaped(result.alternatives) == _shaped(plain.alternatives)
        assert [item.id for item in alternatives] == [item.id for item in result.alternatives]
        persisted = matching.repository.get_fit_attempt_for_request(prepared.request.id)
        assert persisted == result.attempt
        assert matching.repository.list_fit_alternatives(result.attempt.id) == (result.alternatives)
        assert matching.fitting.outcome(prepared.request.id) == result
    finally:
        matching.close()


def test_late_worker_result_after_cancel_is_discarded_and_the_attempt_stays_cancelled() -> None:
    matching = Matching()
    try:
        prepared = matching.fitting.prepare(matching.fit_request(matching.candidate()))

        cancelled = matching.fitting.cancel(prepared.request.id)
        late_alternatives = matching.fitting.execute(prepared)  # the worker finishes anyway

        assert cancelled.attempt.status is FitAttemptStatus.CANCELLED
        outcome = matching.fitting.complete(prepared, late_alternatives)
        assert outcome.attempt.status is FitAttemptStatus.CANCELLED
        assert outcome.alternatives == ()
        assert matching.repository.list_fit_alternatives(prepared.attempt.id) == ()
        failed_late = matching.fitting.fail(prepared, RuntimeError("late backend error"))
        assert failed_late.attempt.status is FitAttemptStatus.CANCELLED
        assert failed_late.attempt.revision == cancelled.attempt.revision
        assert matching.fitting.outcome(prepared.request.id) == outcome
    finally:
        matching.close()


def test_execute_touches_no_storage_so_it_may_run_on_a_worker_thread() -> None:
    matching = Matching()
    try:
        guarded = GuardedRepository(matching.repository)
        fitting = ProfileFittingService(
            cast(ProfileFitRepository, guarded), CalibratedPolylineIntervalFittingBackend()
        )
        prepared = fitting.prepare(matching.fit_request(matching.candidate()))

        guarded.armed = True
        alternatives = fitting.execute(prepared)
        guarded.armed = False

        # What the worker computes without storage is what a plain run computes with it.
        plain = matching.fitting.run(matching.fit_request(matching.candidate()))
        assert [item.rank for item in alternatives] == [item.rank for item in plain.alternatives]
        assert _shaped(alternatives) == _shaped(plain.alternatives)
        assert all(item.attempt_id == prepared.attempt.id for item in alternatives)
        # Ids are issued as alternatives are ranked, so the two runs do not share them.
        assert not {item.id for item in alternatives} & {item.id for item in plain.alternatives}
    finally:
        matching.close()


def test_prepare_reports_an_ended_attempt_and_a_loading_failure_without_running() -> None:
    matching = Matching()
    try:
        finished = matching.fitting.run(matching.fit_request(matching.candidate()))
        prepared = matching.fitting.prepare(finished.request.id)
        assert prepared.result == finished
        assert prepared.target is None and prepared.reference is None
        with pytest.raises(ValueError, match="nothing to execute"):
            matching.fitting.execute(prepared)
        # A finished comparison is not run again as a retry of itself.
        with pytest.raises(ValueError, match="Only a failed, cancelled or interrupted"):
            matching.fitting.prepare_retry(finished.request.id)
        with pytest.raises(ValueError, match="does not exist"):
            matching.fitting.outcome(EntityId("no-such-request"))

        # The reference record disappears between the frozen request and its run.
        request = matching.fit_request(matching.candidate())
        vanished = ProfileFittingService(
            cast(ProfileFitRepository, ReferencelessRepository(matching.repository)),
            CalibratedPolylineIntervalFittingBackend(),
        )
        failed = vanished.prepare(request)
        assert failed.result is not None
        assert failed.result.attempt.status is FitAttemptStatus.FAILED
        assert failed.result.attempt.error_code == "ValueError"
        assert failed.result.attempt.diagnostics == "Frozen fit geometry is unavailable"
        assert failed.target is None and failed.reference is None
        # A later plain run of the same request does not resurrect the attempt.
        assert vanished.run(request) == failed.result
    finally:
        matching.close()


def test_worker_failure_is_recorded_on_the_owner_thread_like_a_plain_run() -> None:
    matching = Matching()
    try:
        candidate = matching.candidate()
        plain = ProfileFittingService(matching.repository, FailingBackend()).run(
            matching.fit_request(candidate)
        )
        phased = ProfileFittingService(matching.repository, FailingBackend())

        prepared = phased.prepare(matching.fit_request(candidate))
        assert prepared.result is None
        assert prepared.attempt.status is FitAttemptStatus.RUNNING
        with pytest.raises(RuntimeError, match="exact fitting unavailable"):
            phased.execute(prepared)
        failed = phased.fail(prepared, RuntimeError("exact fitting unavailable"))

        assert failed.attempt.status is FitAttemptStatus.FAILED
        assert failed.attempt.error_code == plain.attempt.error_code == "RuntimeError"
        assert failed.attempt.diagnostics == plain.attempt.diagnostics
        assert failed.alternatives == ()
        assert phased.outcome(prepared.request.id) == failed
    finally:
        matching.close()


def test_a_completion_the_store_refuses_ends_as_a_failed_attempt() -> None:
    matching = Matching()
    try:
        candidate = matching.candidate()
        blind = ProfileFittingService(matching.repository, PolicyBlindBackend())
        plain = blind.run(
            matching.fit_request(candidate, surface_policy=ProfileSurfacePolicy.MATERIAL_SECTION)
        )
        assert plain.attempt.status is FitAttemptStatus.FAILED

        prepared = blind.prepare(
            matching.fit_request(candidate, surface_policy=ProfileSurfacePolicy.MATERIAL_SECTION)
        )
        refused = blind.complete(prepared, blind.execute(prepared))

        # Nothing of the refused alternatives is stored, and no running attempt is left behind.
        assert refused.attempt.status is FitAttemptStatus.FAILED
        assert refused.attempt.error_code == plain.attempt.error_code == "ValueError"
        assert refused.attempt.diagnostics == plain.attempt.diagnostics
        assert refused.alternatives == ()
        assert blind.outcome(prepared.request.id) == refused
    finally:
        matching.close()


def test_a_pair_in_different_units_is_refused_before_an_attempt_exists() -> None:
    matching = Matching()
    try:
        _centimetre_bowl(matching)
        candidate = matching.candidate(EntityId("ref-bowl-cm"))

        # The same shape in centimetres would have scored as a far better fit than in millimetres.
        with pytest.raises(ValueError, match="mm.*cm"):
            matching.fit_request(candidate)
        assert matching.repository.list_fit_attempts() == ()
    finally:
        matching.close()


def test_asking_for_the_same_comparison_again_shows_the_finished_fit() -> None:
    matching = Matching()
    try:
        candidate = matching.candidate()
        use_case = CandidateFitService(matching.fitting, residual_tolerance_mm=2.0)
        first = use_case.start(candidate.id, actor_id="researcher")
        assert first.result is None
        finished = matching.fitting.complete(first, matching.fitting.execute(first))

        again = use_case.start(candidate.id, actor_id="researcher")

        assert again.result == finished
        assert [attempt.id for attempt in matching.repository.list_fit_attempts()] == [
            finished.attempt.id
        ]
        # Other intervals are another comparison, not a conflict with the finished one.
        partial = use_case.start(
            candidate.id,
            actor_id="researcher",
            reference_interval=ProfileInterval(0.0, 0.5),
        )
        assert partial.result is None
        assert partial.request.id != first.request.id
        assert partial.request.reference_interval == ProfileInterval(0.0, 0.5)
    finally:
        matching.close()


def test_asking_again_after_a_cancel_starts_a_new_attempt_under_the_same_request() -> None:
    matching = Matching()
    try:
        candidate = matching.candidate()
        use_case = CandidateFitService(matching.fitting, residual_tolerance_mm=2.0)
        first = use_case.start(candidate.id, actor_id="researcher")
        matching.fitting.cancel(first.request.id)

        again = use_case.start(candidate.id, actor_id="researcher")

        assert again.result is None
        assert again.attempt.status is FitAttemptStatus.RUNNING
        assert again.request.id == first.request.id
        assert again.attempt.id != first.attempt.id
        # The cancelled attempt stays in history next to the new one.
        assert [item.status for item in matching.repository.list_fit_attempts()] == [
            FitAttemptStatus.CANCELLED,
            FitAttemptStatus.RUNNING,
        ]
        assert matching.fitting.outcome(again.request.id).attempt == again.attempt
    finally:
        matching.close()


class RevisedFitBackend(CalibratedPolylineIntervalFittingBackend):
    """The same fitting method after a definition change: a new version makes new requests."""

    backend_version = "9.9"


class UnitNamingFitting:
    """Fitting service stand-in that names the unit of a pair and records what was asked of it."""

    def __init__(self, unit: LengthUnit) -> None:
        self.unit = unit
        self.asked: list[dict] = []

    @property
    def backend_identity(self) -> tuple[str, str]:
        return ("stand-in", "1.1")

    def comparison_unit(self, candidate_id: EntityId) -> LengthUnit:
        return self.unit

    def create_request(self, candidate_id: EntityId, **inputs) -> SimpleNamespace:
        self.asked.append(inputs)
        return SimpleNamespace(id=EntityId("request"))

    def prepare(self, request_id: EntityId) -> SimpleNamespace:
        del request_id
        return SimpleNamespace(
            result=None, attempt=SimpleNamespace(status=FitAttemptStatus.RUNNING)
        )


def _parameters(request) -> dict[str, object]:
    return {item.name: item.value for item in request.parameters}


def test_the_use_case_states_the_tolerance_in_the_unit_of_the_pair() -> None:
    matching = Matching()
    try:
        use_case = CandidateFitService(matching.fitting, residual_tolerance_mm=2.0)

        prepared = use_case.start(matching.candidate().id, actor_id="researcher")

        assert _parameters(prepared.request) == {"residual_tolerance": 2.0}
    finally:
        matching.close()

    for unit, expected in ((LengthUnit.CENTIMETRE, 0.2), (LengthUnit.METRE, 0.002)):
        named = UnitNamingFitting(unit)
        CandidateFitService(cast(ProfileFittingService, named), residual_tolerance_mm=2.0).start(
            EntityId("candidate"), actor_id="researcher"
        )
        (asked,) = named.asked
        assert {item.name: item.value for item in asked["parameters"]} == {
            "residual_tolerance": pytest.approx(expected)
        }

    pixels = UnitNamingFitting(LengthUnit.PIXEL)
    with pytest.raises(ValueError, match="px"):
        CandidateFitService(cast(ProfileFittingService, pixels), residual_tolerance_mm=2.0).start(
            EntityId("candidate"), actor_id="researcher"
        )
    assert pixels.asked == []


def test_a_comparison_frozen_for_another_backend_or_tolerance_is_not_reused() -> None:
    matching = Matching()
    try:
        candidate = matching.candidate()
        first = CandidateFitService(matching.fitting, residual_tolerance_mm=2.0).start(
            candidate.id, actor_id="researcher"
        )
        finished = matching.fitting.complete(first, matching.fitting.execute(first))

        coarser = CandidateFitService(matching.fitting, residual_tolerance_mm=5.0).start(
            candidate.id, actor_id="researcher"
        )
        assert coarser.request.id != first.request.id
        assert _parameters(coarser.request) == {"residual_tolerance": 5.0}

        revised = ProfileFittingService(matching.repository, RevisedFitBackend())
        other = CandidateFitService(revised, residual_tolerance_mm=2.0).start(
            candidate.id, actor_id="researcher"
        )
        assert other.request.backend_version == "9.9"
        assert other.request.id not in {first.request.id, coarser.request.id}
        # The earlier comparison stays readable exactly as it was computed.
        assert matching.fitting.outcome(first.request.id) == finished
    finally:
        matching.close()


def test_another_researcher_or_another_part_of_the_pair_is_another_comparison() -> None:
    matching = Matching()
    try:
        candidate = matching.candidate()
        use_case = CandidateFitService(matching.fitting, residual_tolerance_mm=2.0)
        first = use_case.start(candidate.id, actor_id="researcher")

        # Who asked belongs to a comparison's provenance: the cataloguer's request is their
        # own and is not refused as a conflict with the researcher's.
        other = use_case.start(candidate.id, actor_id="cataloguer")
        assert other.request.id != first.request.id
        assert other.request.actor_id == "cataloguer"

        # Another part of the target, or another reading of the surfaces, is another
        # comparison of the same pair too.
        half = use_case.start(
            candidate.id, actor_id="researcher", target_interval=ProfileInterval(0.0, 0.5)
        )
        section = use_case.start(
            candidate.id,
            actor_id="researcher",
            surface_policy=ProfileSurfacePolicy.MATERIAL_SECTION,
        )
        for again in (half, section):
            assert again.request.id not in {first.request.id, other.request.id}
    finally:
        matching.close()


def test_a_comparison_cannot_count_its_residual_against_nothing() -> None:
    matching = Matching()
    try:
        for tolerance in (0.0, -1.0, inf, nan):
            with pytest.raises(ValueError, match="positive length"):
                CandidateFitService(matching.fitting, residual_tolerance_mm=tolerance)
    finally:
        matching.close()


def test_a_request_of_another_backend_version_is_neither_run_nor_rewritten() -> None:
    matching = Matching()
    try:
        candidate = matching.candidate()
        earlier = ProfileFittingService(matching.repository, RevisedFitBackend()).create_request(
            candidate.id,
            idempotency_key="earlier-comparison",
            actor_id="researcher",
            parameters=(Parameter("residual_tolerance", 2.0),),
        )
        current = ProfileFittingService(
            matching.repository, CalibratedPolylineIntervalFittingBackend()
        )

        # The configured backend cannot honour what another version froze: nothing starts,
        # and nothing of the request is rewritten to make it fit.
        for start in (current.prepare, current.run):
            with pytest.raises(ValueError, match="does not match frozen request"):
                start(earlier.id)
        assert matching.repository.list_fit_attempts() == ()
        stored = matching.repository.get_fit_request(earlier.id)
        assert stored == earlier
        assert stored is not None and stored.backend_version == "9.9"
    finally:
        matching.close()
