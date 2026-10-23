"""Dependency-free vector, frame and rigid-transform operations."""

from __future__ import annotations

from math import acos, isclose, sqrt

from reconstellate_core.geometry3d import Point3D, Quaternion, Transform3D
from reconstellate_core.identifiers import EntityId

RotationMatrix3D = tuple[
    tuple[float, float, float],
    tuple[float, float, float],
    tuple[float, float, float],
]
HomogeneousMatrix4D = tuple[
    tuple[float, float, float, float],
    tuple[float, float, float, float],
    tuple[float, float, float, float],
    tuple[float, float, float, float],
]


def add(first: Point3D, second: Point3D) -> Point3D:
    return Point3D(first.x + second.x, first.y + second.y, first.z + second.z)


def subtract(first: Point3D, second: Point3D) -> Point3D:
    return Point3D(first.x - second.x, first.y - second.y, first.z - second.z)


def scale(vector: Point3D, factor: float) -> Point3D:
    return Point3D(vector.x * factor, vector.y * factor, vector.z * factor)


def dot(first: Point3D, second: Point3D) -> float:
    return first.x * second.x + first.y * second.y + first.z * second.z


def cross(first: Point3D, second: Point3D) -> Point3D:
    return Point3D(
        first.y * second.z - first.z * second.y,
        first.z * second.x - first.x * second.z,
        first.x * second.y - first.y * second.x,
    )


def norm(vector: Point3D) -> float:
    return sqrt(dot(vector, vector))


def normalize(vector: Point3D) -> Point3D:
    length = norm(vector)
    if length <= 1e-15:
        raise ValueError("Cannot normalize a zero-length vector")
    return scale(vector, 1.0 / length)


def is_unit(vector: Point3D) -> bool:
    return isclose(norm(vector), 1.0, rel_tol=1e-9, abs_tol=1e-9)


def angle_between(first: Point3D, second: Point3D) -> float:
    return acos(min(1.0, max(-1.0, dot(normalize(first), normalize(second)))))


def rotation_matrix_from_quaternion(quaternion: Quaternion) -> RotationMatrix3D:
    w, x, y, z = quaternion.w, quaternion.x, quaternion.y, quaternion.z
    return (
        (1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)),
        (2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)),
        (2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)),
    )


def quaternion_from_rotation_matrix(matrix: RotationMatrix3D) -> Quaternion:
    m00, m01, m02 = matrix[0]
    m10, m11, m12 = matrix[1]
    m20, m21, m22 = matrix[2]
    trace = m00 + m11 + m22
    if trace > 0.0:
        factor = sqrt(trace + 1.0) * 2.0
        values = (0.25 * factor, (m21 - m12) / factor, (m02 - m20) / factor, (m10 - m01) / factor)
    elif m00 > m11 and m00 > m22:
        factor = sqrt(1.0 + m00 - m11 - m22) * 2.0
        values = ((m21 - m12) / factor, 0.25 * factor, (m01 + m10) / factor, (m02 + m20) / factor)
    elif m11 > m22:
        factor = sqrt(1.0 + m11 - m00 - m22) * 2.0
        values = ((m02 - m20) / factor, (m01 + m10) / factor, 0.25 * factor, (m12 + m21) / factor)
    else:
        factor = sqrt(1.0 + m22 - m00 - m11) * 2.0
        values = ((m10 - m01) / factor, (m02 + m20) / factor, (m12 + m21) / factor, 0.25 * factor)
    length = sqrt(sum(value * value for value in values))
    return Quaternion(*(value / length for value in values))


def apply_rotation(matrix: RotationMatrix3D, point: Point3D) -> Point3D:
    vector = (point.x, point.y, point.z)
    values = tuple(sum(row[index] * vector[index] for index in range(3)) for row in matrix)
    return Point3D(*values)


def apply_transform(transform: Transform3D, point: Point3D) -> Point3D:
    rotated = apply_rotation(rotation_matrix_from_quaternion(transform.rotation), point)
    return add(rotated, transform.translation)


def compose_transforms(
    first: Transform3D,
    second: Transform3D,
    *,
    transform_id: EntityId,
) -> Transform3D:
    """Compose transforms in application order: ``second(first(point))``."""

    if first.target_frame_id != second.source_frame_id:
        raise ValueError("Transform frames do not compose")
    second_rotation = rotation_matrix_from_quaternion(second.rotation)
    return Transform3D(
        transform_id,
        first.source_frame_id,
        second.target_frame_id,
        add(apply_rotation(second_rotation, first.translation), second.translation),
        multiply_quaternions(second.rotation, first.rotation),
    )


def homogeneous_matrix_from_transform(transform: Transform3D) -> HomogeneousMatrix4D:
    rotation = rotation_matrix_from_quaternion(transform.rotation)
    return (
        (*rotation[0], transform.translation.x),
        (*rotation[1], transform.translation.y),
        (*rotation[2], transform.translation.z),
        (0.0, 0.0, 0.0, 1.0),
    )


def multiply_quaternions(first: Quaternion, second: Quaternion) -> Quaternion:
    return Quaternion(
        first.w * second.w - first.x * second.x - first.y * second.y - first.z * second.z,
        first.w * second.x + first.x * second.w + first.y * second.z - first.z * second.y,
        first.w * second.y - first.x * second.z + first.y * second.w + first.z * second.x,
        first.w * second.z + first.x * second.y - first.y * second.x + first.z * second.w,
    )


def quaternion_between(first: Point3D, second: Point3D) -> Quaternion:
    source = normalize(first)
    target = normalize(second)
    cosine = dot(source, target)
    if cosine < -1.0 + 1e-12:
        trial = Point3D(1.0, 0.0, 0.0) if abs(source.x) < 0.9 else Point3D(0.0, 1.0, 0.0)
        axis = normalize(cross(source, trial))
        return Quaternion(0.0, axis.x, axis.y, axis.z)
    axis = cross(source, target)
    values = (1.0 + cosine, axis.x, axis.y, axis.z)
    length = sqrt(sum(value * value for value in values))
    return Quaternion(*(value / length for value in values))


def matrix_multiply(first: RotationMatrix3D, second: RotationMatrix3D) -> RotationMatrix3D:
    transposed = tuple(zip(*second, strict=True))
    return tuple(
        tuple(sum(a * b for a, b in zip(row, column, strict=True)) for column in transposed)
        for row in first
    )  # type: ignore[return-value]


def matrix_transpose(matrix: RotationMatrix3D) -> RotationMatrix3D:
    return tuple(zip(*matrix, strict=True))  # type: ignore[return-value]
