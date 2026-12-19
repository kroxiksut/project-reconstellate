from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from reconstellate_core.archaeology_context import (
    ArchaeologicalContextHypothesis,
    ChronologicalInterval,
    ContextRecordCharacter,
    ContextStatus,
    PlaceRef,
)
from reconstellate_core.hypothesis_engine import (
    STAGE_ORDER,
    HypothesisCandidateDraft,
    HypothesisResourceBudget,
    HypothesisRunStatus,
    HypothesisScoreComponent,
    HypothesisSearchRun,
    HypothesisStage,
)
from reconstellate_core.hypothesis_engine_serialization import (
    hypothesis_run_from_dict,
    hypothesis_run_to_dict,
)
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Uncertainty
from reconstellate_domains import archaeology_branch_seeds
from reconstellate_services.hypothesis_engine import (
    HypothesisEngineService,
    StageCandidate,
)
from reconstellate_services.repositories import HypothesisRunRepository
from reconstellate_storage.database import SQLiteProjectDatabase
from reconstellate_storage.migrations import CURRENT_SCHEMA_VERSION, MIGRATIONS, apply_migrations
from reconstellate_storage.repositories import (
    RevisionConflictError,
    SQLiteHypothesisRunRepository,
)

NOW = datetime(2026, 10, 5, 7, 0, tzinfo=UTC)
CLOSED_AT = NOW + timedelta(minutes=12)
PARAMETERS = (Parameter("mode", "storage"),)


def entity(value: str) -> EntityId:
    return EntityId(value)


