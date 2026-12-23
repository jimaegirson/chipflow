#!/usr/bin/env bash
# Project verification gate for chipflow. Exits non-zero on any failure.
# Validates schema/stylecard.schema.json, presets/*.json and data/aliases.json
# using only the Python standard library (no third-party dependencies), then
# runs the stdlib unittest suite under tests/.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

python3 - <<'PY'
import json
import sys
from pathlib import Path

ROOT = Path.cwd()
errors = []


def err(msg):
    errors.append(msg)


def resolve_ref(ref, root_schema):
    if not ref.startswith("#/"):
        err(f"unsupported $ref {ref!r}")
        return None
    node = root_schema
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            err(f"unresolvable $ref {ref!r}")
            return None
    return node


def type_ok(value, expected):
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    err(f"unknown schema type {expected!r}")
    return False


def fmt(path):
    return path or "<root>"


def validate(value, schema, path, root_schema):
    if not isinstance(schema, dict):
        err(f"{fmt(path)}: schema node is not an object")
        return

    if "$ref" in schema:
        target = resolve_ref(schema["$ref"], root_schema)
        if target is not None:
            validate(value, target, path, root_schema)
        return

    if "const" in schema and value != schema["const"]:
        err(f"{fmt(path)}: expected const {schema['const']!r}, got {value!r}")

    if "enum" in schema and value not in schema["enum"]:
        err(f"{fmt(path)}: {value!r} is not one of {schema['enum']}")

    expected_type = schema.get("type")
    if expected_type is not None and not type_ok(value, expected_type):
        err(f"{fmt(path)}: expected type {expected_type}, got {type(value).__name__}")
        return

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            err(f"{fmt(path)}: string shorter than minLength {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            err(f"{fmt(path)}: string longer than maxLength {schema['maxLength']}")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            err(f"{fmt(path)}: {value} < minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            err(f"{fmt(path)}: {value} > maximum {schema['maximum']}")

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            err(f"{fmt(path)}: array shorter than minItems {schema['minItems']}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            err(f"{fmt(path)}: array longer than maxItems {schema['maxItems']}")
        if "items" in schema:
            for i, item in enumerate(value):
                validate(item, schema["items"], f"{path}[{i}]", root_schema)

    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                err(f"{fmt(path)}: missing required property {key!r}")
        properties = schema.get("properties", {})
        for key, sub in properties.items():
            if key in value:
                validate(value[key], sub, f"{path}.{key}", root_schema)
        if schema.get("additionalProperties") is False:
            extra = sorted(set(value) - set(properties))
            if extra:
                err(f"{fmt(path)}: unexpected properties {extra}")


def load_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        err(f"{path}: invalid JSON: {exc}")
        return None


# 1. Schema itself must be valid JSON with the expected shape.
schema_path = ROOT / "schema" / "stylecard.schema.json"
schema = load_json(schema_path)
if not isinstance(schema, dict):
    err(f"{schema_path}: schema must be a JSON object")

print(f"OK schema {schema_path.relative_to(ROOT)}")

# 2. Every preset must validate against the schema.
preset_paths = sorted((ROOT / "presets").glob("*.json"))
if not preset_paths:
    err("presets/: no preset JSON files found")

preset_names = set()
for preset_path in preset_paths:
    preset_names.add(preset_path.stem)
    data = load_json(preset_path)
    if data is None:
        continue
    before = len(errors)
    if isinstance(schema, dict):
        validate(data, schema, "", schema)
    if len(errors) == before:
        print(f"OK {preset_path.relative_to(ROOT)}")
    else:
        err(f"{preset_path.relative_to(ROOT)}: failed schema validation")

# 3. Alias router must reference existing presets and use lower-case terms.
aliases_path = ROOT / "data" / "aliases.json"
aliases = load_json(aliases_path)
if isinstance(aliases, dict):
    groups = aliases.get("aliases")
    if not isinstance(groups, list) or not groups:
        err("data/aliases.json: 'aliases' must be a non-empty array")
    else:
        seen_terms = {}
        for i, group in enumerate(groups):
            where = f"data/aliases.json aliases[{i}]"
            if not isinstance(group, dict):
                err(f"{where}: must be an object")
                continue
            preset = group.get("preset")
            if preset not in preset_names:
                err(f"{where}: preset {preset!r} has no presets/{preset}.json")
            terms = group.get("terms")
            if not isinstance(terms, list) or not terms:
                err(f"{where}: 'terms' must be a non-empty array")
                continue
            for term in terms:
                if not isinstance(term, str) or not term.strip():
                    err(f"{where}: empty/non-string term {term!r}")
                    continue
                if term != term.lower():
                    err(f"{where}: term {term!r} must be lower-case")
                if term in seen_terms and seen_terms[term] != preset:
                    err(
                        f"{where}: term {term!r} duplicated across "
                        f"{seen_terms[term]!r} and {preset!r}"
                    )
                seen_terms[term] = preset
        if not errors:
            print(f"OK {aliases_path.relative_to(ROOT)} ({len(groups)} alias groups)")
else:
    err("data/aliases.json: must be a JSON object")

if errors:
    print("\nFAILURES:", file=sys.stderr)
    for e in errors:
        print(f"  - {e}", file=sys.stderr)
    sys.exit(1)

print("chipflow asset verification passed.")
PY

PYTHONPATH=src python3 -m unittest discover -s tests -v
