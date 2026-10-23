"""Dependency-free OBJ, PLY and STL readers behind the mesh IO contract."""

from __future__ import annotations

import hashlib
import struct
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

from reconstellate_contracts.backends import BackendIdentity, MeshLoadRequest, MeshLoadResult
from reconstellate_core.geometry3d import Point3D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.mesh_workspace import (
    MeshFormat,
    MeshGeometry,
    MeshObject,
    MeshUnitStatus,
    bounds_for_points,
)
from reconstellate_core.provenance import Parameter, Provenance


class MeshDecodeError(ValueError):
    """Raised when a source cannot be decoded as its declared mesh format."""


@dataclass(frozen=True, slots=True)
class _PlyProperty:
    name: str
    value_type: str | None = None
    count_type: str | None = None
    item_type: str | None = None

    @property
    def is_list(self) -> bool:
        return self.count_type is not None


@dataclass(frozen=True, slots=True)
class _PlyElement:
    name: str
    count: int
    properties: tuple[_PlyProperty, ...]


_PLY_SCALARS = {
    "char": "b",
    "int8": "b",
    "uchar": "B",
    "uint8": "B",
    "short": "h",
    "int16": "h",
    "ushort": "H",
    "uint16": "H",
    "int": "i",
    "int32": "i",
    "uint": "I",
    "uint32": "I",
    "float": "f",
    "float32": "f",
    "double": "d",
    "float64": "d",
}