def service(prefix: str) -> HypothesisEngineService:
    counter = iter(range(1000))
    return HypothesisEngineService(
        clock=lambda: NOW,
        monotonic=lambda: 0.0,
        id_factory=lambda: entity(f"{prefix}-{next(counter)}"),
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


def draft(name: str, score: float) -> HypothesisCandidateDraft:
    return HypothesisCandidateDraft(
        entity(f"payload-{name}"),
        "baseline-stage-provider",
        "1.0",
        (Parameter("candidate", name),),
        (
            HypothesisScoreComponent("geometry", score, 0.8, 0.02),
            HypothesisScoreComponent("support", score, 0.2, 0.02),
        ),
        score,
        Uncertainty(confidence=score, standard_deviation=0.02),
        10,
    )


class Provider:
    """Baseline provider that spreads branch scores and can die inside one stage."""

    provider_id = "storage-provider"
    provider_version = "1.0"

    def __init__(
        self,
        *,
        crash_at: HypothesisStage | None = None,
        error: BaseException = RuntimeError("backend down"),
    ) -> None:
        self.stages: list[HypothesisStage] = []
        self._crash_at = crash_at
        self._error = error

    def generate(self, stage, parents, seeds, maximum_new_candidates):
        self.stages.append(stage)
        if stage is self._crash_at:
            raise self._error
        if not parents:
            return tuple(
                StageCandidate(
                    seed.branch_key, (), draft(f"{stage.value}-{seed.branch_key}", 0.9 - index / 10)
                )
                for index, seed in enumerate(seeds[:maximum_new_candidates])
            )
        return tuple(
            StageCandidate(
                parent.branch_key,
                (parent.id,),
                draft(f"{stage.value}-{parent.branch_key}", parent.aggregate_score),
            )
            for parent in parents[:maximum_new_candidates]
        )


def rich_context() -> ArchaeologicalContextHypothesis:
    return ArchaeologicalContextHypothesis(
        entity("context-rich"),
        entity("context-rich-revision"),
        1,
        entity("profile"),
        (entity("culture-x"), entity("culture-y")),
        ChronologicalInterval(-300, 200, entity("period-la-tene")),
        PlaceRef("Ust-Kyakhta", 52.1, 104.2, "EPSG:4326", 12.5, "https://example.site/1"),
        ContextRecordCharacter.RESEARCH_HYPOTHESIS,
        "excavation report",
        "researcher",
        ContextStatus.CANDIDATE,
        0.7,
        "boundaries debated",
        NOW,
    )


def connection() -> sqlite3.Connection:
    result = sqlite3.connect(":memory:")
    result.row_factory = sqlite3.Row
    apply_migrations(result)
    return result


def counted(connection: sqlite3.Connection, table: str) -> int:
    return int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def store_raw(connection: sqlite3.Connection, payload: dict, nodes: list[dict]) -> None:
    connection.execute(
        """
        INSERT INTO hypothesis_run_entities(
            entity_kind, revision_id, stable_id, parent_id, ordinal, schema_version, payload_json
        ) VALUES ('hypothesis_run', 'raw-revision-1', 'raw-run', NULL, 1, 1, ?)
        """,
        (json.dumps(payload),),
    )
    for ordinal, node in enumerate(nodes, start=1):
        connection.execute(
            """
            INSERT INTO hypothesis_run_nodes(run_id, node_id, ordinal, schema_version, payload_json)
            VALUES ('raw-run', ?, ?, ?, ?)
            """,
            (node["id"], ordinal, node["schema_version"], json.dumps(node)),
        )
    connection.commit()


def test_run_serialization_round_trips_every_part_of_a_checkpoint() -> None:
    saved: list[HypothesisSearchRun] = []
    result = service("s").run(
        Provider(),
        (rich_context(),),
        archaeology_branch_seeds(),
        budget(maximum_active_per_stage=1),
        PARAMETERS,
        checkpoint_sink=saved.append,
    )
    running = saved[2]
    interrupted = saved[3].interrupt(CLOSED_AT)
    assert any(node.pruning_reasons for node in result.graph.nodes)
    assert result.graph.ranks

    for run in (result, running, interrupted):
        assert hypothesis_run_from_dict(hypothesis_run_to_dict(run)) == run
    payload = hypothesis_run_to_dict(running)
    assert payload["completed_at"] is None
    assert len(payload["nodes"]) == len(running.graph.nodes)
    assert json.dumps(payload, sort_keys=True)


def test_run_reopens_at_the_last_saved_checkpoint_after_the_application_closed(
    tmp_path: Path,
) -> None:
    database = SQLiteProjectDatabase(tmp_path / "project.sqlite")
    database.initialise()
    first_session = database.connect()
    try:
        repository = SQLiteHypothesisRunRepository(first_session)
        with pytest.raises(KeyboardInterrupt):
            service("p").run(
                Provider(crash_at=STAGE_ORDER[2], error=KeyboardInterrupt()),
                (rich_context(),),
                archaeology_branch_seeds(),
                budget(),
                PARAMETERS,
                checkpoint_sink=repository.save_run,
            )
    finally:
        first_session.close()

    reopened = database.connect()
    try:
        repository = SQLiteHypothesisRunRepository(reopened)
        unfinished = repository.list_unfinished_runs()
        assert len(unfinished) == 1
        abandoned = unfinished[0]
        assert abandoned.status is HypothesisRunStatus.IN_PROGRESS
        assert abandoned.checkpoint.completed_stage_count == 2
        assert abandoned.completed_at is None
        assert abandoned.checkpoint.candidate_count == len(abandoned.graph.nodes) == 8
        assert repository.get_run(abandoned.id) == abandoned
        assert repository.list_runs() == (abandoned,)

        interrupted = abandoned.interrupt(CLOSED_AT)
        repository.save_run(interrupted)

        assert repository.get_run(interrupted.id) == interrupted
        assert repository.list_unfinished_runs() == ()
        assert repository.list_runs() == (interrupted,)

        resumed = service("p-continuation").run(
            Provider(),
            (rich_context(),),
            archaeology_branch_seeds(),
            budget(),
            PARAMETERS,
            resume_from=interrupted,
            checkpoint_sink=repository.save_run,
        )
        repository.save_run(resumed)

        assert resumed.status is HypothesisRunStatus.COMPLETED
        assert repository.get_run(resumed.id) == resumed
        assert repository.get_run(interrupted.id) == interrupted
        assert repository.list_unfinished_runs() == ()
        assert repository.list_runs() == (interrupted, resumed)
    finally:
        reopened.close()


def test_interrupted_checkpoint_save_leaves_the_previous_checkpoint_whole(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection_ = connection()
    try:
        saved: list[HypothesisSearchRun] = []
        service("a").run(
            Provider(),
            (),
            archaeology_branch_seeds(),
            budget(),
            PARAMETERS,
            checkpoint_sink=saved.append,
        )
        repository = SQLiteHypothesisRunRepository(connection_)
        repository.save_run(saved[0])
        repository.save_run(saved[1])
        original = SQLiteHypothesisRunRepository._insert_node
        inserted = 0

        def failing_insert(self, run_id, ordinal, node) -> None:
            nonlocal inserted
            inserted += 1
            if inserted == 2:
                raise sqlite3.OperationalError("disk I/O error")
            original(self, run_id, ordinal, node)

        monkeypatch.setattr(SQLiteHypothesisRunRepository, "_insert_node", failing_insert)

        with pytest.raises(sqlite3.OperationalError, match="disk I/O error"):
            repository.save_run(saved[2])

        assert repository.get_run(saved[2].id) == saved[1]
        assert counted(connection_, "hypothesis_run_entities") == 2
        assert counted(connection_, "hypothesis_run_nodes") == 4
        assert counted(connection_, "hypothesis_run_nodes") == len(saved[1].graph.nodes)
    finally:
        connection_.close()


def test_run_from_another_schema_version_is_rejected_with_a_clear_error() -> None:
    connection_ = connection()
    try:
        saved: list[HypothesisSearchRun] = []
        service("v").run(
            Provider(),
            (rich_context(),),
            archaeology_branch_seeds(),
            budget(),
            PARAMETERS,
            checkpoint_sink=saved.append,
        )
        repository = SQLiteHypothesisRunRepository(connection_)
        payload = hypothesis_run_to_dict(saved[1])
        nodes = payload.pop("nodes")
        repository.save_run(saved[1])

        with pytest.raises(ValueError, match="serialization version"):
            hypothesis_run_from_dict({**payload, "serialization_version": 99, "nodes": nodes})
        with pytest.raises(ValueError, match="schema version"):
            hypothesis_run_from_dict({**payload, "schema_version": 99, "nodes": nodes})
        connection_.execute(
            "UPDATE hypothesis_run_nodes SET payload_json = ? WHERE ordinal = 1",
            (json.dumps({**nodes[0], "schema_version": 99}),),
        )
        connection_.commit()
        with pytest.raises(ValueError, match="schema version"):
            repository.get_run(saved[1].id)
        with pytest.raises(ValueError, match="schema version"):
            repository.list_runs()
    finally:
        connection_.close()


def test_migration_v10_preserves_v9_rows_and_adds_run_checkpoints() -> None:
    connection_ = sqlite3.connect(":memory:")
    try:
        assert apply_migrations(connection_, MIGRATIONS[:9]) == 9
        connection_.execute(
            """
            INSERT INTO analysis_workflow_entities(
                entity_kind, revision_id, stable_id, parent_id,
                ordinal, schema_version, payload_json
            ) VALUES ('section_family', 'family-revision', 'family', NULL, 1, 1, '{}')
            """
        )
        connection_.commit()

        assert apply_migrations(connection_) == CURRENT_SCHEMA_VERSION == 10
        assert (
            connection_.execute(
                "SELECT payload_json FROM analysis_workflow_entities WHERE revision_id = ?",
                ("family-revision",),
            ).fetchone()[0]
            == "{}"
        )
        run_columns = {
            row[1] for row in connection_.execute("PRAGMA table_info(hypothesis_run_entities)")
        }
        node_columns = {
            row[1] for row in connection_.execute("PRAGMA table_info(hypothesis_run_nodes)")
        }
        assert run_columns >= {
            "entity_kind",
            "revision_id",
            "stable_id",
            "ordinal",
            "schema_version",
            "payload_json",
        }
        assert node_columns >= {"run_id", "node_id", "ordinal", "schema_version", "payload_json"}
    finally:
        connection_.close()


def test_terminal_run_cannot_be_revised_and_a_checkpoint_must_extend_saved_nodes() -> None:
    connection_ = connection()
    try:
        saved: list[HypothesisSearchRun] = []

        def sink(snapshot: HypothesisSearchRun) -> None:
            if len(saved) == 2:
                raise OSError("disk full")
            saved.append(snapshot)

        failed = service("t").run(
            Provider(),
            (),
            archaeology_branch_seeds(),
            budget(),
            PARAMETERS,
            checkpoint_sink=sink,
        )
        assert failed.status is HypothesisRunStatus.FAILED
        assert len(failed.graph.nodes) == 8
        repository = SQLiteHypothesisRunRepository(connection_)
        repository.save_run(saved[0])
        repository.save_run(saved[1])
        after_first_stage = saved[1]

        reordered = replace(
            after_first_stage,
            graph=replace(
                after_first_stage.graph,
                nodes=(
                    after_first_stage.graph.nodes[1],
                    after_first_stage.graph.nodes[0],
                    *after_first_stage.graph.nodes[2:],
                ),
            ),
        )
        truncated = replace(
            after_first_stage,
            checkpoint=replace(after_first_stage.checkpoint, candidate_count=3),
            graph=replace(after_first_stage.graph, nodes=after_first_stage.graph.nodes[:3]),
        )
        restarted = replace(
            after_first_stage, started_at=after_first_stage.started_at + timedelta(seconds=1)
        )
        for stale in (reordered, truncated, restarted):
            with pytest.raises(RevisionConflictError):
                repository.save_run(stale)
        assert repository.get_run(after_first_stage.id) == after_first_stage
        assert counted(connection_, "hypothesis_run_entities") == 2
        assert counted(connection_, "hypothesis_run_nodes") == 4

        # The final state may carry a stage whose checkpoint never got written.
        repository.save_run(failed)
        assert repository.get_run(failed.id) == failed
        assert counted(connection_, "hypothesis_run_nodes") == 8
        with pytest.raises(RevisionConflictError, match="terminal"):
            repository.save_run(after_first_stage)
        assert repository.get_run(failed.id) == failed
    finally:
        connection_.close()


def test_node_lost_from_storage_is_never_resumed_silently() -> None:
    connection_ = connection()
    try:
        saved: list[HypothesisSearchRun] = []
        service("l").run(
            Provider(),
            (),
            archaeology_branch_seeds(),
            budget(),
            PARAMETERS,
            checkpoint_sink=saved.append,
        )
        repository = SQLiteHypothesisRunRepository(connection_)
        repository.save_run(saved[2])

        connection_.execute("DELETE FROM hypothesis_run_nodes WHERE ordinal = 3")
        connection_.commit()

        with pytest.raises(ValueError, match="missing"):
            repository.get_run(saved[2].id)
        with pytest.raises(ValueError, match="missing"):
            repository.list_unfinished_runs()
    finally:
        connection_.close()


def test_repository_port_is_satisfied_by_the_sqlite_implementation() -> None:
    connection_ = connection()
    try:
        repository: HypothesisRunRepository = SQLiteHypothesisRunRepository(connection_)
        assert repository.list_runs() == ()
        assert repository.list_unfinished_runs() == ()
        assert repository.get_run(entity("absent")) is None
    finally:
        connection_.close()
