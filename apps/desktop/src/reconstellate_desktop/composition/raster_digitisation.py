"""Production desktop composition for automatic raster digitisation."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from reconstellate_backends.errors import BackendUnavailableError
from reconstellate_backends.opencv_raster import (
    OpenCVRasterBackend,
    OpenCVRasterConfig,
    RasterDecodeError,
)
from reconstellate_services.automatic_raster_digitisation import (
    AutomaticRasterDigitisationService,
    PreparedRasterDigitisation,
    RasterDigitisationCapability,
    RasterDigitisationDecodeError,
    RasterDigitisationLaunchSnapshot,
    RasterDigitisationUnavailableError,
    RasterParameterKind,
    RasterParameterSpec,
)
from reconstellate_services.repositories import ProfileGraphRepository


class OpenCVRasterDigitisationPort:
    """Keep OpenCV computation worker-safe and project persistence UI-thread owned."""

    def __init__(self, repository: ProfileGraphRepository) -> None:
        self._backend = OpenCVRasterBackend()
        self._service = AutomaticRasterDigitisationService(repository)
        self._capability = RasterDigitisationCapability(
            self._backend.identity.id,
            self._backend.identity.version,
            (
                RasterParameterSpec(
                    "target_component_rank",
                    "Target component rank",
                    "Use 0 for the largest component or select a deterministic preview rank.",
                    RasterParameterKind.INTEGER,
                    0,
                    0,
                    31,
                    advanced=True,
                ),
            ),
        )

    def capability(self) -> RasterDigitisationCapability:
        return self._capability

    def prepare(
        self,
        snapshot: RasterDigitisationLaunchSnapshot,
        report: Callable[[str, str, int | None, int | None], None] | None = None,
        cancellation_requested: Callable[[], bool] | None = None,
    ) -> PreparedRasterDigitisation:
        if snapshot.request is None:
            raise ValueError("Raster launch snapshot has no frozen execution request")
        values = {parameter.name: parameter.value for parameter in snapshot.parameters}
        rank = values.get("target_component_rank")
        if isinstance(rank, bool) or not isinstance(rank, int):
            raise ValueError("OpenCV target component rank must be an integer")
        backend = OpenCVRasterBackend(OpenCVRasterConfig(target_component_rank=rank))
        request = replace(snapshot.request, parameters=backend.parameters)
        reporter = report or (lambda *_args: None)
        cancelled = cancellation_requested or (lambda: False)
        try:
            run, candidates = self._service.prepare(
                request,
                backend,
                lambda frozen: backend.digitise_controlled(
                    frozen,
                    reporter,
                    cancelled,
                ),
            )
        except RasterDecodeError as error:
            raise RasterDigitisationDecodeError(str(error)) from error
        except BackendUnavailableError as error:
            raise RasterDigitisationUnavailableError(str(error)) from error
        return PreparedRasterDigitisation(
            snapshot,
            run,
            candidates,
            ambiguous=len(candidates) > 1,
        )

    def persist(self, prepared: PreparedRasterDigitisation) -> None:
        self._service.persist(prepared.run, prepared.candidates)
