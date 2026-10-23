from __future__ import annotations

import pytest
from reconstellate_backends.repair_ground_truth import parse_repair_ground_truth
from reconstellate_core.identifiers import EntityId
from reconstellate_core.serialization import (
    UnsupportedSchemaVersionError,
    ground_truth_from_dict,
    ground_truth_to_dict,
)
from reconstellate_core.units import LengthUnit


def test_repair_ground_truth_converts_to_neutral_roundtrippable_schema() -> None:
    assembly = parse_repair_ground_truth(
        {
            "RPf_0001": {
                "location": [10.0, 20.0, 30.0],
                "rotation_euler": [0.0, 0.0, 0.0],
                "rotation_quaternion": [2.0, 0.0, 0.0, 0.0],
            }
        },
        assembly_id=EntityId("assembly-1"),
        target_frame_id=EntityId("assembly-frame"),
        length_unit=LengthUnit.MILLIMETRE,
    )

    restored = ground_truth_from_dict(ground_truth_to_dict(assembly))

    assert restored == assembly
    assert restored.fragments[0].mesh_reference == "RPf_0001.obj"
    assert restored.fragments[0].transform.rotation.w == 1.0


def test_repair_ground_truth_rejects_implicit_or_invalid_vectors() -> None:
    with pytest.raises(ValueError):
        parse_repair_ground_truth(
            {"fragment": {"location": [0.0, 1.0]}},
            assembly_id=EntityId("assembly-1"),
            target_frame_id=EntityId("assembly-frame"),
            length_unit=LengthUnit.MILLIMETRE,
        )


def test_ground_truth_rejects_unknown_schema_version() -> None:
    with pytest.raises(UnsupportedSchemaVersionError):
        ground_truth_from_dict({"schema_version": 99})
