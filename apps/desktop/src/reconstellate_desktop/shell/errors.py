"""Consistent desktop presentation mapping for application and storage errors."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from reconstellate_services.source_workspace import (
    DuplicateExternalSourceError,
    SourceIdentityMismatchError,
    UnknownExternalSourceError,
    UnsupportedSourceMediaError,
)

from reconstellate_desktop.localization import tr


class DesktopErrorCode(StrEnum):
    PROJECT_EXISTS = "project_exists"
    PROJECT_MISSING = "project_missing"
    FUTURE_SCHEMA = "future_schema"
    PERMISSION = "permission"
    SOURCE_UNKNOWN = "source_unknown"
    SOURCE_MISMATCH = "source_mismatch"
    SOURCE_UNSUPPORTED = "source_unsupported"
    SOURCE_DUPLICATE = "source_duplicate"
    INVALID_INPUT = "invalid_input"
    IO_FAILURE = "io_failure"
    UNEXPECTED = "unexpected"


@dataclass(frozen=True, slots=True)
class DesktopErrorPresentation:
    code: DesktopErrorCode
    title: str
    message: str
    recovery: str
    technical_details: str


def map_desktop_error(error: Exception) -> DesktopErrorPresentation:
    details = tr("shell.errors.value0_value1", value0=type(error).__name__, value1=error)
    if isinstance(error, FileExistsError):
        values = (
            DesktopErrorCode.PROJECT_EXISTS,
            tr("shell.errors.project_already_exists"),
            tr("shell.errors.the_selected_folder_already_contains_a_reconstellate_project"),
            tr("shell.errors.choose_another_folder_or_open_the_existing_project"),
        )
    elif type(error).__name__ == "FutureSchemaVersionError":
        values = (
            DesktopErrorCode.FUTURE_SCHEMA,
            tr("shell.errors.project_requires_a_newer_application"),
            tr("shell.errors.the_project_metadata_uses_a_schema_newer_than"),
            tr("shell.errors.update_reconstellate_or_choose_another_project_no_data"),
        )
    elif isinstance(error, (FileNotFoundError, UnknownExternalSourceError)):
        code = (
            DesktopErrorCode.SOURCE_UNKNOWN
            if isinstance(error, UnknownExternalSourceError)
            else DesktopErrorCode.PROJECT_MISSING
        )
        values = (
            code,
            tr("shell.errors.required_data_was_not_found"),
            tr("shell.errors.the_selected_project_or_source_is_incomplete_or"),
            tr("shell.errors.check_the_path_choose_another_item_or_use"),
        )
    elif isinstance(error, SourceIdentityMismatchError):
        values = (
            DesktopErrorCode.SOURCE_MISMATCH,
            tr("shell.errors.source_identity_does_not_match"),
            tr("shell.errors.the_selected_file_is_not_content_identical_to"),
            tr("shell.errors.cancel_or_register_it_as_a_new_source"),
        )
    elif isinstance(error, DuplicateExternalSourceError):
        values = (
            DesktopErrorCode.SOURCE_DUPLICATE,
            tr("shell.errors.source_is_already_registered"),
            tr("shell.errors.content_identical_evidence_already_exists_in_this_project"),
            tr("shell.errors.select_the_existing_source_or_add_previously_unregistered"),
        )
    elif isinstance(error, UnsupportedSourceMediaError):
        values = (
            DesktopErrorCode.SOURCE_UNSUPPORTED,
            tr("shell.errors.source_format_is_unavailable"),
            tr("shell.errors.no_active_adapter_can_inspect_this_source_format"),
            tr("shell.errors.choose_a_supported_image_pdf_or_enable_the"),
        )
    elif isinstance(error, PermissionError):
        values = (
            DesktopErrorCode.PERMISSION,
            tr("shell.errors.permission_denied"),
            tr("shell.errors.the_application_cannot_access_the_selected_location"),
            tr("shell.errors.choose_a_writable_readable_location_or_adjust_its"),
        )
    elif isinstance(error, ValueError):
        values = (
            DesktopErrorCode.INVALID_INPUT,
            tr("shell.errors.input_is_not_valid"),
            tr("shell.errors.the_requested_operation_did_not_pass_application_validation"),
            tr("shell.errors.correct_the_highlighted_input_or_cancel_saved_data"),
        )
    elif isinstance(error, OSError):
        values = (
            DesktopErrorCode.IO_FAILURE,
            tr("shell.errors.file_operation_failed"),
            tr("shell.errors.the_project_or_source_could_not_be_read"),
            tr("shell.errors.check_availability_and_retry_previously_saved_data_remains"),
        )
    else:
        values = (
            DesktopErrorCode.UNEXPECTED,
            tr("shell.errors.unexpected_error"),
            tr("shell.errors.the_operation_failed_without_changing_unrelated_project_data"),
            tr("shell.errors.retry_or_return_to_the_safe_project_shell"),
        )
    return DesktopErrorPresentation(*values, technical_details=details)
