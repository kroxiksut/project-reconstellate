"""Adapters for replaceable computational backends."""

from reconstellate_backends.errors import BackendUnavailableError
from reconstellate_backends.mesh_io import BuiltInMeshIOBackend, MeshDecodeError
from reconstellate_backends.open3d_icp import (
    IcpSolution,
    Open3DIcpConfig,
    Open3DIcpRegistrationBackend,
)
from reconstellate_backends.opencv_raster import (
    ConnectedComponent,
    OpenCVPreprocessingConfig,
    OpenCVPreprocessingResult,
    OpenCVRasterBackend,
    OpenCVRasterConfig,
    OpenCVRasterPreprocessor,
    RasterDecodeError,
)
from reconstellate_backends.repair_ground_truth import parse_repair_ground_truth
from reconstellate_backends.teaser import (
    TeaserConfig,
    TeaserRegistrationBackend,
    TeaserSolution,
)

__all__ = [
    "BackendUnavailableError",
    "BuiltInMeshIOBackend",
    "IcpSolution",
    "MeshDecodeError",
    "Open3DIcpConfig",
    "Open3DIcpRegistrationBackend",
    "OpenCVPreprocessingConfig",
    "OpenCVPreprocessingResult",
    "OpenCVRasterBackend",
    "OpenCVRasterConfig",
    "OpenCVRasterPreprocessor",
    "ConnectedComponent",
    "RasterDecodeError",
    "TeaserConfig",
    "TeaserRegistrationBackend",
    "TeaserSolution",
    "parse_repair_ground_truth",
]