class BuiltInMeshIOBackend:
    identity = BackendIdentity("builtin-mesh-io", "1.0")

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], EntityId] | None = None,
    ) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))
        self._id_factory = id_factory or EntityId.new

    def load(self, request: MeshLoadRequest) -> MeshLoadResult:
        path = Path(request.source_path)
        payload = path.read_bytes()
        digest = hashlib.sha256(payload).hexdigest()
        if (
            digest != request.source_fingerprint.sha256
            or len(payload) != request.source_fingerprint.byte_size
        ):
            raise MeshDecodeError(
                "Mesh source content no longer matches its registered fingerprint"
            )
        geometry = {
            MeshFormat.OBJ: self._read_obj,
            MeshFormat.PLY: self._read_ply,
            MeshFormat.STL: self._read_stl,
        }[request.mesh_format](payload)
        now = self._clock()
        provenance = Provenance(
            method_id="mesh.decode",
            implementation_id=self.identity.id,
            implementation_version=self.identity.version,
            parent_ids=(request.source_id,),
            parameters=(Parameter("mesh_format", request.mesh_format.value), *request.parameters),
            created_at=now,
        )
        mesh_object = MeshObject(
            id=self._id_factory(),
            source_id=request.source_id,
            source_fingerprint=request.source_fingerprint,
            mesh_format=request.mesh_format,
            coordinate_frame_id=self._id_factory(),
            length_unit=request.declared_unit,
            unit_status=(
                MeshUnitStatus.UNRESOLVED
                if request.declared_unit is None
                else MeshUnitStatus.USER_DECLARED
            ),
            vertex_count=len(geometry.vertices),
            triangle_count=len(geometry.triangles),
            bounds=geometry.bounds,
            provenance=provenance,
            created_at=now,
        )
        return MeshLoadResult(mesh_object, geometry, provenance)

    @staticmethod
    def _read_obj(payload: bytes) -> MeshGeometry:
        try:
            lines = payload.decode("utf-8-sig").splitlines()
        except UnicodeDecodeError as error:
            raise MeshDecodeError("OBJ source must be UTF-8 text") from error
        vertices: list[Point3D] = []
        triangles: list[tuple[int, int, int]] = []
        for line in lines:
            content = line.partition("#")[0].strip()
            if content.startswith("v "):
                values = content.split()
                if len(values) < 4:
                    raise MeshDecodeError("OBJ vertex requires x, y and z")
                vertices.append(Point3D(float(values[1]), float(values[2]), float(values[3])))
            elif content.startswith("f "):
                indexes = []
                for token in content.split()[1:]:
                    raw = int(token.partition("/")[0])
                    index = raw - 1 if raw > 0 else len(vertices) + raw
                    if index < 0 or index >= len(vertices):
                        raise MeshDecodeError("OBJ face references an invalid vertex")
                    indexes.append(index)
                if len(indexes) < 3:
                    raise MeshDecodeError("OBJ face requires at least three vertices")
                triangles.extend(
                    (indexes[0], indexes[index], indexes[index + 1])
                    for index in range(1, len(indexes) - 1)
                )
        return _geometry(vertices, triangles, "OBJ")

    @classmethod
    def _read_ply(cls, payload: bytes) -> MeshGeometry:
        header_end = payload.find(b"end_header")
        if header_end < 0:
            raise MeshDecodeError("PLY header is missing end_header")
        line_end = payload.find(b"\n", header_end)
        data_start = len(payload) if line_end < 0 else line_end + 1
        try:
            header = payload[:header_end].decode("ascii").splitlines()
        except UnicodeDecodeError as error:
            raise MeshDecodeError("PLY header must be ASCII") from error
        if not header or header[0].strip() != "ply":
            raise MeshDecodeError("PLY signature is missing")
        format_name, elements = cls._parse_ply_header(header)
        if format_name == "ascii":
            vertices, triangles = cls._read_ascii_ply(payload[data_start:], elements)
        elif format_name in ("binary_little_endian", "binary_big_endian"):
            vertices, triangles = cls._read_binary_ply(
                payload[data_start:],
                elements,
                "<" if format_name == "binary_little_endian" else ">",
            )
        else:
            raise MeshDecodeError(f"Unsupported PLY format: {format_name}")
        return _geometry(vertices, triangles, "PLY")

    @staticmethod
    def _parse_ply_header(lines: list[str]) -> tuple[str, tuple[_PlyElement, ...]]:
        format_name = ""
        elements: list[_PlyElement] = []
        current_name: str | None = None
        current_count = 0
        properties: list[_PlyProperty] = []
        for line in lines[1:]:
            parts = line.strip().split()
            if not parts or parts[0] in ("comment", "obj_info"):
                continue
            if parts[0] == "format" and len(parts) >= 2:
                format_name = parts[1]
            elif parts[0] == "element" and len(parts) == 3:
                if current_name is not None:
                    elements.append(_PlyElement(current_name, current_count, tuple(properties)))
                current_name, current_count = parts[1], int(parts[2])
                properties = []
            elif parts[0] == "property" and current_name is not None:
                if len(parts) == 3:
                    properties.append(_PlyProperty(parts[2], value_type=parts[1]))
                elif len(parts) == 5 and parts[1] == "list":
                    properties.append(
                        _PlyProperty(parts[4], count_type=parts[2], item_type=parts[3])
                    )
                else:
                    raise MeshDecodeError("Unsupported PLY property declaration")
        if current_name is not None:
            elements.append(_PlyElement(current_name, current_count, tuple(properties)))
        if not format_name or not elements:
            raise MeshDecodeError("PLY header lacks format or elements")
        return format_name, tuple(elements)

    @classmethod
    def _read_ascii_ply(
        cls, payload: bytes, elements: tuple[_PlyElement, ...]
    ) -> tuple[list[Point3D], list[tuple[int, int, int]]]:
        del cls
        try:
            lines = iter(payload.decode("ascii").splitlines())
        except UnicodeDecodeError as error:
            raise MeshDecodeError("ASCII PLY data is not ASCII") from error
        vertices: list[Point3D] = []
        triangles: list[tuple[int, int, int]] = []
        try:
            for element in elements:
                for _ in range(element.count):
                    tokens = iter(next(lines).split())
                    values: dict[str, float | list[int]] = {}
                    for prop in element.properties:
                        if prop.is_list:
                            count = int(next(tokens))
                            values[prop.name] = [int(next(tokens)) for _ in range(count)]
                        else:
                            values[prop.name] = float(next(tokens))
                    _append_ply_element(element.name, values, vertices, triangles)
        except (StopIteration, ValueError) as error:
            raise MeshDecodeError("ASCII PLY payload is truncated or invalid") from error
        return vertices, triangles

    @classmethod
    def _read_binary_ply(
        cls,
        payload: bytes,
        elements: tuple[_PlyElement, ...],
        endian: str,
    ) -> tuple[list[Point3D], list[tuple[int, int, int]]]:
        stream = BytesIO(payload)
        vertices: list[Point3D] = []
        triangles: list[tuple[int, int, int]] = []
        try:
            for element in elements:
                for _ in range(element.count):
                    values: dict[str, float | list[int]] = {}
                    for prop in element.properties:
                        if prop.is_list:
                            count = int(cls._unpack_ply(stream, prop.count_type, endian))
                            values[prop.name] = [
                                int(cls._unpack_ply(stream, prop.item_type, endian))
                                for _ in range(count)
                            ]
                        else:
                            values[prop.name] = float(
                                cls._unpack_ply(stream, prop.value_type, endian)
                            )
                    _append_ply_element(element.name, values, vertices, triangles)
        except (EOFError, KeyError, struct.error, ValueError) as error:
            raise MeshDecodeError("Binary PLY payload is truncated or invalid") from error
        return vertices, triangles

    @staticmethod
    def _unpack_ply(stream: BytesIO, value_type: str | None, endian: str) -> int | float:
        if value_type not in _PLY_SCALARS:
            raise KeyError(value_type)
        format_code = endian + _PLY_SCALARS[value_type]
        size = struct.calcsize(format_code)
        payload = stream.read(size)
        if len(payload) != size:
            raise EOFError
        return struct.unpack(format_code, payload)[0]

    @staticmethod
    def _read_stl(payload: bytes) -> MeshGeometry:
        if len(payload) >= 84:
            triangle_count = struct.unpack_from("<I", payload, 80)[0]
            if len(payload) == 84 + triangle_count * 50:
                return _read_binary_stl(payload, triangle_count)
        return _read_ascii_stl(payload)


