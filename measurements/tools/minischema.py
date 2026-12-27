"""Minimal JSON Schema subset validator (stdlib only).

Supports the keywords used by the schemas in ../schema: type (string or list),
required, properties, additionalProperties (bool or schema), items, enum,
const, pattern, minimum, minItems, $ref to "#/$defs/<name>" and oneOf.
It exists so the proposal can be checked without adding a dependency; it is
not a general validator. If the `jsonschema` package is installed, the tests
also run it against the same schemas.
"""

import re

_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "boolean": bool,
    "null": type(None),
}


def _is_type(value, name):
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, _TYPES[name])


def validate(value, schema, root=None, path="$"):
    """Return a list of error strings; empty means valid."""
    root = root if root is not None else schema
    errors = []
    if "$ref" in schema:
        ref = schema["$ref"]
        if not ref.startswith("#/$defs/"):
            raise ValueError("unsupported $ref " + ref)
        return validate(value, root["$defs"][ref[len("#/$defs/"):]], root, path)
    if "oneOf" in schema:
        matches = [s for s in schema["oneOf"] if not validate(value, s, root, path)]
        if len(matches) != 1:
            errors.append("%s: matches %d of oneOf" % (path, len(matches)))
        return errors
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(value, n) for n in names):
            return ["%s: expected %s, got %s" % (path, "|".join(names), type(value).__name__)]
    if "const" in schema and value != schema["const"]:
        errors.append("%s: expected const %r" % (path, schema["const"]))
    if "enum" in schema and value not in schema["enum"]:
        errors.append("%s: %r not in enum" % (path, value))
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        errors.append("%s: %r does not match %s" % (path, value, schema["pattern"]))
    if _is_type(value, "number") and "minimum" in schema and value < schema["minimum"]:
        errors.append("%s: %r below minimum" % (path, value))
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append("%s: missing %s" % (path, key))
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in props:
                errors.extend(validate(item, props[key], root, path + "." + key))
            elif extra is False:
                errors.append("%s: unexpected property %s" % (path, key))
            elif isinstance(extra, dict):
                errors.extend(validate(item, extra, root, path + "." + key))
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append("%s: fewer than %d items" % (path, schema["minItems"]))
        if "items" in schema:
            for i, item in enumerate(value):
                errors.extend(validate(item, schema["items"], root, "%s[%d]" % (path, i)))
    return errors
