"""
finish.py
---------
Finishing a split conversion from its rules file (``docs/splitting.md``,
*Finishing the files*): ``imports`` adds import entries to a unit's file, and
``extend`` merges TOSCA declarations into the types generated in it.
"""

from __future__ import annotations

__author__ = "Chris Lauwers"
__copyright__ = "Copyright (c) 2022-2026, Ubicity Corp."
__email__ = "info@ubicity.com"

import copy
from collections.abc import Collection, Mapping
from typing import Any

__all__ = ["EXTEND_KEYS", "FinishError", "check_finishing", "finish_document",
           "parse_extend", "parse_imports"]

#: Declarations ``extend`` replaces.
_REPLACED = ("description", "derived_from")
#: Declarations ``extend`` adds to or replaces entry by entry.
_BY_NAME = ("metadata", "properties", "attributes", "capabilities", "interfaces", "artifacts")
#: Declarations ``extend`` appends to.
_APPENDED = ("requirements",)
EXTEND_KEYS: tuple[str, ...] = (*_REPLACED, *_BY_NAME, *_APPENDED)

#: The order the keys of a type are written in.
_ORDER = ("description", "derived_from", "version", "metadata", "properties", "attributes",
          "capabilities", "requirements", "interfaces", "artifacts")

#: The sections of a TOSCA file that hold types ``extend`` can name.
_TYPE_SECTIONS = ("node_types", "data_types", "relationship_types", "interface_types")


class FinishError(Exception):
    """Raised when finishing declarations are malformed or name what was not generated."""


def parse_imports(value: Any) -> dict[str, list[dict[str, Any]]]:
    """Validate the rules file's ``imports``: unit name → list of import entries."""
    if not isinstance(value, Mapping):
        raise FinishError("'imports' must map unit names to lists of import entries")
    result: dict[str, list[dict[str, Any]]] = {}
    for unit, entries in value.items():
        if not isinstance(entries, list):
            raise FinishError(f"imports of unit '{unit}' must be a list")
        for entry in entries:
            if not isinstance(entry, Mapping) or ("url" in entry) == ("profile" in entry):
                raise FinishError(
                    f"imports of unit '{unit}': each entry gives a 'url' or a 'profile'")
        result[str(unit)] = [dict(e) for e in entries]
    return result


def parse_extend(value: Any) -> dict[str, dict[str, dict[str, Any]]]:
    """Validate the rules file's ``extend``: unit name → type name → declarations."""
    if not isinstance(value, Mapping):
        raise FinishError("'extend' must map unit names to types")
    result: dict[str, dict[str, dict[str, Any]]] = {}
    for unit, types in value.items():
        if not isinstance(types, Mapping):
            raise FinishError(f"extend of unit '{unit}' must map type names to declarations")
        for name, decl in types.items():
            if not isinstance(decl, Mapping):
                raise FinishError(f"extend of '{unit}' type '{name}' must be a mapping")
            unknown = set(decl) - set(EXTEND_KEYS)
            if unknown:
                raise FinishError(f"extend of '{unit}' type '{name}': unknown keys: "
                                  f"{', '.join(sorted(unknown))}")
            for key in _BY_NAME:
                if key in decl and not isinstance(decl[key], Mapping):
                    raise FinishError(f"extend of '{unit}' type '{name}': '{key}' is a mapping")
            if "requirements" in decl and not isinstance(decl["requirements"], list):
                raise FinishError(f"extend of '{unit}' type '{name}': 'requirements' is a list")
        result[str(unit)] = {str(n): dict(d) for n, d in types.items()}
    return result


def check_finishing(units: Collection[str], imports: Mapping[str, Any],
                    extend: Mapping[str, Any]) -> None:
    """Refuse finishing declarations for a unit the run does not write."""
    missing = sorted((set(imports) | set(extend)) - set(units))
    if missing:
        raise FinishError(f"the rules finish units the split does not write: {', '.join(missing)}")


def finish_document(doc: dict[str, Any], unit: str,
                    imports: Mapping[str, list[dict[str, Any]]],
                    extend: Mapping[str, Mapping[str, Mapping[str, Any]]]) -> None:
    """Apply *unit*'s finishing declarations to its TOSCA document, in place."""
    extra = imports.get(unit)
    if extra:
        doc["imports"] = [copy.deepcopy(e) for e in extra] + list(doc.get("imports") or [])
        _reorder_document(doc)
    for name, decl in (extend.get(unit) or {}).items():
        sections = [s for s in _TYPE_SECTIONS if name in (doc.get(s) or {})]
        if not sections:
            raise FinishError(f"extend names type '{name}', which unit '{unit}' does not define")
        section = doc[sections[0]]
        section[name] = _merge(section[name], decl)


def _merge(generated: dict[str, Any], decl: Mapping[str, Any]) -> dict[str, Any]:
    merged = dict(generated)
    for key, value in decl.items():
        value = copy.deepcopy(value)
        if key in _BY_NAME:
            merged[key] = {**(merged.get(key) or {}), **value}
        elif key in _APPENDED:
            merged[key] = [*(merged.get(key) or []), *value]
        else:
            merged[key] = value
    ordered = {k: merged[k] for k in _ORDER if k in merged}
    ordered.update({k: v for k, v in merged.items() if k not in ordered})
    return ordered


def _reorder_document(doc: dict[str, Any]) -> None:
    """Keep ``imports`` with the header keys, ahead of the type sections."""
    head = ("tosca_definitions_version", "profile", "description", "metadata", "imports")
    ordered = {k: doc[k] for k in head if k in doc}
    ordered.update({k: v for k, v in doc.items() if k not in ordered})
    doc.clear()
    doc.update(ordered)
