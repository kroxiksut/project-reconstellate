"""What the operations queue shows right after a project is reopened.

Every value comes from the application projection of the reopen pass. The rows
carry no action: nothing is retried or continued until a command exists for it
and the researcher chooses it.
"""

from __future__ import annotations

from dataclasses import dataclass

from reconstellate_services.operation_lifecycle import (
    InterruptedOperationView,
    OperationRecovery,
    ReopenProjection,
)

from reconstellate_desktop.localization import resolve_translation_key, tr
from reconstellate_desktop.shell.panels import OperationPresentation

_RECOVERY_KIND_KEYS = {
    "profile_fit": "shell.recovery.profile_fit",
    "profile_retrieval": "shell.recovery.profile_retrieval",
    "combined_fit": "shell.recovery.combined_fit",
    "hypothesis_run": "shell.recovery.hypothesis_run",
}
_RECOVERY_KIND_FALLBACK_KEY = "shell.recovery.other_operation"


@dataclass(frozen=True, slots=True)
class RecoveryQueuePresentation:
    interrupted: tuple[OperationPresentation, ...]
    warnings: tuple[str, ...]
    summary: str | None


def _status(item: InterruptedOperationView) -> str:
    """State what was lost, what survived and which recovery the service allows."""

    parts = [tr("shell.recovery.interrupted")]
    if item.lost_stage is not None:
        parts.append(tr("shell.recovery.interrupted_before_value0", value0=item.lost_stage))
    if item.recovery is OperationRecovery.CONTINUE_FROM_CHECKPOINT:
        parts.append(
            tr("shell.recovery.stages_saved_value0", value0=item.completed_stage_count or 0)
        )
        parts.append(tr("shell.recovery.continue_from_checkpoint"))
    elif item.recovery is OperationRecovery.RETRY_FROM_SCRATCH:
        parts.append(tr("shell.recovery.retry_from_scratch"))
    return " · ".join(parts)


def present_recovery(projection: ReopenProjection) -> RecoveryQueuePresentation:
    interrupted = []
    for item in projection.interrupted:
        kind = resolve_translation_key(
            _RECOVERY_KIND_KEYS.get(item.kind, _RECOVERY_KIND_FALLBACK_KEY)
        )
        label = f"{kind} {item.owner_id or item.operation_id}"
        interrupted.append(
            OperationPresentation(
                f"interrupted:{item.kind}:{item.operation_id}",
                label,
                _status(item),
            )
        )
    warnings = tuple(
        tr("shell.recovery.unclosed_value0_value1", value0=failure.kind, value1=failure.message)
        for failure in projection.unclosed
    )
    summary = (
        None if not interrupted else tr("shell.recovery.summary_value0", value0=len(interrupted))
    )
    return RecoveryQueuePresentation(tuple(interrupted), warnings, summary)
