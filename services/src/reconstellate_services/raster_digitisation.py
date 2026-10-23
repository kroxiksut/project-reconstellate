"""Manual calibrated raster-to-profile conversion for the Baseline A workflow."""

from __future__ import annotations

from dataclasses import dataclass

from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.profiles import ObservedProfile
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.raster import Calibration, PixelPoint, RasterRegion

from reconstellate_services.repositories import ProfileRepository


@dataclass(frozen=True, slots=True)
class ManualDigitisationRequest:
    profile_region: RasterRegion
    calibration: Calibration
    trace_pixels: tuple[PixelPoint, ...]
    coordinate_frame_id: EntityId

    def __post_init__(self) -> None:
        if len(self.trace_pixels) < 2:
            raise ValueError("Manual digitisation requires at least two trace points")
        if self.profile_region.source_id != self.calibration.source_id:
            raise ValueError("Profile region and calibration must refer to the same source")


class ManualRasterDigitiser:
    """Convert user-selected pixel points into an editable observed profile."""

    def digitise(self, request: ManualDigitisationRequest) -> ObservedProfile:
        calibration = request.calibration
        scale = calibration.units_per_pixel
        points = tuple(
            Point2D(
                (point.x - calibration.pixel_start.x) * scale,
                -(point.y - calibration.pixel_start.y) * scale,
            )
            for point in request.trace_pixels
        )
        profile = Profile2D(
            id=EntityId.new(),
            geometry=Curve2D(points=points),
            unit=calibration.unit,
            coordinate_frame_id=request.coordinate_frame_id,
        )
        provenance = Provenance(
            method_id="manual-raster-digitisation",
            implementation_id="baseline-a-manual-digitiser",
            implementation_version="v1",
            parent_ids=(
                request.profile_region.source_id,
                request.profile_region.id,
                calibration.id,
            ),
            parameters=(
                Parameter("units_per_pixel", scale),
                Parameter("pixel_y_axis", "down"),
                Parameter("profile_y_axis", "up"),
            ),
            uncertainty=calibration.uncertainty,
        )
        return ObservedProfile(
            id=EntityId.new(),
            profile=profile,
            source_id=request.profile_region.source_id,
            provenance=provenance,
        )

    def digitise_and_save(
        self, request: ManualDigitisationRequest, repository: ProfileRepository
    ) -> ObservedProfile:
        observed_profile = self.digitise(request)
        repository.save(observed_profile.profile)
        return observed_profile
