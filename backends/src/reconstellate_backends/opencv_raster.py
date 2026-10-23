"""Deterministic OpenCV preprocessing for raster-profile digitisation."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module
from math import ceil, floor, isfinite
from statistics import median
from typing import Any, Literal

from reconstellate_contracts.backends import (
    BackendIdentity,
    RasterCandidateProposal,
    RasterRequest,
    RasterResult,
)
from reconstellate_core.digitisation import CandidateScore
from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter, Provenance, Uncertainty
from reconstellate_core.raster import ProfileSectionSide

from reconstellate_backends.errors import BackendCancelledError, BackendUnavailableError

ContrastMode = Literal["none", "clahe"]
ThresholdMode = Literal["fixed", "otsu", "adaptive_gaussian"]
ForegroundPolarity = Literal["dark", "light"]


class RasterDecodeError(ValueError):
    """Raised when encoded raster bytes cannot satisfy their declared metadata."""


@dataclass(frozen=True, slots=True)
class OpenCVPreprocessingConfig:
    """Every value that can affect preprocessing output."""

    contrast_mode: ContrastMode = "clahe"
    clahe_clip_limit: float = 2.0
    clahe_tile_grid_size: int = 8
    threshold_mode: ThresholdMode = "otsu"
    fixed_threshold: int = 127
    adaptive_block_size: int = 31
    adaptive_c: float = 5.0
    foreground_polarity: ForegroundPolarity = "dark"
    cleanup_open_kernel: int = 1
    cleanup_close_kernel: int = 3
    minimum_component_area: int = 8
    maximum_components: int = 32

    def __post_init__(self) -> None:
        if self.contrast_mode not in {"none", "clahe"}:
            raise ValueError("Unsupported OpenCV contrast mode")
        if self.threshold_mode not in {"fixed", "otsu", "adaptive_gaussian"}:
            raise ValueError("Unsupported OpenCV threshold mode")
        if self.foreground_polarity not in {"dark", "light"}:
            raise ValueError("Unsupported OpenCV foreground polarity")
        if not isfinite(self.clahe_clip_limit) or self.clahe_clip_limit <= 0.0:
            raise ValueError("CLAHE clip limit must be finite and positive")
        if self.clahe_tile_grid_size < 1:
            raise ValueError("CLAHE tile grid size must be positive")
        if not 0 <= self.fixed_threshold <= 255:
            raise ValueError("Fixed threshold must be within [0, 255]")
        if self.adaptive_block_size < 3 or self.adaptive_block_size % 2 == 0:
            raise ValueError("Adaptive threshold block size must be odd and at least 3")
        if not isfinite(self.adaptive_c):
            raise ValueError("Adaptive threshold constant must be finite")
        for name, value in (
            ("cleanup open kernel", self.cleanup_open_kernel),
            ("cleanup close kernel", self.cleanup_close_kernel),
        ):
            if value < 1 or value % 2 == 0:
                raise ValueError(f"OpenCV {name} must be a positive odd integer")
        if self.minimum_component_area < 1:
            raise ValueError("Minimum component area must be positive")
        if self.maximum_components < 1:
            raise ValueError("Maximum component count must be positive")

    def provenance_parameters(self) -> tuple[Parameter, ...]:
        """Return a canonical, complete record of the effective preprocessing policy."""

        values: dict[str, str | int | float | bool | None] = {
            "adaptive_block_size": self.adaptive_block_size,
            "adaptive_c": self.adaptive_c,
            "clahe_clip_limit": self.clahe_clip_limit,
            "clahe_tile_grid_size": self.clahe_tile_grid_size,
            "cleanup_close_kernel": self.cleanup_close_kernel,
            "cleanup_kernel_shape": "ellipse",
            "cleanup_open_kernel": self.cleanup_open_kernel,
            "component_connectivity": 8,
            "contrast_mode": self.contrast_mode,
            "fixed_threshold": self.fixed_threshold,
            "foreground_polarity": self.foreground_polarity,
            "maximum_components": self.maximum_components,
            "minimum_component_area": self.minimum_component_area,
            "roi_rounding": "floor_top_left_ceil_bottom_right",
            "threshold_mode": self.threshold_mode,
        }
        return tuple(Parameter(name, values[name]) for name in sorted(values))


@dataclass(frozen=True, slots=True)
class ConnectedComponent:
    """One selected foreground component in ROI-local pixel coordinates."""

    source_label: int
    area: int
    x: int
    y: int
    width: int
    height: int
    centroid_x: float
    centroid_y: float


@dataclass(frozen=True, slots=True)
class OpenCVPreprocessingResult:
    roi_origin_x: int
    roi_origin_y: int
    grayscale: Any
    threshold_mask: Any
    selected_mask: Any
    components: tuple[ConnectedComponent, ...]
    parameters: tuple[Parameter, ...]
    runtime_version: str


class OpenCVRasterPreprocessor:
    """Decode and segment one frozen ROI without interpreting profile geometry."""

    def __init__(self, config: OpenCVPreprocessingConfig | None = None) -> None:
        self.config = config or OpenCVPreprocessingConfig()

    def preprocess(self, request: RasterRequest) -> OpenCVPreprocessingResult:
        try:
            cv2 = import_module("cv2")
            numpy = import_module("numpy")
        except ModuleNotFoundError as error:
            raise BackendUnavailableError(
                "OpenCV raster preprocessing requires optional numpy and opencv-python-headless"
            ) from error

        encoded = numpy.frombuffer(request.raster.image_bytes, dtype=numpy.uint8)
        decoded = cv2.imdecode(encoded, cv2.IMREAD_UNCHANGED)
        if decoded is None:
            raise RasterDecodeError("OpenCV could not decode the raster bytes")
        height, width = decoded.shape[:2]
        if (width, height) != (request.raster.pixel_width, request.raster.pixel_height):
            raise RasterDecodeError(
                "Decoded raster dimensions do not match the frozen request metadata"
            )

        grayscale = self._grayscale(cv2, decoded)
        left = floor(request.region_top_left.x)
        top = floor(request.region_top_left.y)
        right = ceil(request.region_bottom_right.x)
        bottom = ceil(request.region_bottom_right.y)
        roi = grayscale[top:bottom, left:right].copy()
        if roi.size == 0:
            raise RasterDecodeError("Rounded raster ROI is empty")

        contrasted = self._apply_contrast(cv2, roi)
        threshold_mask = self._threshold(cv2, contrasted)
        cleaned = self._cleanup(cv2, threshold_mask)
        components, selected_mask = self._select_components(cv2, numpy, cleaned)

        for array in (contrasted, cleaned, selected_mask):
            array.setflags(write=False)
        return OpenCVPreprocessingResult(
            roi_origin_x=left,
            roi_origin_y=top,
            grayscale=contrasted,
            threshold_mask=cleaned,
            selected_mask=selected_mask,
            components=components,
            parameters=self.config.provenance_parameters(),
            runtime_version=str(getattr(cv2, "__version__", "unknown")),
        )

    def select_components(self, mask: Any) -> tuple[tuple[ConnectedComponent, ...], Any]:
        """Apply the configured deterministic component policy to a derived mask."""

        try:
            cv2 = import_module("cv2")
            numpy = import_module("numpy")
        except ModuleNotFoundError as error:
            raise BackendUnavailableError(
                "OpenCV raster preprocessing requires optional numpy and opencv-python-headless"
            ) from error
        components, selected_mask = self._select_components(cv2, numpy, mask)
        selected_mask.setflags(write=False)
        return components, selected_mask

    @staticmethod
    def _grayscale(cv2: Any, decoded: Any) -> Any:
        if decoded.ndim == 2:
            return decoded.copy()
        if decoded.ndim != 3:
            raise RasterDecodeError("OpenCV decoded an unsupported raster shape")
        channels = decoded.shape[2]
        if channels == 3:
            return cv2.cvtColor(decoded, cv2.COLOR_BGR2GRAY)
        if channels == 4:
            return cv2.cvtColor(decoded, cv2.COLOR_BGRA2GRAY)
        raise RasterDecodeError(f"OpenCV decoded an unsupported channel count: {channels}")

    def _apply_contrast(self, cv2: Any, grayscale: Any) -> Any:
        if self.config.contrast_mode == "none":
            return grayscale.copy()
        clahe = cv2.createCLAHE(
            clipLimit=self.config.clahe_clip_limit,
            tileGridSize=(
                self.config.clahe_tile_grid_size,
                self.config.clahe_tile_grid_size,
            ),
        )
        return clahe.apply(grayscale)

    def _threshold(self, cv2: Any, grayscale: Any) -> Any:
        polarity = (
            cv2.THRESH_BINARY_INV
            if self.config.foreground_polarity == "dark"
            else cv2.THRESH_BINARY
        )
        if self.config.threshold_mode == "fixed":
            _, result = cv2.threshold(
                grayscale,
                self.config.fixed_threshold,
                255,
                polarity,
            )
            return result
        if self.config.threshold_mode == "otsu":
            _, result = cv2.threshold(grayscale, 0, 255, polarity | cv2.THRESH_OTSU)
            return result
        adaptive_method = cv2.ADAPTIVE_THRESH_GAUSSIAN_C
        return cv2.adaptiveThreshold(
            grayscale,
            255,
            adaptive_method,
            polarity,
            self.config.adaptive_block_size,
            self.config.adaptive_c,
        )

    def _cleanup(self, cv2: Any, mask: Any) -> Any:
        result = mask.copy()
        if self.config.cleanup_open_kernel > 1:
            kernel = cv2.getStructuringElement(
                cv2.MORPH_ELLIPSE,
                (self.config.cleanup_open_kernel, self.config.cleanup_open_kernel),
            )
            result = cv2.morphologyEx(result, cv2.MORPH_OPEN, kernel, iterations=1)
        if self.config.cleanup_close_kernel > 1:
            kernel = cv2.getStructuringElement(
                cv2.MORPH_ELLIPSE,
                (self.config.cleanup_close_kernel, self.config.cleanup_close_kernel),
            )
            result = cv2.morphologyEx(result, cv2.MORPH_CLOSE, kernel, iterations=1)
        return result

    def _select_components(
        self,
        cv2: Any,
        numpy: Any,
        mask: Any,
    ) -> tuple[tuple[ConnectedComponent, ...], Any]:
        count, labels, stats, centroids = cv2.connectedComponentsWithStats(
            mask,
            connectivity=8,
            ltype=cv2.CV_32S,
        )
        candidates = [
            ConnectedComponent(
                source_label=label,
                area=int(stats[label, cv2.CC_STAT_AREA]),
                x=int(stats[label, cv2.CC_STAT_LEFT]),
                y=int(stats[label, cv2.CC_STAT_TOP]),
                width=int(stats[label, cv2.CC_STAT_WIDTH]),
                height=int(stats[label, cv2.CC_STAT_HEIGHT]),
                centroid_x=float(centroids[label, 0]),
                centroid_y=float(centroids[label, 1]),
            )
            for label in range(1, count)
            if int(stats[label, cv2.CC_STAT_AREA]) >= self.config.minimum_component_area
        ]
        candidates.sort(key=lambda item: (-item.area, item.y, item.x, item.source_label))
        selected = tuple(candidates[: self.config.maximum_components])
        selected_mask = numpy.zeros(mask.shape, dtype=numpy.uint8)
        for component in selected:
            selected_mask[labels == component.source_label] = 255
        return selected, selected_mask


@dataclass(frozen=True, slots=True)
class OpenCVRasterConfig:
    """Complete configuration for selected-side contour proposals."""

    preprocessing: OpenCVPreprocessingConfig = OpenCVPreprocessingConfig()
    axis_exclusion_width: float = 1.5
    contour_approximation_epsilon: float = 1.0
    minimum_vector_points: int = 3
    loop_endpoint_band_fraction: float = 0.15
    minimum_material_thickness: float = 2.0
    target_component_rank: int = 0

    def __post_init__(self) -> None:
        if not isfinite(self.axis_exclusion_width) or self.axis_exclusion_width < 0.0:
            raise ValueError("Axis exclusion width must be finite and non-negative")
        if (
            not isfinite(self.contour_approximation_epsilon)
            or self.contour_approximation_epsilon <= 0.0
        ):
            raise ValueError("Contour approximation epsilon must be finite and positive")
        if self.minimum_vector_points < 2:
            raise ValueError("Minimum vector point count must be at least two")
        if (
            not isfinite(self.loop_endpoint_band_fraction)
            or not 0.0 < self.loop_endpoint_band_fraction < 0.5
        ):
            raise ValueError("Loop endpoint band fraction must be between zero and one half")
        if (
            not isfinite(self.minimum_material_thickness)
            or self.minimum_material_thickness <= 0.0
        ):
            raise ValueError("Minimum material thickness must be finite and positive")
        if self.target_component_rank < 0:
            raise ValueError("Target component rank must be zero or positive")

    def provenance_parameters(self) -> tuple[Parameter, ...]:
        values = {
            parameter.name: parameter.value
            for parameter in self.preprocessing.provenance_parameters()
        }
        values.update(
            {
                "axis_exclusion_width": self.axis_exclusion_width,
                "contour_approximation_epsilon": self.contour_approximation_epsilon,
                "loop_endpoint_band_fraction": self.loop_endpoint_band_fraction,
                "minimum_material_thickness": self.minimum_material_thickness,
                "minimum_vector_points": self.minimum_vector_points,
                "section_side_policy": "directed_image_cross_product",
                "target_component_rank": self.target_component_rank,
                "vector_source": "selected_component_external_contour",
            }
        )
        return tuple(Parameter(name, values[name]) for name in sorted(values))


class OpenCVRasterBackend:
    """Propose open vector contours from only the selected side of a raster axis."""

    identity = BackendIdentity(id="opencv-raster", version="adapter-v1")

    def __init__(self, config: OpenCVRasterConfig | None = None) -> None:
        self.config = config or OpenCVRasterConfig()
        self._preprocessor = OpenCVRasterPreprocessor(self.config.preprocessing)

    @property
    def parameters(self) -> tuple[Parameter, ...]:
        return self.config.provenance_parameters()

    def digitise(self, request: RasterRequest) -> RasterResult:
        return self.digitise_controlled(request, lambda *_args: None, lambda: False)

    def digitise_controlled(
        self,
        request: RasterRequest,
        report: Callable[[str, str, int | None, int | None], None],
        cancellation_requested: Callable[[], bool],
    ) -> RasterResult:
        def checkpoint(
            stage: str,
            message_key: str,
            current: int,
            total: int,
        ) -> None:
            if cancellation_requested():
                raise BackendCancelledError(f"Raster digitisation cancelled before {stage}")
            report(stage, message_key, current, total)

        if request.parameters != self.parameters:
            raise ValueError(
                "OpenCV raster request must freeze the backend's complete effective parameters"
            )
        try:
            cv2 = import_module("cv2")
            numpy = import_module("numpy")
        except ModuleNotFoundError as error:
            raise BackendUnavailableError(
                "OpenCV raster digitisation requires optional numpy and opencv-python-headless"
            ) from error

        checkpoint("preprocess", "raster.preprocess", 0, 4)
        preprocessed = self._preprocessor.preprocess(request)
        checkpoint("section-side", "raster.section_side", 1, 4)
        derivation_parents = self._derivation_parent_ids(request)
        selected_side = self._selected_side_mask(numpy, request, preprocessed)
        side_foreground = numpy.where(
            selected_side,
            preprocessed.threshold_mask,
            numpy.uint8(0),
        ).astype(numpy.uint8, copy=False)
        components, selected_mask = self._preprocessor.select_components(side_foreground)
        checkpoint("components", "raster.components", 2, 4)
        ranked_components = tuple(enumerate(components, start=1))
        if self.config.target_component_rank:
            ranked_components = tuple(
                item
                for item in ranked_components
                if item[0] == self.config.target_component_rank
            )
        proposals: list[RasterCandidateProposal] = []
        roi_area = int(selected_mask.shape[0] * selected_mask.shape[1])
        for progress_index, (selection_rank, component) in enumerate(ranked_components):
            if cancellation_requested():
                raise BackendCancelledError("Raster digitisation cancelled during vectorisation")
            report(
                "vectorise",
                "raster.vectorise",
                progress_index,
                max(len(ranked_components), 1),
            )
            component_mask = numpy.zeros(selected_mask.shape, dtype=numpy.uint8)
            component_mask[
                self._component_pixels(cv2, side_foreground, component.source_label)
            ] = 255
            points, closed = self._vector_points(
                cv2,
                component_mask,
                preprocessed,
                request,
            )
            if len(points) < self.config.minimum_vector_points:
                continue
            transformed = tuple(request.coordinate_transform.apply(point) for point in points)
            profile = Profile2D(
                id=EntityId.new(),
                geometry=Curve2D(transformed, closed=closed),
                unit=request.profile_unit,
                coordinate_frame_id=request.profile_frame_id,
            )
            area_fraction = component.area / roi_area
            confidence = min(1.0, area_fraction * 8.0)
            candidate_parameters = (
                Parameter("component_area_pixels", component.area),
                Parameter(
                    "component_bbox_pixels",
                    f"{component.x},{component.y},{component.width},{component.height}",
                ),
                Parameter("component_selection_rank", selection_rank),
                Parameter(
                    "contour_extent",
                    "complete_material_section" if closed else "partial",
                ),
                Parameter("contour_points", len(points)),
                Parameter("contour_topology", "closed_loop" if closed else "open_chain"),
                Parameter("observed_section_side", request.section_side.value),
                Parameter("source_component_label", component.source_label),
            )
            provenance = Provenance(
                method_id="digitise.raster.opencv.contour",
                implementation_id=self.identity.id,
                implementation_version=self.identity.version,
                parent_ids=derivation_parents,
                parameters=candidate_parameters,
                uncertainty=(
                    request.coordinate_transform.provenance.uncertainty
                    or Uncertainty(
                        confidence=confidence,
                        note="Foreground-area heuristic; candidate requires explicit review.",
                    )
                ),
                external_reference="https://opencv.org/",
            )
            proposals.append(
                RasterCandidateProposal(
                    profile=profile,
                    rank=len(proposals) + 1,
                    provenance=provenance,
                    raw_score=CandidateScore(
                        metric_id="raster.foreground_area_fraction",
                        metric_version="1",
                        value=area_fraction,
                        higher_is_better=True,
                    ),
                )
            )
        checkpoint("complete", "raster.complete", 4, 4)
        run_provenance = Provenance(
            method_id="digitise.raster.opencv",
            implementation_id=self.identity.id,
            implementation_version=self.identity.version,
            parent_ids=derivation_parents,
            parameters=request.parameters,
            uncertainty=request.coordinate_transform.provenance.uncertainty,
            external_reference="https://opencv.org/",
        )
        return RasterResult(request.evidence_id, run_provenance, tuple(proposals))

    @staticmethod
    def _derivation_parent_ids(request: RasterRequest) -> tuple[EntityId, ...]:
        return (
            request.evidence_id,
            request.page_id,
            request.profile_region_revision_id,
            request.axis_revision_id,
            request.coordinate_transform.id,
        )

    def _selected_side_mask(
        self,
        numpy: Any,
        request: RasterRequest,
        preprocessed: OpenCVPreprocessingResult,
    ) -> Any:
        height, width = preprocessed.threshold_mask.shape
        local_y, local_x = numpy.indices((height, width), dtype=float)
        pixel_x = local_x + preprocessed.roi_origin_x + 0.5
        pixel_y = local_y + preprocessed.roi_origin_y + 0.5
        axis_dx = request.axis_end.x - request.axis_start.x
        axis_dy = request.axis_end.y - request.axis_start.y
        axis_length = (axis_dx * axis_dx + axis_dy * axis_dy) ** 0.5
        signed_distance = (
            axis_dx * (pixel_y - request.axis_start.y)
            - axis_dy * (pixel_x - request.axis_start.x)
        ) / axis_length
        if request.section_side is ProfileSectionSide.LEFT:
            return signed_distance > self.config.axis_exclusion_width
        return signed_distance < -self.config.axis_exclusion_width

    @staticmethod
    def _component_pixels(cv2: Any, mask: Any, source_label: int) -> Any:
        _count, labels = cv2.connectedComponents(mask, connectivity=8, ltype=cv2.CV_32S)
        return labels == source_label

    def _vector_points(
        self,
        cv2: Any,
        component_mask: Any,
        preprocessed: OpenCVPreprocessingResult,
        request: RasterRequest,
    ) -> tuple[tuple[Point2D, ...], bool]:
        contours, hierarchy = cv2.findContours(
            component_mask,
            cv2.RETR_CCOMP,
            cv2.CHAIN_APPROX_NONE,
        )
        if not contours:
            return (), False
        external_indices = (
            tuple(range(len(contours)))
            if hierarchy is None
            else tuple(
                index
                for index in range(len(contours))
                if int(hierarchy[0][index][3]) == -1
            )
        )
        contour_index = max(
            external_indices,
            key=lambda index: cv2.arcLength(contours[index], closed=True),
        )
        contour = contours[contour_index]
        approximated = cv2.approxPolyDP(
            contour,
            self.config.contour_approximation_epsilon,
            closed=True,
        )
        points = tuple(
            Point2D(
                preprocessed.roi_origin_x + float(item[0][0]) + 0.5,
                preprocessed.roi_origin_y + float(item[0][1]) + 0.5,
            )
            for item in approximated
        )
        if len(points) > 1 and points[0] == points[-1]:
            points = points[:-1]
        has_observed_hole = hierarchy is not None and int(hierarchy[0][contour_index][2]) != -1
        if not has_observed_hole:
            return points, False
        canonical = self._canonical_material_loop(points, request)
        if canonical is None:
            return points, False
        return canonical, True

    def _canonical_material_loop(
        self,
        points: tuple[Point2D, ...],
        request: RasterRequest,
    ) -> tuple[Point2D, ...] | None:
        """Order an observed loop outer → base → inner → rim, or reject classification."""

        if len(points) < 4:
            return None
        axis_dx = request.axis_end.x - request.axis_start.x
        axis_dy = request.axis_end.y - request.axis_start.y
        axis_length = (axis_dx * axis_dx + axis_dy * axis_dy) ** 0.5
        axis_x = axis_dx / axis_length
        axis_y = axis_dy / axis_length
        side_sign = 1.0 if request.section_side is ProfileSectionSide.LEFT else -1.0

        def coordinates(point: Point2D) -> tuple[float, float]:
            offset_x = point.x - request.axis_start.x
            offset_y = point.y - request.axis_start.y
            longitudinal = axis_x * offset_x + axis_y * offset_y
            signed_radial = (axis_x * offset_y - axis_y * offset_x) * side_sign
            return longitudinal, signed_radial

        projected = tuple(coordinates(point) for point in points)
        if any(radial <= self.config.axis_exclusion_width for _longitudinal, radial in projected):
            return None
        longitudinal_values = tuple(item[0] for item in projected)
        low = min(longitudinal_values)
        high = max(longitudinal_values)
        span = high - low
        if span <= 0.0:
            return None
        band = span * self.config.loop_endpoint_band_fraction
        top_indices = tuple(
            index
            for index, (longitudinal, _radial) in enumerate(projected)
            if longitudinal <= low + band
        )
        bottom_indices = tuple(
            index
            for index, (longitudinal, _radial) in enumerate(projected)
            if longitudinal >= high - band
        )
        if not top_indices or not bottom_indices:
            return None
        top_outer = max(top_indices, key=lambda index: projected[index][1])
        bottom_outer = max(bottom_indices, key=lambda index: projected[index][1])
        if top_outer == bottom_outer:
            return None

        forward = self._cyclic_indices(len(points), top_outer, 1)
        backward = self._cyclic_indices(len(points), top_outer, -1)
        forward_to_base = forward[: forward.index(bottom_outer) + 1]
        backward_to_base = backward[: backward.index(bottom_outer) + 1]
        forward_radius = median(projected[index][1] for index in forward_to_base)
        backward_radius = median(projected[index][1] for index in backward_to_base)
        ordered_indices = forward if forward_radius >= backward_radius else backward

        top_radials = tuple(projected[index][1] for index in top_indices)
        bottom_radials = tuple(projected[index][1] for index in bottom_indices)
        if (
            max(top_radials) - min(top_radials) < self.config.minimum_material_thickness
            or max(bottom_radials) - min(bottom_radials)
            < self.config.minimum_material_thickness
        ):
            return None
        if min(top_radials) <= (
            self.config.axis_exclusion_width + self.config.minimum_material_thickness
        ):
            return None
        return tuple(points[index] for index in ordered_indices)

    @staticmethod
    def _cyclic_indices(length: int, start: int, step: int) -> tuple[int, ...]:
        return tuple((start + step * offset) % length for offset in range(length))
