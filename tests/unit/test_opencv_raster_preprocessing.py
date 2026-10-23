from __future__ import annotations

from dataclasses import replace
from importlib import import_module
from math import hypot

import pytest
from reconstellate_backends.errors import BackendCancelledError
from reconstellate_backends.opencv_raster import (
    OpenCVPreprocessingConfig,
    OpenCVRasterBackend,
    OpenCVRasterConfig,
    OpenCVRasterPreprocessor,
    RasterDecodeError,
)
from reconstellate_contracts.backends import RasterImageInput
from reconstellate_core.provenance import Provenance, Uncertainty
from reconstellate_core.raster import PixelPoint, ProfileSectionSide
from reconstellate_core.units import LengthUnit

from tests.unit.test_backend_contracts import make_raster_request


def encoded_test_raster() -> tuple[bytes, int, int]:
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")
    image = numpy.full((60, 80, 3), 245, dtype=numpy.uint8)
    cv2.rectangle(image, (20, 12), (27, 45), (35, 35, 35), thickness=-1)
    cv2.rectangle(image, (48, 18), (53, 41), (65, 65, 65), thickness=-1)
    image[8, 12] = (0, 0, 0)
    success, encoded = cv2.imencode(".png", image)
    assert success
    return bytes(encoded), 80, 60


def encoded_material_section(kind: str) -> tuple[bytes, int, int]:
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")
    image = numpy.full((70, 80, 3), 245, dtype=numpy.uint8)
    if kind == "closed":
        cv2.rectangle(image, (45, 10), (65, 55), (25, 25, 25), thickness=3)
    elif kind == "open":
        cv2.line(image, (65, 10), (65, 55), (25, 25, 25), thickness=3)
        cv2.line(image, (65, 55), (45, 55), (25, 25, 25), thickness=3)
        cv2.line(image, (45, 55), (45, 20), (25, 25, 25), thickness=3)
    elif kind == "axis_cap":
        contour = numpy.asarray(
            ((30, 10), (65, 10), (65, 55), (45, 55), (45, 20), (30, 20)),
            dtype=numpy.int32,
        )
        cv2.polylines(image, (contour,), True, (25, 25, 25), thickness=3)
    else:
        raise AssertionError(f"Unknown material section fixture: {kind}")
    success, encoded = cv2.imencode(".png", image)
    assert success
    return bytes(encoded), 80, 70


def encoded_cluttered_raster() -> tuple[bytes, int, int]:
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")
    image = numpy.full((70, 90, 3), 245, dtype=numpy.uint8)
    cv2.rectangle(image, (18, 4), (84, 65), (25, 25, 25), thickness=2)
    cv2.rectangle(image, (40, 14), (46, 55), (35, 35, 35), thickness=-1)
    cv2.line(image, (62, 20), (75, 20), (45, 45, 45), thickness=3)
    cv2.line(image, (62, 27), (73, 27), (45, 45, 45), thickness=3)
    success, encoded = cv2.imencode(".png", image)
    assert success
    return bytes(encoded), 90, 70


def encoded_tilted_publication_fixture() -> tuple[bytes, int, int]:
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")
    image = numpy.full((100, 100, 3), 238, dtype=numpy.uint8)
    cv2.line(image, (50, 10), (70, 90), (55, 55, 55), thickness=2)
    artistic = numpy.asarray(((35, 18), (20, 42), (30, 75), (48, 88)), dtype=numpy.int32)
    cv2.polylines(image, (artistic,), False, (30, 30, 30), thickness=4)
    technical = numpy.asarray(((65, 12), (75, 38), (72, 68), (85, 88)), dtype=numpy.int32)
    cv2.polylines(image, (technical,), False, (25, 25, 25), thickness=4)
    cv2.line(image, (78, 6), (94, 6), (35, 35, 35), thickness=2)
    cv2.line(image, (82, 96), (96, 96), (35, 35, 35), thickness=2)
    random = numpy.random.default_rng(20261019)
    for x, y in random.integers(0, 100, size=(80, 2)):
        image[int(y), int(x)] = (0, 0, 0)
    success, encoded = cv2.imencode(".png", image)
    assert success
    return bytes(encoded), 100, 100


