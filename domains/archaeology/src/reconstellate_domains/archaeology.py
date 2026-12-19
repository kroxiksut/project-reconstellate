"""Archaeology-specific illustration presets over generic vector contracts."""

from reconstellate_core.hypothesis_engine import HypothesisSeed
from reconstellate_core.identifiers import EntityId
from reconstellate_core.provenance import Parameter
from reconstellate_core.technical_illustration import IllustrationStyle

# A published pottery profile is drawn at a reduced scale and traced by hand: two
# millimetres at full scale is the accuracy such a drawing carries. The exact
# comparison of profiles counts its residual in these units.
POTTERY_PROFILE_DRAWING_TOLERANCE_MM = 2.0


def reference_archaeological_style() -> IllustrationStyle:
    """Return an inspectable reference preset, not a universal drawing rule."""
    return IllustrationStyle(
        EntityId("archaeology-reference-illustration-style-v1"),
        "Reference archaeological section",
        "reconstellate-domain-archaeology",
        "1.0",
        0.35,
        "material-section",
        0.18,
        2.5,
        0.18,
        5.0,
        "Sans Serif",
        3.5,
        (
            Parameter("hatch_convention", "diagonal-section-reference"),
            Parameter("preset_scope", "archaeology-reference-only"),
        ),
    )


def archaeology_branch_seeds() -> tuple[HypothesisSeed, ...]:
    """Provide pottery-specific branch hints without teaching them to the engine."""
    return tuple(
        HypothesisSeed(
            EntityId(f"archaeology-{branch}-seed-v1"),
            branch,
            "reconstellate-domain-archaeology",
            "1.0",
            (Parameter("feature_branch", branch),),
        )
        for branch in ("base", "rim", "unknown", "wall")
    )
