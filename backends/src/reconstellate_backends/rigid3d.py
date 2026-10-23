"""Compatibility exports for shared core rigid-transform operations."""

from reconstellate_core.geometry3d_ops import (
    HomogeneousMatrix4D,
    RotationMatrix3D,
    apply_rotation,
    apply_transform,
    homogeneous_matrix_from_transform,
    quaternion_from_rotation_matrix,
    rotation_matrix_from_quaternion,
)

__all__ = [
    "HomogeneousMatrix4D",
    "RotationMatrix3D",
    "apply_rotation",
    "apply_transform",
    "homogeneous_matrix_from_transform",
    "quaternion_from_rotation_matrix",
    "rotation_matrix_from_quaternion",
]