def _append_ply_element(
    element_name: str,
    values: dict[str, float | list[int]],
    vertices: list[Point3D],
    triangles: list[tuple[int, int, int]],
) -> None:
    if element_name == "vertex":
        try:
            coordinates = (values["x"], values["y"], values["z"])
        except KeyError as error:
            raise MeshDecodeError("PLY vertex requires scalar x, y and z") from error
        if any(not isinstance(value, float) for value in coordinates):
            raise MeshDecodeError("PLY vertex requires scalar x, y and z")
        x, y, z = coordinates
        assert isinstance(x, float) and isinstance(y, float) and isinstance(z, float)
        vertices.append(Point3D(x, y, z))
    elif element_name == "face":
        indexes = values.get("vertex_indices", values.get("vertex_index"))
        if not isinstance(indexes, list) or len(indexes) < 3:
            raise MeshDecodeError("PLY face requires a vertex index list")
        triangles.extend(
            (indexes[0], indexes[index], indexes[index + 1])
            for index in range(1, len(indexes) - 1)
        )


def _read_binary_stl(payload: bytes, triangle_count: int) -> MeshGeometry:
    vertices: list[Point3D] = []
    triangles: list[tuple[int, int, int]] = []
    offset = 84
    for _ in range(triangle_count):
        values = struct.unpack_from("<12fH", payload, offset)
        first = len(vertices)
        vertices.extend(
            Point3D(*values[index : index + 3]) for index in (3, 6, 9)
        )
        triangles.append((first, first + 1, first + 2))
        offset += 50
    return _geometry(vertices, triangles, "binary STL")


def _read_ascii_stl(payload: bytes) -> MeshGeometry:
    try:
        lines = payload.decode("ascii").splitlines()
    except UnicodeDecodeError as error:
        raise MeshDecodeError("STL is neither valid binary nor ASCII") from error
    vertices: list[Point3D] = []
    triangles: list[tuple[int, int, int]] = []
    pending: list[Point3D] = []
    for line in lines:
        parts = line.strip().split()
        if parts and parts[0].casefold() == "vertex" and len(parts) == 4:
            pending.append(Point3D(float(parts[1]), float(parts[2]), float(parts[3])))
            if len(pending) == 3:
                first = len(vertices)
                vertices.extend(pending)
                triangles.append((first, first + 1, first + 2))
                pending = []
    if pending:
        raise MeshDecodeError("ASCII STL contains an incomplete triangle")
    return _geometry(vertices, triangles, "ASCII STL")


def _geometry(
    vertices: list[Point3D], triangles: list[tuple[int, int, int]], label: str
) -> MeshGeometry:
    if len(vertices) < 3 or not triangles:
        raise MeshDecodeError(f"{label} contains no triangle mesh")
    try:
        return MeshGeometry(tuple(vertices), tuple(triangles), bounds_for_points(tuple(vertices)))
    except ValueError as error:
        raise MeshDecodeError(f"{label} geometry is invalid: {error}") from error
