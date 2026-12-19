"""Shared fixtures for profile-matching tests: one project with a target and a corpus.

Not a test module. It stores the fixture's accepted digitised profile, two reference
records with embedded geometry, and wires the library, index and retrieval services the
desktop composes.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from reconstellate_core.frames import (
    AxisOrientation2D,
    CoordinateFrame2D,
    CoordinateHandedness2D,
)
from reconstellate_core.geometry2d import Curve2D, Point2D, Profile2D
from reconstellate_core.identifiers import EntityId
from reconstellate_core.library_sources import (
    ReferenceProfileRecord,
    ReferenceProfileSourceKind,
    ReferenceProfileV2,
)
from reconstellate_core.profile_descriptors import ProfileFeatureDescriptor
from reconstellate_core.profile_lifecycle import ObservedProfileV2
from reconstellate_core.profile_matching import ProfileRetrievalCandidate
from reconstellate_core.provenance import Parameter, Provenance
from reconstellate_core.raster import PixelPoint, RasterRegionRevision, RasterRegionRole
from reconstellate_core.review import ProfileReviewDecision
from reconstellate_core.serialization import (
    calibration_revision_from_dict,
    coordinate_frame2d_from_dict,
    coordinate_transform2d_from_dict,
    external_source_from_dict,
    raster_digitisation_run_from_dict,
    raster_page_reference_from_dict,
    raster_profile_axis_evidence_from_dict,
    raster_profile_candidate_from_dict,
    raster_profile_evidence_from_dict,
    raster_region_revision_from_dict,
)
from reconstellate_core.sources import ExternalSource
from reconstellate_core.units import LengthUnit
from reconstellate_services.accepted_profile_library import AcceptedProfileLibraryService
from reconstellate_services.library_sources import ReferenceProfileImportService
from reconstellate_services.profile_descriptor_backend import BoundingBoxOutlineDescriptorBackend
from reconstellate_services.profile_fitting import ProfileFittingService
from reconstellate_services.profile_fitting_backend import (
    CalibratedPolylineIntervalFittingBackend,
)
from reconstellate_services.profile_retrieval import ProfileRetrievalService
from reconstellate_services.profile_review import ProfileReviewService
from reconstellate_services.reference_corpus import (
    ProfileDescriptorService,
    ProfileIndexService,
    ReferenceCorpusService,
)
from reconstellate_storage.migrations import apply_migrations
from reconstellate_storage.repositories import (
    SQLiteCombinedProfileMatchingRepository,
    SQLiteExternalSourceRepository,
    SQLiteProfileGraphRepository,
    SQLiteProfileLibraryRepository,
)

FIXTURES = Path(__file__).parent.parent / "fixtures" / "core_v1"
NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)
BACKEND = BoundingBoxOutlineDescriptorBackend()

# A tall jar-like half-profile traced from the axis along the base and up the outer wall.
VESSEL = (
    (0.0, 0.0),
    (40.0, 0.0),
    (42.0, 30.0),
    (34.0, 70.0),
    (26.0, 100.0),
    (32.0, 120.0),
)
# A wide open bowl-like half-profile.
BOWL = ((0.0, 0.0), (50.0, 0.0), (70.0, 20.0), (90.0, 45.0), (95.0, 50.0))


def load(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def accepted_target(
    connection: sqlite3.Connection,
) -> tuple[ExternalSource, ObservedProfileV2, ProfileReviewDecision]:
    """Store and accept the fixture's digitised profile the way the source workflow does."""
    source = external_source_from_dict(load("external_source.json"))
    page = raster_page_reference_from_dict(load("raster_page_reference_v1.json"))
    profile_region = raster_region_revision_from_dict(load("raster_region_revision_v1.json"))
    profile_region = replace(
        profile_region,
        top_left=PixelPoint(profile_region.top_left.x, 10.0),
        bottom_right=PixelPoint(profile_region.bottom_right.x, 200.0),
    )
    scale_region = RasterRegionRevision(
        region_id=EntityId("region-v2-02"),
        revision_id=EntityId("region-v2-02-revision-01"),
        page_id=page.id,
        role=RasterRegionRole.SCALE,
        top_left=PixelPoint(20.0, 30.0),
        bottom_right=PixelPoint(150.0, 60.0),
        revision=1,
        label="Scale",
    )
    calibration = calibration_revision_from_dict(load("calibration_revision_v1.json"))
    axis = raster_profile_axis_evidence_from_dict(load("raster_profile_axis_evidence_v1.json"))
    image_frame = CoordinateFrame2D(
        id=EntityId("image-frame-v2-01"),
        unit=LengthUnit.PIXEL,
        axis_orientation=AxisOrientation2D.IMAGE_Y_DOWN,
        handedness=CoordinateHandedness2D.RIGHT_HANDED,
    )
    profile_frame = coordinate_frame2d_from_dict(load("coordinate_frame2d_v1.json"))
    transform = coordinate_transform2d_from_dict(load("coordinate_transform2d_v1.json"))
    evidence = raster_profile_evidence_from_dict(load("raster_profile_evidence_v1.json"))
    run = raster_digitisation_run_from_dict(load("raster_digitisation_run_v1.json"))
    candidate = raster_profile_candidate_from_dict(load("raster_profile_candidate_v1.json"))

    SQLiteExternalSourceRepository(connection).save(source)
    graph = SQLiteProfileGraphRepository(connection)
    graph.save_page(page)
    graph.append_region_revision(profile_region, None)
    graph.append_region_revision(scale_region, None)
    graph.append_calibration_revision(calibration, None)
    graph.append_axis_revision(axis, None)
    graph.save_frame(image_frame)
    graph.save_frame(profile_frame)
    graph.save_coordinate_transform(transform)
    graph.save_raster_evidence(evidence)
    graph.save_run_with_candidates(run, (candidate,))
    accepted = ProfileReviewService().accept(candidate, graph)
    assert accepted.observed is not None
    return source, accepted.observed, accepted.decision


