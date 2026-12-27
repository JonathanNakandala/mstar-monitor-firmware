"""The committed JSON Schema of a report, and a tiny validator for it (no third-party dependency).

`validate(doc)` returns a list of error strings (empty when valid). It supports exactly the keywords the schema uses:
type, enum, const, required, properties, additionalProperties (false), items, $ref to #/$defs/...
"""

from __future__ import annotations

import json
from importlib import resources
from typing import Any

_TYPES = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool, "null": type(None)}


def load_schema() -> dict[str, Any]:
    return json.loads((resources.files("mstarfw.report") / "report.schema.json").read_text())


def _check(doc: Any, sch: dict, root: dict, path: str, errs: list[str]) -> None:
    if "$ref" in sch:
        node = root
        for part in sch["$ref"].lstrip("#/").split("/"):
            node = node[part]
        return _check(doc, node, root, path, errs)
    if "const" in sch and doc != sch["const"]:
        errs.append(f"{path}: expected {sch['const']!r}")
    if "enum" in sch and doc not in sch["enum"]:
        errs.append(f"{path}: {doc!r} not in {sch['enum']}")
    t = sch.get("type")
    if t and (not isinstance(doc, _TYPES[t]) or (t == "integer" and isinstance(doc, bool))):
        errs.append(f"{path}: expected {t}, got {type(doc).__name__}")
        return
    if isinstance(doc, dict):
        for k in sch.get("required", []):
            if k not in doc:
                errs.append(f"{path}: missing {k!r}")
        props = sch.get("properties", {})
        for k, v in doc.items():
            if k in props:
                _check(v, props[k], root, f"{path}.{k}", errs)
            elif sch.get("additionalProperties") is False:
                errs.append(f"{path}: unexpected {k!r}")
    if isinstance(doc, list) and "items" in sch:
        for i, v in enumerate(doc):
            _check(v, sch["items"], root, f"{path}[{i}]", errs)


def validate_against(doc: Any, schema: dict[str, Any]) -> list[str]:
    """Validate `doc` against any schema (same keyword subset); used for the per-command `data` shapes."""
    errs: list[str] = []
    _check(doc, schema, schema, "$", errs)
    return errs


def command_data_schema(command: str) -> dict[str, Any] | None:
    """The `data` schema of a command (schemas/command-data.schema.json), or None when it has none."""
    doc = json.loads((resources.files("mstarfw.schemas") / "command-data.schema.json").read_text())
    return doc["commands"].get(command)


def validate(doc: Any) -> list[str]:
    schema = load_schema()
    errs: list[str] = []
    _check(doc, schema, schema, "$", errs)
    return errs
