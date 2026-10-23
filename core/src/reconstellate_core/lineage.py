"""Local lineage graph invariants independent of repositories and persistence."""

from __future__ import annotations

from dataclasses import dataclass

from reconstellate_core.identifiers import EntityId


@dataclass(frozen=True, slots=True)
class LineageNode:
    id: EntityId
    parent_ids: tuple[EntityId, ...]

    def __post_init__(self) -> None:
        if self.id in self.parent_ids:
            raise ValueError("Lineage node must not be its own parent")
        if len(self.parent_ids) != len(set(self.parent_ids)):
            raise ValueError("Lineage parent ids must be unique")


def validate_lineage_graph(nodes: tuple[LineageNode, ...]) -> None:
    """Reject duplicate nodes and cycles formed by parents present in this graph."""
    by_id = {node.id: node for node in nodes}
    if len(by_id) != len(nodes):
        raise ValueError("Lineage node ids must be unique")
    visiting: set[EntityId] = set()
    visited: set[EntityId] = set()

    def visit(node_id: EntityId) -> None:
        if node_id in visiting:
            raise ValueError("Lineage graph must be acyclic")
        if node_id in visited:
            return
        visiting.add(node_id)
        for parent_id in by_id[node_id].parent_ids:
            if parent_id in by_id:
                visit(parent_id)
        visiting.remove(node_id)
        visited.add(node_id)

    for node_id in by_id:
        visit(node_id)
