import csv
import io
import json
import re
from itertools import islice

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError


LIMIT = 100_000
MAX_FIELDS = 80
MAX_ROWS = 500


def _fields(text: str) -> dict:
    result = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = re.sub(r"[^a-z0-9]+", "_", key.strip().lower()).strip("_")
        if not key:
            continue
        if key in result:
            raise ValueError(f"Repeated field: {key}")
        result[key] = value.strip()
        if len(result) > MAX_FIELDS:
            raise ValueError("Too many fields")
    return result or {"text": text}


def _csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text))
    fields = reader.fieldnames or []
    if not fields or len(fields) > MAX_FIELDS or len(set(fields)) != len(fields) or "" in fields:
        raise ValueError("CSV needs unique, nonempty headers")
    rows = list(islice(reader, MAX_ROWS + 1))
    if len(rows) > MAX_ROWS:
        raise ValueError("Too many CSV rows")
    if any(None in row or None in row.values() for row in rows):
        raise ValueError("CSV rows must have the same width as their header")
    return rows


def _shape(document):
    pending = [(document, 0)]
    count = 0
    while pending:
        item, depth = pending.pop()
        count += 1
        if count > 5000 or depth > 16:
            raise ValueError("Input exceeds the supported document complexity")
        if isinstance(item, dict):
            pending.extend((value, depth + 1) for value in item.values())
        elif isinstance(item, list):
            pending.extend((value, depth + 1) for value in item)


def _validator(schema: dict | bool):
    if not isinstance(schema, (dict, bool)):
        raise ValueError("schema must be a JSON Schema object or boolean")
    pending = [schema]
    forbidden = {"$ref", "$dynamicRef", "$recursiveRef", "pattern", "patternProperties",
                 "contentEncoding", "contentMediaType"}
    nodes = 0
    while pending:
        item = pending.pop()
        nodes += 1
        if nodes > 250:
            raise ValueError("Schema exceeds the supported complexity")
        if isinstance(item, dict):
            for key, value in item.items():
                if key in forbidden:
                    raise ValueError(f"Unsupported untrusted schema keyword: {key}")
                if key in ("properties", "$defs", "dependentSchemas") and isinstance(value, dict):
                    pending.extend(value.values())
                elif isinstance(value, (dict, list)):
                    pending.append(value)
        elif isinstance(item, list):
            pending.extend(item)
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise ValueError(f"Invalid JSON Schema: {exc.message[:180]}") from exc
    return Draft202012Validator(schema)


async def run(payload: dict, services) -> dict:
    if "input" not in payload:
        raise ValueError("input is required")
    value = payload["input"]
    kind = payload.get("format", "auto")
    if kind not in ("auto", "json", "csv", "text", "fields"):
        raise ValueError("format must be auto, json, csv, text, or fields")
    if isinstance(value, str):
        if len(value.encode()) > LIMIT:
            raise ValueError("Input is too large")
        if kind == "auto":
            kind = "json" if value.lstrip().startswith(("[", "{")) else "fields"
        if kind == "json":
            try:
                value = json.loads(value)
            except ValueError as exc:
                raise ValueError("Malformed JSON input") from exc
        elif kind == "csv":
            value = _csv(value)
        elif kind == "fields":
            value = _fields(value)
        else:
            value = {"text": value}
    elif kind in ("auto", "json"):
        kind = "json"
    else:
        raise ValueError(f"{kind} input must be text")
    _shape(value)
    validation = None
    if "schema" in payload:
        validator = _validator(payload["schema"])
        errors = list(islice(validator.iter_errors(value), 10))
        validation = {
            "valid": not errors,
            "errors": [{"path": list(error.absolute_path), "rule": error.validator,
                        "message": error.message[:180]} for error in errors],
        }
    return {"format": kind, "data": value, "validation": validation}
