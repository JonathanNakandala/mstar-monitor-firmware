"""Small JSON Schema subset validator (jsonschema is not a project dependency).

Supported keywords: type, enum, const, required, properties, additionalProperties (bool or schema), items,
pattern, minimum, anyOf, oneOf, $ref (local "#/$defs/..." only). Anything else in a schema is ignored, which
is safe because the schema in this directory uses only these. Errors are strings "$.path: message".
"""

from __future__ import annotations

import re
from typing import Any

_TYPES = {
    "object": dict, "array": list, "string": str, "boolean": bool, "null": type(None),
}


def _is_type(value: Any, name: str) -> bool:
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "boolean":
        return isinstance(value, bool)
    return isinstance(value, _TYPES[name]) and not (name != "boolean" and isinstance(value, bool))


def _resolve(root: dict, ref: str) -> dict:
    if not ref.startswith("#/"):
        raise ValueError(f"only local refs are supported: {ref}")
    node: Any = root
    for part in ref[2:].split("/"):
        node = node[part]
    return node


def validate(value: Any, schema: dict, root: dict | None = None, path: str = "$") -> list[str]:
    """All violations of `schema` by `value`, empty when valid."""
    root = schema if root is None else root
    if "$ref" in schema:
        return validate(value, _resolve(root, schema["$ref"]), root, path)
    errs: list[str] = []
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(value, n) for n in names):
            return [f"{path}: expected {'/'.join(names)}, got {type(value).__name__}"]
    if "const" in schema and value != schema["const"]:
        errs.append(f"{path}: must be {schema['const']!r}, got {value!r}")
    if "enum" in schema and value not in schema["enum"]:
        errs.append(f"{path}: {value!r} not one of {schema['enum']}")
    if "pattern" in schema and isinstance(value, str) and not re.search(schema["pattern"], value):
        errs.append(f"{path}: {value!r} does not match {schema['pattern']}")
    if "minimum" in schema and _is_type(value, "number") and value < schema["minimum"]:
        errs.append(f"{path}: {value} below minimum {schema['minimum']}")
    for key, branch in (("anyOf", any), ("oneOf", None)):
        if key in schema:
            results = [validate(value, s, root, path) for s in schema[key]]
            ok = sum(1 for r in results if not r)
            if (branch is any and ok == 0) or (branch is None and ok != 1):
                detail = "; ".join(r[0] for r in results if r)
                errs.append(f"{path}: matches {ok} of the {key} alternatives ({detail})")
    if isinstance(value, dict):
        errs += _object(value, schema, root, path)
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            errs += validate(item, schema["items"], root, f"{path}[{i}]")
    return errs


def _object(value: dict, schema: dict, root: dict, path: str) -> list[str]:
    errs = [f"{path}: missing required key {k!r}" for k in schema.get("required", []) if k not in value]
    props = schema.get("properties", {})
    extra = schema.get("additionalProperties", True)
    for key, item in value.items():
        if key in props:
            errs += validate(item, props[key], root, f"{path}.{key}")
        elif extra is False:
            errs.append(f"{path}: unknown key {key!r}")
        elif isinstance(extra, dict):
            errs += validate(item, extra, root, f"{path}.{key}")
    return errs