def encoded_ambiguous_profiles_fixture() -> tuple[bytes, int, int]:
    cv2 = pytest.importorskip("cv2")
    numpy = pytest.importorskip("numpy")
    image = numpy.full((80, 100, 3), 245, dtype=numpy.uint8)
    cv2.rectangle(image, (35, 12), (41, 67), (25, 25, 25), thickness=-1)
    cv2.rectangle(image, (62, 12), (68, 67), (25, 25, 25), thickness=-1)
    success, encoded = cv2.imencode(".png", image)
    assert success
    return bytes(encoded), 100, 80


def preprocessing_request():
    image_bytes, width, height = encoded_test_raster()
    return make_raster_request(
        raster=RasterImageInput(width, height, "image/png", image_bytes),
        region_top_left=PixelPoint(9.2, 4.2),
        region_bottom_right=PixelPoint(70.2, 55.1),
        axis_start=PixelPoint(40.0, 6.0),
        axis_end=PixelPoint(40.0, 54.0),
    )


def material_section_request(kind: str):
    image_bytes, width, height = encoded_material_section(kind)
    return make_raster_request(
        raster=RasterImageInput(width, height, "image/png", image_bytes),
        region_top_left=PixelPoint(5.0, 5.0),
        region_bottom_right=PixelPoint(75.0, 65.0),
        axis_start=PixelPoint(30.0, 6.0),
        axis_end=PixelPoint(30.0, 64.0),
        section_side=ProfileSectionSide.RIGHT,
    )


def cluttered_request():
    image_bytes, width, height = encoded_cluttered_raster()
    return make_raster_request(
        raster=RasterImageInput(width, height, "image/png", image_bytes),
        region_top_left=PixelPoint(0.0, 0.0),
        region_bottom_right=PixelPoint(90.0, 70.0),
        axis_start=PixelPoint(10.0, 1.0),
        axis_end=PixelPoint(10.0, 69.0),
        section_side=ProfileSectionSide.RIGHT,
    )


def tilted_publication_request():
    image_bytes, width, height = encoded_tilted_publication_fixture()
    return make_raster_request(
        raster=RasterImageInput(width, height, "image/png", image_bytes),
        region_top_left=PixelPoint(0.0, 0.0),
        region_bottom_right=PixelPoint(100.0, 100.0),
        axis_start=PixelPoint(50.0, 10.0),
        axis_end=PixelPoint(70.0, 90.0),
        section_side=ProfileSectionSide.RIGHT,
    )


def ambiguous_profiles_request():
    image_bytes, width, height = encoded_ambiguous_profiles_fixture()
    return make_raster_request(
        raster=RasterImageInput(width, height, "image/png", image_bytes),
        region_top_left=PixelPoint(0.0, 0.0),
        region_bottom_right=PixelPoint(100.0, 80.0),
        axis_start=PixelPoint(15.0, 2.0),
        axis_end=PixelPoint(15.0, 78.0),
        section_side=ProfileSectionSide.RIGHT,
    )


def distance_to_segment(point, start, end) -> float:
    dx = end.x - start.x
    dy = end.y - start.y
    denominator = dx * dx + dy * dy
    if denominator == 0.0:
        return hypot(point.x - start.x, point.y - start.y)
    position = ((point.x - start.x) * dx + (point.y - start.y) * dy) / denominator
    position = min(1.0, max(0.0, position))
    nearest_x = start.x + position * dx
    nearest_y = start.y + position * dy
    return hypot(point.x - nearest_x, point.y - nearest_y)


def distance_to_polyline(point, polyline) -> float:
    return min(
        distance_to_segment(point, start, end)
        for start, end in zip(polyline, polyline[1:])
    )


def sample_polyline(polyline, steps_per_segment: int = 20):
    return tuple(
        PixelPoint(
            start.x + (end.x - start.x) * step / steps_per_segment,
            start.y + (end.y - start.y) * step / steps_per_segment,
        )
        for start, end in zip(polyline, polyline[1:])
        for step in range(steps_per_segment + 1)
    )


