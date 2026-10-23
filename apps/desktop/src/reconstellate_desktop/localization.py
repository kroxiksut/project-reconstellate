"""Desktop localization boundary backed by packaged language catalogs."""

from __future__ import annotations

import json
from functools import cache
from importlib.resources import files
from string import Formatter
from typing import Any

DEFAULT_LOCALE = "en"
_locale = DEFAULT_LOCALE


class LocalizationError(RuntimeError):
    """Raised when a catalog or a translation contract is invalid."""


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise LocalizationError(f"Duplicate translation key: {key}")
        result[key] = value
    return result


@cache
def _catalog(locale: str) -> dict[str, str]:
    resource = files("reconstellate_desktop.resources.translations").joinpath(f"{locale}.json")
    try:
        payload = json.loads(resource.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
    except (FileNotFoundError, json.JSONDecodeError) as error:
        raise LocalizationError(f"Invalid or missing locale catalog: {locale}") from error
    if not isinstance(payload, dict) or not all(
        isinstance(key, str) and isinstance(value, str) for key, value in payload.items()
    ):
        raise LocalizationError(f"Locale catalog must contain string entries: {locale}")
    return payload


def set_locale(locale: str) -> None:
    """Select the desktop locale for subsequently resolved presentation strings."""

    normalized = locale.strip().replace("-", "_").casefold()
    if not normalized:
        raise ValueError("Locale must not be empty")
    _catalog(normalized)
    global _locale
    _locale = normalized


def current_locale() -> str:
    return _locale


def resolve_translation_key(key: str) -> str:
    """Resolve a key stored in a typed presentation descriptor."""

    return tr(key)


def tr(key: str, /, **values: Any) -> str:
    """Resolve one stable key and format only its declared named placeholders."""

    catalog = _catalog(_locale)
    try:
        template = catalog[key]
    except KeyError:
        if _locale == DEFAULT_LOCALE:
            raise LocalizationError(f"Missing English translation key: {key}") from None
        try:
            template = _catalog(DEFAULT_LOCALE)[key]
        except KeyError:
            raise LocalizationError(f"Missing English translation key: {key}") from None

    expected = {
        field_name.split(".", 1)[0].split("[", 1)[0]
        for _, field_name, _, _ in Formatter().parse(template)
        if field_name
    }
    supplied = set(values)
    if expected != supplied:
        raise LocalizationError(
            f"Translation arguments for {key!r} must be {sorted(expected)!r}; "
            f"received {sorted(supplied)!r}"
        )
    return template.format(**values)
