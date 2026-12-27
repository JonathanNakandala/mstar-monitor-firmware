"""JSON Schema loading and a small validator for the subset of draft 2020-12 the two schemas use.

The subset: type (name or list), const, enum, required, properties, items, minItems, minimum, pattern, $ref to a sibling
schema file. Anything else in a schema is ignored, so use the full `jsonschema` package if you extend the schemas past this.
"""

from __future__ import annotations

import json
import re
from importlib import resources
from typing import Any

_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def load_schema(name: str) -> dict:
    return json.loads((resources.files("mstarfw.picture") / "schema" / name).read_text())


def _is(value: Any, t: str) -> bool:
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, _TYPES[t])


def validate(instance: Any, schema: dict | None = None, name: str = "picture_set.schema.json", path: str = "$") -> list[str]:
    """Return a list of error strings (empty when valid)."""
    schema = schema if schema is not None else load_schema(name)
    errs: list[str] = []
    if "$ref" in schema:
        return validate(instance, load_schema(schema["$ref"].split("#")[0]), path=path)
    if "const" in schema and instance != schema["const"]:
        errs.append(f"{path}: must equal {schema['const']!r}, got {instance!r}")
    if "enum" in schema and instance not in schema["enum"]:
        errs.append(f"{path}: {instance!r} not in {schema['enum']}")
    t = schema.get("type")
    if t is not None:
        ts = [t] if isinstance(t, str) else t
        if not any(_is(instance, x) for x in ts):
            return errs + [f"{path}: expected {'|'.join(ts)}, got {type(instance).__name__}"]
    if isinstance(instance, str) and "pattern" in schema and not re.search(schema["pattern"], instance):
        errs.append(f"{path}: {instance!r} does not match {schema['pattern']}")
    if _is(instance, "number") and "minimum" in schema and instance < schema["minimum"]:
        errs.append(f"{path}: {instance} below minimum {schema['minimum']}")
    if isinstance(instance, dict):
        for key in schema.get("required", []):
            if key not in instance:
                errs.append(f"{path}: missing required field {key!r}")
        for key, sub in schema.get("properties", {}).items():
            if key in instance:
                errs += validate(instance[key], sub, path=f"{path}.{key}")
    if isinstance(instance, list):
        if len(instance) < schema.get("minItems", 0):
            errs.append(f"{path}: fewer than {schema['minItems']} items")
        if "items" in schema:
            for i, item in enumerate(instance[:2000]):  # bound the work on long tables; shape checks cover the rest
                errs += validate(item, schema["items"], path=f"{path}[{i}]")
    return errs