def test_preprocessing_is_deterministic_and_selects_components_by_area() -> None:
    numpy = pytest.importorskip("numpy")
    config = OpenCVPreprocessingConfig(
        contrast_mode="none",
        threshold_mode="fixed",
        fixed_threshold=127,
        cleanup_open_kernel=1,
        cleanup_close_kernel=1,
        minimum_component_area=10,
        maximum_components=2,
    )
    preprocessor = OpenCVRasterPreprocessor(config)

    first = preprocessor.preprocess(preprocessing_request())
    second = preprocessor.preprocess(preprocessing_request())

    assert (first.roi_origin_x, first.roi_origin_y) == (9, 4)
    assert first.grayscale.shape == (52, 62)
    assert tuple(component.area for component in first.components) == (272, 144)
    assert tuple(component.x for component in first.components) == (11, 39)
    assert numpy.array_equal(first.grayscale, second.grayscale)
    assert numpy.array_equal(first.threshold_mask, second.threshold_mask)
    assert numpy.array_equal(first.selected_mask, second.selected_mask)
    assert int(numpy.count_nonzero(first.selected_mask)) == 416
    assert not first.grayscale.flags.writeable
    assert not first.threshold_mask.flags.writeable
    assert not first.selected_mask.flags.writeable


def test_preprocessing_records_every_effective_parameter_canonically() -> None:
    result = OpenCVRasterPreprocessor(
        OpenCVPreprocessingConfig(
            contrast_mode="clahe",
            threshold_mode="adaptive_gaussian",
            cleanup_open_kernel=3,
            cleanup_close_kernel=5,
            minimum_component_area=4,
            maximum_components=7,
        )
    ).preprocess(preprocessing_request())

    values = {parameter.name: parameter.value for parameter in result.parameters}
    assert tuple(values) == tuple(sorted(values))
    assert values == {
        "adaptive_block_size": 31,
        "adaptive_c": 5.0,
        "clahe_clip_limit": 2.0,
        "clahe_tile_grid_size": 8,
        "cleanup_close_kernel": 5,
        "cleanup_kernel_shape": "ellipse",
        "cleanup_open_kernel": 3,
        "component_connectivity": 8,
        "contrast_mode": "clahe",
        "fixed_threshold": 127,
        "foreground_polarity": "dark",
        "maximum_components": 7,
        "minimum_component_area": 4,
        "roi_rounding": "floor_top_left_ceil_bottom_right",
        "threshold_mode": "adaptive_gaussian",
    }
    assert result.runtime_version == import_module("cv2").__version__


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"adaptive_block_size": 4}, "block size"),
        ({"cleanup_close_kernel": 2}, "close kernel"),
        ({"minimum_component_area": 0}, "area"),
        ({"maximum_components": 0}, "count"),
    ],
)
def test_preprocessing_rejects_non_reproducible_parameters(changes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        replace(OpenCVPreprocessingConfig(), **changes)


def test_preprocessing_rejects_decode_and_metadata_mismatch() -> None:
    request = preprocessing_request()
    with pytest.raises(RasterDecodeError, match="could not decode"):
        OpenCVRasterPreprocessor().preprocess(
            replace(
                request,
                raster=RasterImageInput(80, 60, "image/png", b"not an image"),
            )
        )
    with pytest.raises(RasterDecodeError, match="dimensions"):
        OpenCVRasterPreprocessor().preprocess(
            replace(
                request,
                raster=replace(request.raster, pixel_width=81),
                region_bottom_right=PixelPoint(71.0, 55.1),
            )
        )


def test_vector_backend_uses_only_the_selected_directed_axis_side() -> None:
    config = OpenCVRasterConfig(
        preprocessing=OpenCVPreprocessingConfig(
            contrast_mode="none",
            threshold_mode="fixed",
            fixed_threshold=127,
            cleanup_open_kernel=1,
            cleanup_close_kernel=1,
            minimum_component_area=10,
            maximum_components=4,
        ),
        axis_exclusion_width=1.0,
        contour_approximation_epsilon=0.5,
        minimum_vector_points=3,
    )
    backend = OpenCVRasterBackend(config)
    request = preprocessing_request()

    right = backend.digitise(
        replace(
            request,
            section_side=ProfileSectionSide.RIGHT,
            parameters=backend.parameters,
        )
    )
    left = backend.digitise(
        replace(
            request,
            section_side=ProfileSectionSide.LEFT,
            parameters=backend.parameters,
        )
    )

    assert len(right.candidates) == 1
    assert len(left.candidates) == 1
    assert all(point.x > 40.0 for point in right.candidates[0].profile.geometry.points)
    assert all(point.x < 40.0 for point in left.candidates[0].profile.geometry.points)
    assert not right.candidates[0].profile.geometry.closed
    assert not left.candidates[0].profile.geometry.closed
    right_parameters = {
        item.name: item.value for item in right.candidates[0].provenance.parameters
    }
    left_parameters = {
        item.name: item.value for item in left.candidates[0].provenance.parameters
    }
    assert right_parameters["observed_section_side"] == "right"
    assert left_parameters["observed_section_side"] == "left"


def test_vector_backend_preserves_effective_parameters_in_run_provenance() -> None:
    backend = OpenCVRasterBackend()
    result = backend.digitise(replace(preprocessing_request(), parameters=backend.parameters))

    assert result.run_provenance.parameters == backend.parameters
    assert result.run_provenance.implementation_id == backend.identity.id
    assert result.run_provenance.implementation_version == backend.identity.version
    assert all(result.evidence_id in item.provenance.parent_ids for item in result.candidates)
    with pytest.raises(ValueError, match="complete effective parameters"):
        backend.digitise(preprocessing_request())


def test_vector_backend_reports_stages_and_stops_at_cooperative_checkpoint() -> None:
    backend = OpenCVRasterBackend()
    request = replace(preprocessing_request(), parameters=backend.parameters)
    progress: list[tuple[str, int | None, int | None]] = []

    with pytest.raises(BackendCancelledError, match="before components"):
        backend.digitise_controlled(
            request,
            lambda stage, _message, current, total: progress.append(
                (stage, current, total)
            ),
            lambda: len(progress) >= 2,
        )

    assert progress == [("preprocess", 0, 4), ("section-side", 1, 4)]


def test_closed_material_loop_is_observed_and_canonically_ordered() -> None:
    backend = OpenCVRasterBackend(
        OpenCVRasterConfig(
            preprocessing=OpenCVPreprocessingConfig(
                contrast_mode="none",
                threshold_mode="fixed",
                fixed_threshold=127,
                cleanup_open_kernel=1,
                cleanup_close_kernel=1,
                minimum_component_area=10,
                maximum_components=4,
            ),
            contour_approximation_epsilon=0.5,
        )
    )
    request = material_section_request("closed")
    result = backend.digitise(replace(request, parameters=backend.parameters))

    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert candidate.profile.geometry.closed
    source_points = tuple(
        request.coordinate_transform.apply_inverse(point)
        for point in candidate.profile.geometry.points
    )
    assert source_points[0].x >= 64.0
    assert source_points[0].y <= 11.0
    base_index = max(range(len(source_points)), key=lambda index: source_points[index].y)
    assert 0 < base_index <= len(source_points) // 2
    values = {item.name: item.value for item in candidate.provenance.parameters}
    assert values["contour_topology"] == "closed_loop"
    assert values["contour_extent"] == "complete_material_section"


@pytest.mark.parametrize("kind", ["open", "axis_cap"])
def test_backend_never_invents_material_loop_closure(kind: str) -> None:
    backend = OpenCVRasterBackend(
        OpenCVRasterConfig(
            preprocessing=OpenCVPreprocessingConfig(
                contrast_mode="none",
                threshold_mode="fixed",
                fixed_threshold=127,
                cleanup_open_kernel=1,
                cleanup_close_kernel=1,
                minimum_component_area=10,
                maximum_components=4,
            ),
            contour_approximation_epsilon=0.5,
        )
    )
    request = material_section_request(kind)
    result = backend.digitise(replace(request, parameters=backend.parameters))

    assert result.candidates
    assert all(not candidate.profile.geometry.closed for candidate in result.candidates)
    for candidate in result.candidates:
        source_points = tuple(
            request.coordinate_transform.apply_inverse(point)
            for point in candidate.profile.geometry.points
        )
        minimum_x = request.axis_start.x + backend.config.axis_exclusion_width
        assert all(point.x > minimum_x for point in source_points)


def test_target_component_rank_excludes_frames_text_and_hatching_explicitly() -> None:
    preprocessing = OpenCVPreprocessingConfig(
        contrast_mode="none",
        threshold_mode="fixed",
        fixed_threshold=127,
        cleanup_open_kernel=1,
        cleanup_close_kernel=1,
        minimum_component_area=5,
        maximum_components=8,
    )
    all_backend = OpenCVRasterBackend(
        OpenCVRasterConfig(
            preprocessing=preprocessing,
            contour_approximation_epsilon=0.5,
        )
    )
    request = cluttered_request()
    all_result = all_backend.digitise(replace(request, parameters=all_backend.parameters))
    ranked = {}
    for candidate in all_result.candidates:
        values = {item.name: item.value for item in candidate.provenance.parameters}
        selection_rank = values["component_selection_rank"]
        assert isinstance(selection_rank, int)
        ranked[selection_rank] = candidate
    assert len(ranked) >= 3

    target_rank = 2
    target_backend = OpenCVRasterBackend(
        replace(all_backend.config, target_component_rank=target_rank)
    )
    target_result = target_backend.digitise(
        replace(request, parameters=target_backend.parameters)
    )

    assert len(target_result.candidates) == 1
    target = target_result.candidates[0]
    target_values = {item.name: item.value for item in target.provenance.parameters}
    expected_values = {
        item.name: item.value for item in ranked[target_rank].provenance.parameters
    }
    assert target.rank == 1
    assert target_values["component_selection_rank"] == target_rank
    assert target_values["component_bbox_pixels"] == expected_values["component_bbox_pixels"]
    assert target.profile.geometry.points == ranked[target_rank].profile.geometry.points


def test_target_component_rank_rejects_negative_values() -> None:
    with pytest.raises(ValueError, match="rank"):
        OpenCVRasterConfig(target_component_rank=-1)


def test_vector_candidate_uses_frozen_physical_transform_and_uncertainty() -> None:
    calibration_uncertainty = Uncertainty(
        standard_deviation=0.025,
        note="Scale-segment measurement uncertainty in millimetres.",
    )
    backend = OpenCVRasterBackend(
        OpenCVRasterConfig(
            preprocessing=OpenCVPreprocessingConfig(
                contrast_mode="none",
                threshold_mode="fixed",
                fixed_threshold=127,
                cleanup_open_kernel=1,
                cleanup_close_kernel=1,
                minimum_component_area=10,
                maximum_components=4,
            ),
            target_component_rank=1,
        )
    )
    source_request = preprocessing_request()
    transform = replace(
        source_request.coordinate_transform,
        xx=0.2,
        yy=-0.2,
        ty=12.0,
        provenance=Provenance(
            "calibration.pixel-to-physical",
            "test",
            parent_ids=(source_request.evidence_id,),
            uncertainty=calibration_uncertainty,
        ),
    )
    request = replace(
        source_request,
        coordinate_transform=transform,
        profile_unit=LengthUnit.MILLIMETRE,
        parameters=backend.parameters,
    )

    result = backend.digitise(request)

    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert candidate.profile.unit is LengthUnit.MILLIMETRE
    assert candidate.profile.coordinate_frame_id == request.profile_frame_id
    assert candidate.provenance.uncertainty == calibration_uncertainty
    assert result.run_provenance.uncertainty == calibration_uncertainty
    assert set(result.run_provenance.parent_ids) == {
        request.evidence_id,
        request.page_id,
        request.profile_region_revision_id,
        request.axis_revision_id,
        transform.id,
    }
    physical = candidate.profile.geometry.points[0]
    raster = transform.apply_inverse(physical)
    assert physical.x == pytest.approx(raster.x * 0.2)
    assert physical.y == pytest.approx(12.0 - raster.y * 0.2)


def test_tilted_axis_fixture_excludes_art_axis_noise_and_scale_lines() -> None:
    backend = OpenCVRasterBackend(
        OpenCVRasterConfig(
            preprocessing=OpenCVPreprocessingConfig(
                contrast_mode="none",
                threshold_mode="fixed",
                fixed_threshold=127,
                cleanup_open_kernel=3,
                cleanup_close_kernel=3,
                minimum_component_area=25,
                maximum_components=8,
            ),
            axis_exclusion_width=3.0,
            contour_approximation_epsilon=0.75,
            target_component_rank=1,
        )
    )
    request = tilted_publication_request()
    result = backend.digitise(replace(request, parameters=backend.parameters))

    assert len(result.candidates) == 1
    source_points = tuple(
        request.coordinate_transform.apply_inverse(point)
        for point in result.candidates[0].profile.geometry.points
    )
    axis_dx = request.axis_end.x - request.axis_start.x
    axis_dy = request.axis_end.y - request.axis_start.y
    signed = tuple(
        axis_dx * (point.y - request.axis_start.y)
        - axis_dy * (point.x - request.axis_start.x)
        for point in source_points
    )
    assert all(value < 0.0 for value in signed)
    assert min(point.y for point in source_points) >= 10.0
    assert max(point.y for point in source_points) >= 85.0


def test_two_equal_profiles_remain_ordered_ambiguous_candidates() -> None:
    backend = OpenCVRasterBackend(
        OpenCVRasterConfig(
            preprocessing=OpenCVPreprocessingConfig(
                contrast_mode="none",
                threshold_mode="fixed",
                fixed_threshold=127,
                cleanup_open_kernel=1,
                cleanup_close_kernel=1,
                minimum_component_area=20,
                maximum_components=4,
            ),
            contour_approximation_epsilon=0.5,
        )
    )
    request = ambiguous_profiles_request()

    first = backend.digitise(replace(request, parameters=backend.parameters))
    second = backend.digitise(replace(request, parameters=backend.parameters))

    assert len(first.candidates) == 2
    assert tuple(item.rank for item in first.candidates) == (1, 2)
    first_boxes = tuple(
        {item.name: item.value for item in candidate.provenance.parameters}[
            "component_bbox_pixels"
        ]
        for candidate in first.candidates
    )
    second_boxes = tuple(
        {item.name: item.value for item in candidate.provenance.parameters}[
            "component_bbox_pixels"
        ]
        for candidate in second.candidates
    )
    assert first_boxes == second_boxes
    assert first_boxes == ("35,12,7,56", "62,12,7,56")


def test_tilted_profile_vector_stays_within_three_pixels_of_reference_stroke() -> None:
    backend = OpenCVRasterBackend(
        OpenCVRasterConfig(
            preprocessing=OpenCVPreprocessingConfig(
                contrast_mode="none",
                threshold_mode="fixed",
                fixed_threshold=127,
                cleanup_open_kernel=3,
                cleanup_close_kernel=3,
                minimum_component_area=25,
                maximum_components=8,
            ),
            axis_exclusion_width=3.0,
            contour_approximation_epsilon=0.75,
            target_component_rank=1,
        )
    )
    request = tilted_publication_request()
    result = backend.digitise(replace(request, parameters=backend.parameters))
    extracted = tuple(
        request.coordinate_transform.apply_inverse(point)
        for point in result.candidates[0].profile.geometry.points
    )
    reference = tuple(
        PixelPoint(x, y) for x, y in ((65.0, 12.0), (75.0, 38.0), (72.0, 68.0), (85.0, 88.0))
    )

    extracted_to_reference = max(distance_to_polyline(point, reference) for point in extracted)
    reference_to_extracted = max(
        distance_to_polyline(point, extracted) for point in sample_polyline(reference)
    )

    assert extracted_to_reference <= 3.0
    assert reference_to_extracted <= 3.0
