from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from reconstellate_core.geometry2d import Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.lifecycle_validation import (
    apply_manual_edit_history,
    current_review_decision,
    validate_acceptance,
    validate_review_chain,
)
from reconstellate_core.profile_lifecycle import EvidenceRef
from reconstellate_core.provenance import Provenance
from reconstellate_core.review import ProfileReviewOutcome
from reconstellate_core.serialization import (
    manual_edit_history_from_dict,
    observed_profile_v2_from_dict,
    profile_review_decision_from_dict,
    raster_profile_candidate_from_dict,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "core_v1"


def load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_committed_history_replays_to_authoritative_observed_geometry() -> None:
    candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
    history = manual_edit_history_from_dict(load("manual_edit_history_v1.json"))
    observed = observed_profile_v2_from_dict(load("observed_profile_v2.json"))

    result = apply_manual_edit_history(candidate.profile, history, observed.profile.id)

    assert result == observed.profile
    assert candidate.profile.geometry.points[1].x == 12.5


def test_review_chain_supports_reversal_and_terminal_projection() -> None:
    accepted = profile_review_decision_from_dict(load("profile_review_decision_v1.json"))
    rejected = replace(
        accepted,
        id=EntityId("decision-v2-02"),
        outcome=ProfileReviewOutcome.REJECTED,
        sequence=2,
        resulting_profile_id=None,
        supersedes_decision_id=accepted.id,
    )

    validate_review_chain(accepted.candidate_id, (accepted, rejected))
    assert current_review_decision(accepted.candidate_id, (accepted, rejected)) == rejected
    with pytest.raises(ValueError, match="redundant"):
        validate_review_chain(
            accepted.candidate_id,
            (
                accepted,
                replace(
                    rejected,
                    outcome=ProfileReviewOutcome.ACCEPTED,
                    resulting_profile_id=accepted.resulting_profile_id,
                ),
            ),
        )


def test_edited_acceptance_graph_is_consistent() -> None:
    candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
    history = manual_edit_history_from_dict(load("manual_edit_history_v1.json"))
    observed = observed_profile_v2_from_dict(load("observed_profile_v2.json"))
    decision = profile_review_decision_from_dict(load("profile_review_decision_v1.json"))

    validate_acceptance(candidate, observed, decision, history)


def test_clean_acceptance_uses_new_geometry_without_history() -> None:
    candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
    decision = profile_review_decision_from_dict(load("profile_review_decision_v1.json"))
    observed = observed_profile_v2_from_dict(load("observed_profile_v2.json"))
    clean_profile = Profile2D(
        id=EntityId("clean-observed-geometry-v2-01"),
        geometry=candidate.profile.geometry,
        unit=candidate.profile.unit,
        coordinate_frame_id=candidate.profile.coordinate_frame_id,
    )
    clean = replace(
        observed,
        profile=clean_profile,
        provenance=Provenance(
            "manual.accept",
            "desktop",
            parent_ids=(candidate.id, decision.id),
        ),
    )

    validate_acceptance(candidate, clean, decision, None)
    assert clean.profile.geometry == candidate.profile.geometry
    assert clean.profile.id != candidate.profile.id


def test_acceptance_rejects_evidence_or_identity_mismatch() -> None:
    candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))
    observed = observed_profile_v2_from_dict(load("observed_profile_v2.json"))
    decision = profile_review_decision_from_dict(load("profile_review_decision_v1.json"))
    history = manual_edit_history_from_dict(load("manual_edit_history_v1.json"))

    with pytest.raises(ValueError, match="preserve candidate evidence"):
        validate_acceptance(
            candidate,
            replace(
                observed,
                evidence=EvidenceRef(observed.evidence.kind, EntityId("other-evidence")),
            ),
            decision,
            history,
        )
    with pytest.raises(ValueError, match="new Profile2D id"):
        validate_acceptance(
            candidate,
            replace(observed, profile=candidate.profile),
            decision,
            history,
        )
