from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from reconstellate_core.archaeology_context import (
    ArchaeologicalContextHypothesis,
    ContextRecordCharacter,
    ContextStatus,
)
from reconstellate_core.hypothesis_engine import (
    STAGE_ORDER,
    HypothesisCandidateDraft,
    HypothesisNodeStatus,
    HypothesisResourceBudget,
    HypothesisRunStatus,
    HypothesisScoreComponent,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.import_export import (
    AdapterVerificationStatus,
    ExternalRecordLocator,
    ImportCapabilityStatus,
    VectorSourceFormat,
)
from reconstellate_core.library_sources import (
    ExternalRecordLinkRole,
    LibraryOwnerKind,
)
from reconstellate_core.provenance import Parameter, Uncertainty
from reconstellate_domains import archaeology_branch_seeds
from reconstellate_services.hypothesis_engine import (
    HypothesisEngineService,
    StageCandidate,
)
from reconstellate_services.import_export import (
    DeterministicVectorImportBackend,
    InMemoryExternalRecordSource,
    Lido11ExternalRecordAdapter,
    VectorImportService,
    cdr_import_capability,
)

NOW = datetime(2026, 10, 5, 7, 0, tzinfo=UTC)


def entity(value: str) -> EntityId:
    return EntityId(value)


def ids(prefix: str):
    values = iter(entity(f"{prefix}-{index}") for index in range(1000))
    return lambda: next(values)


def context(name: str, confidence: float) -> ArchaeologicalContextHypothesis:
    return ArchaeologicalContextHypothesis(
        entity(f"context-{name}"),
        entity(f"context-{name}-revision"),
        1,
        entity("profile"),
        (entity(f"culture-{name}"),),
        None,
        None,
        ContextRecordCharacter.RESEARCH_HYPOTHESIS,
        f"source-{name}",
        "researcher",
        ContextStatus.CANDIDATE,
        confidence,
        "parallel interpretation",
        NOW,
    )


def budget(**changes) -> HypothesisResourceBudget:
    values = {
        "maximum_candidates": 100,
        "maximum_active_per_stage": 4,
        "maximum_seconds": 60.0,
        "maximum_memory_bytes": 1_000_000,
    }
    values.update(changes)
    return HypothesisResourceBudget(**values)


def draft(name: str, score: float, uncertainty: float = 0.02, memory: int = 10):
    return HypothesisCandidateDraft(
        entity(f"payload-{name}"),
        "baseline-stage-provider",
        "1.0",
        (Parameter("candidate", name),),
        (
            HypothesisScoreComponent("geometry", score, 0.8, uncertainty),
            HypothesisScoreComponent("support", score, 0.2, uncertainty),
        ),
        score,
        Uncertainty(confidence=score, standard_deviation=uncertainty),
        memory,
    )


class FullPipelineProvider:
    provider_id = "full-pipeline"
    provider_version = "1.0"

    def generate(self, stage, parents, seeds, maximum_new_candidates):
        if not parents:
            return tuple(
                StageCandidate(seed.branch_key, (), draft(f"{stage.value}-{seed.branch_key}", 0.8))
                for seed in seeds[:maximum_new_candidates]
            )
        return tuple(
            StageCandidate(
                parent.branch_key,
                (parent.id,),
                draft(f"{stage.value}-{parent.branch_key}", parent.aggregate_score),
            )
            for parent in parents[:maximum_new_candidates]
        )


class RankingProvider:
    provider_id = "ranking-provider"
    provider_version = "1.0"

    def generate(self, stage, parents, seeds, maximum_new_candidates):
        if stage is not STAGE_ORDER[0]:
            return ()
        return (
            StageCandidate("base", (), draft("best", 0.9, 0.1)),
            StageCandidate("rim", (), draft("close", 0.85, 0.1)),
            StageCandidate("wall", (), draft("far", 0.3, 0.01)),
        )


def test_staged_engine_preserves_parallel_contexts_and_all_baseline_stages() -> None:
    service = HypothesisEngineService(clock=lambda: NOW, monotonic=lambda: 0.0, id_factory=ids("h"))
    result = service.run(
        FullPipelineProvider(),
        (context("late", 0.6), context("early", 0.7)),
        archaeology_branch_seeds(),
        budget(),
        (Parameter("mode", "baseline"),),
    )

    assert result.status is HypothesisRunStatus.COMPLETED
    assert result.checkpoint.completed_stage_count == len(STAGE_ORDER)
    assert {node.stage for node in result.graph.nodes} == set(STAGE_ORDER)
    assert tuple(item.revision_id for item in result.graph.context_hypotheses) == (
        entity("context-early-revision"),
        entity("context-late-revision"),
    )
    assert all(
        item.status is not ContextStatus.CONFIRMED for item in result.graph.context_hypotheses
    )


def test_ranking_keeps_close_alternative_inside_uncertainty_and_explains_pruning() -> None:
    service = HypothesisEngineService(clock=lambda: NOW, monotonic=lambda: 0.0, id_factory=ids("r"))
    result = service.run(
        RankingProvider(),
        (),
        archaeology_branch_seeds(),
        budget(maximum_active_per_stage=1),
        (),
    )
    by_payload = {str(item.payload_ref_id): item for item in result.graph.nodes}

    assert by_payload["payload-best"].status is HypothesisNodeStatus.ACTIVE
    assert by_payload["payload-close"].status is HypothesisNodeStatus.ACTIVE
    assert by_payload["payload-far"].status is HypothesisNodeStatus.PRUNED
    assert by_payload["payload-far"].pruning_reasons[0].code == "below_uncertainty_band"
    assert {component.name for component in by_payload["payload-best"].score_components} == {
        "geometry",
        "support",
    }


def test_cancellation_checkpoint_can_resume_with_identical_parameter_snapshot() -> None:
    service = HypothesisEngineService(clock=lambda: NOW, monotonic=lambda: 0.0, id_factory=ids("c"))
    calls = 0

    def cancel() -> bool:
        nonlocal calls
        calls += 1
        return calls > 2

    first = service.run(
        FullPipelineProvider(),
        (),
        archaeology_branch_seeds(),
        budget(),
        (Parameter("mode", "resume"),),
        cancellation_requested=cancel,
    )
    resumed = service.run(
        FullPipelineProvider(),
        (),
        archaeology_branch_seeds(),
        budget(),
        (Parameter("mode", "resume"),),
        resume_from=first,
    )

    assert first.status is HypothesisRunStatus.CANCELLED
    assert first.checkpoint.completed_stage_count == 2
    assert resumed.status is HypothesisRunStatus.COMPLETED
    assert resumed.resumed_from_run_id == first.id
    assert resumed.checkpoint.completed_stage_count == len(STAGE_ORDER)


def test_memory_budget_retains_explainable_pruned_node_and_stops_progression() -> None:
    service = HypothesisEngineService(clock=lambda: NOW, monotonic=lambda: 0.0, id_factory=ids("m"))
    result = service.run(
        RankingProvider(),
        (),
        archaeology_branch_seeds(),
        budget(maximum_memory_bytes=15),
        (),
    )

    assert result.status is HypothesisRunStatus.BUDGET_EXHAUSTED
    assert "memory_budget_exhausted" in result.diagnostics
    assert any(
        reason.code == "memory_budget"
        for node in result.graph.nodes
        for reason in node.pruning_reasons
    )


def test_archaeology_seeds_remain_domain_owned_and_generic_engine_never_accepts() -> None:
    seeds = archaeology_branch_seeds()
    assert tuple(item.branch_key for item in seeds) == ("base", "rim", "unknown", "wall")
    assert all(item.provider_id == "reconstellate-domain-archaeology" for item in seeds)


def test_svg_and_dxf_framework_preview_and_commit_selected_primitives() -> None:
    service = VectorImportService(clock=lambda: NOW, id_factory=ids("vector"))
    content = json.dumps(
        {
            "primitives": [
                {
                    "id": "outline",
                    "kind": "polyline",
                    "points": [[0, 0], [1, 1], [2, 0]],
                    "closed": False,
                },
                {
                    "id": "border",
                    "kind": "path",
                    "points": [[0, 0], [3, 0], [3, 3]],
                    "closed": True,
                },
            ]
        },
        sort_keys=True,
    ).encode()
    for source_format in (VectorSourceFormat.SVG, VectorSourceFormat.DXF):
        backend = DeterministicVectorImportBackend(source_format)
        request = service.create_request(entity("source"), entity("source-revision"), backend)
        preview = service.preview(request, backend, content)
        result = service.commit(request, preview, (entity("outline"),))
        assert result.selected_primitive_ids == (entity("outline"),)
        assert result.preview_hash == preview.content_hash

    assert cdr_import_capability().status is ImportCapabilityStatus.RESEARCH_ONLY


LIDO = """<lido xmlns="http://www.lido-schema.org">
  <objectIdentificationWrap>
    <titleWrap><titleSet><appellationValue>Vessel 42</appellationValue></titleSet></titleWrap>
    <objectWorkTypeWrap><objectWorkType><term>Vessel</term></objectWorkType></objectWorkTypeWrap>
    <repositoryWrap><repositorySet><repositoryName><legalBodyName>
      <appellationValue>Example Museum</appellationValue>
    </legalBodyName></repositoryName></repositorySet></repositoryWrap>
  </objectIdentificationWrap>
  <eventWrap><eventSet><event>
    <culture><term>Example culture</term></culture>
    <eventDate><date><earliestDate>100</earliestDate><latestDate>200</latestDate></date></eventDate>
  </event></eventSet></eventWrap>
</lido>"""


def adapter(source: InMemoryExternalRecordSource, prefix: str = "lido"):
    return Lido11ExternalRecordAdapter(source, clock=lambda: NOW, id_factory=ids(prefix))


def test_lido_operations_are_separate_and_selected_fields_keep_mapping_provenance() -> None:
    source = InMemoryExternalRecordSource({"42": LIDO})
    integration = adapter(source)
    locator = ExternalRecordLocator("museum", "Example Museum", "42", "https://example/42")

    assert integration.verify().status is AdapterVerificationStatus.AVAILABLE
    preview = integration.preview(locator)
    linked = integration.link(
        entity("profile"),
        LibraryOwnerKind.ACCEPTED_PROFILE,
        ExternalRecordLinkRole.DESCRIBES_OBJECT,
        preview,
    )
    assertion = integration.import_selected_fields(
        entity("profile"), linked.snapshot, ("culture", "title")
    )

    assert tuple(item.key for item in preview.fields) == (
        "culture",
        "earliest_date",
        "latest_date",
        "object_type",
        "repository",
        "title",
    )
    assert linked.snapshot.mapping_profile_id == "reconstellate-lido-profile-metadata"
    assert tuple(item.key for item in assertion.fields) == ("culture", "title")
    with pytest.raises(ValueError, match="unsupported"):
        integration.import_selected_fields(entity("profile"), linked.snapshot, ("custody",))


def test_unavailable_and_changed_external_records_never_silently_overwrite_assertions() -> None:
    unavailable = adapter(InMemoryExternalRecordSource({}, available=False), "off")
    assert unavailable.verify().status is AdapterVerificationStatus.UNAVAILABLE
    with pytest.raises(ConnectionError):
        unavailable.preview(ExternalRecordLocator("museum", "Museum", "42"))

    source = InMemoryExternalRecordSource({"42": LIDO})
    integration = adapter(source, "change")
    locator = ExternalRecordLocator("museum", "Museum", "42")
    linked = integration.link(
        entity("profile"),
        LibraryOwnerKind.ACCEPTED_PROFILE,
        ExternalRecordLinkRole.DESCRIBES_OBJECT,
        integration.preview(locator),
    )
    assertion = integration.import_selected_fields(entity("profile"), linked.snapshot, ("title",))
    source.records["42"] = LIDO.replace("Vessel 42", "Vessel 42 revised")
    rechecked = integration.recheck(linked.link, linked.snapshot)

    assert rechecked.proposal is not None
    assert rechecked.proposal.changed_field_keys == ("title",)
    assert assertion.fields[0].value == "Vessel 42"
    assert rechecked.snapshot.fields[-1].value == "Vessel 42 revised"