def reference_record(
    points: tuple[tuple[float, float], ...], name: str, namespace: str = "test-corpus"
) -> ReferenceProfileRecord:
    """A bibliographic reference profile that carries its own physical geometry."""
    geometry = Profile2D(
        id=EntityId(f"{name}-geometry"),
        geometry=Curve2D(points=tuple(Point2D(x, y) for x, y in points)),
        unit=LengthUnit.MILLIMETRE,
        coordinate_frame_id=EntityId(f"{name}-frame"),
    )
    return ReferenceProfileRecord(
        id=EntityId(name),
        reference=ReferenceProfileV2(
            id=EntityId(name),
            observed_profile_id=None,
            profile=geometry,
            provenance=Provenance(
                method_id="test-import",
                implementation_id="test",
                implementation_version="1",
                parent_ids=(geometry.id,),
            ),
        ),
        display_name=name,
        source_kind=ReferenceProfileSourceKind.PUBLICATION,
        source_namespace=namespace,
        source_record_id=name,
        source_citation=f"Test corpus, plate {name}",
        origin_fingerprint=hashlib.sha256(name.encode()).hexdigest(),
        licence_statement="Test data",
        importer_id="test",
        importer_version="1",
        tags=(),
        created_at=NOW,
    )


def project_connection() -> sqlite3.Connection:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    apply_migrations(connection)
    return connection


def catalogued_library(connection: sqlite3.Connection) -> SQLiteProfileLibraryRepository:
    """A library with one catalogued accepted target and two indexed reference records."""
    source, observed, decision = accepted_target(connection)
    library = SQLiteProfileLibraryRepository(connection)
    AcceptedProfileLibraryService(library).register_accepted(
        observed, decision, source.id, "Target vessel"
    )
    importer = ReferenceProfileImportService(library)
    for name, points, namespace in (
        ("ref-vessel", VESSEL, "test-corpus"),
        ("ref-bowl", BOWL, "other-corpus"),
    ):
        importer.import_profile(
            reference_record(points, name, namespace).reference,
            display_name=name,
            source_kind=ReferenceProfileSourceKind.PUBLICATION,
            source_namespace=namespace,
            source_record_id=name,
            source_citation=f"Test corpus, plate {name}",
            origin_fingerprint=hashlib.sha256(name.encode()).hexdigest(),
            licence_statement="Test data",
            importer_id="test",
            importer_version="1",
        )
    return library


class Matching:
    """One project wired the way the desktop composes matching: target, corpus and service."""

    def __init__(self) -> None:
        self.connection = project_connection()
        self.library = catalogued_library(self.connection)
        vessel = self.library.get_reference_profile(EntityId("ref-vessel"))
        bowl = self.library.get_reference_profile(EntityId("ref-bowl"))
        assert vessel is not None and bowl is not None
        self.vessel: ReferenceProfileRecord = vessel
        self.bowl: ReferenceProfileRecord = bowl
        items = AcceptedProfileLibraryService(self.library).query()
        (item,) = items
        self.target = item.observed
        self.target_name = item.metadata.display_name
        self.descriptors = ProfileDescriptorService(self.library)
        self.index = ProfileIndexService(self.library, self.descriptors, BACKEND)
        assert all(reference.descriptor is not None for reference in self.index.ensure_references())
        self.target_descriptor: ProfileFeatureDescriptor = self.index.ensure_accepted(
            self.target.id
        )
        self.repository = SQLiteCombinedProfileMatchingRepository(self.connection)
        self.corpus = ReferenceCorpusService(self.library)
        self.retrieval = ProfileRetrievalService(self.repository, self.corpus)
        self.fitting = ProfileFittingService(
            self.repository, CalibratedPolylineIntervalFittingBackend()
        )
        self.requests = 0
        self.fits = 0

    def request(self, **scope) -> EntityId:
        """A frozen request over the whole corpus unless a scope narrows it."""
        self.requests += 1
        return self.retrieval.create_request(
            self.target.id,
            self.target_descriptor.id,
            descriptor_name=BACKEND.descriptor_name,
            descriptor_version=BACKEND.descriptor_version,
            idempotency_key=f"matching-{self.requests}",
            actor_id="researcher",
            **scope,
        ).id

    def candidate(self, reference_id: EntityId | None = None) -> ProfileRetrievalCandidate:
        """A candidate of a completed search: the first one, or the one of a given reference."""
        result = self.retrieval.run(self.request())
        return next(
            item
            for item in result.candidates
            if reference_id is None or item.reference_profile_id == reference_id
        )

    def fit_request(
        self,
        candidate: ProfileRetrievalCandidate,
        *,
        parameters: tuple[Parameter, ...] = (Parameter("residual_tolerance", 2.0),),
        **inputs,
    ) -> EntityId:
        """A frozen exact-fit request for one candidate, over the whole curves by default,
        counting the residual against a tolerance of two millimetres."""
        self.fits += 1
        return self.fitting.create_request(
            candidate.id,
            idempotency_key=f"fitting-{self.fits}",
            actor_id="researcher",
            parameters=parameters,
            **inputs,
        ).id

    def close(self) -> None:
        self.connection.close()


def ranking(result) -> list[tuple[EntityId, float]]:
    return [
        (item.reference_profile_id, round(item.overall_score, 12)) for item in result.candidates
    ]
