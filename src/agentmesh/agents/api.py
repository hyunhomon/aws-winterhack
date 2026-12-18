"""Inspect OpenAPI JSON, export a read-only adapter, and call public REST endpoints."""

import json
import math
import re
from urllib.parse import quote, urlencode, urljoin, urlsplit, urlunsplit

from .public_http import fetch, public_url


METHODS = ("get", "head", "post", "put", "patch", "delete", "options", "trace", "query")
TEMPLATE = re.compile(r"\{([^{}]+)\}")
SCALAR_TYPES = {"string", "boolean", "integer", "number"}
MAX_OUTPUT = 8_000


def _object(value, label):
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object.")
    return value


async def _load_spec(payload):
    if "spec" in payload and "spec_url" in payload:
        raise ValueError("Provide either spec or spec_url.")
    source = None
    if "spec_url" in payload:
        response = (await fetch(payload["spec_url"])).require_success()
        source = response.url
        spec = response.json()
    else:
        spec = payload.get("spec")
    spec = _object(spec, "OpenAPI document")
    version = spec.get("openapi")
    if not isinstance(version, str) or not re.fullmatch(r"3\.[012]\.\d+(?:[-+][\w.-]+)?", version):
        raise ValueError("Provide an OpenAPI 3.0, 3.1, or 3.2 JSON document.")
    _object(spec.get("paths", {}), "OpenAPI paths")
    return spec, source


def _operations(spec):
    for path, item in spec.get("paths", {}).items():
        if not isinstance(path, str) or not path.startswith("/") or not isinstance(item, dict):
            continue
        for method in METHODS:
            operation = item.get(method)
            if isinstance(operation, dict):
                operation_id = operation.get("operationId")
                if not isinstance(operation_id, str) or not operation_id:
                    operation_id = f"{method.upper()} {path}"
                yield operation_id, method.upper(), path, item, operation


def _inspect(spec, source):
    info = spec.get("info")
    info = info if isinstance(info, dict) else {}
    operations = [
        {
            "operation_id": operation_id[:150],
            "method": method,
            "path": path[:500],
            "summary": str(operation.get("summary") or "")[:250],
        }
        for operation_id, method, path, _, operation in _operations(spec)
    ]
    return {
        "openapi": spec["openapi"],
        "title": str(info.get("title") or "")[:200],
        "version": str(info.get("version") or "")[:80],
        "source_url": source,
        "operation_count": len(operations),
        "operations": operations[:20],
        "truncated": len(operations) > 20,
    }


def _local_parameter(spec, parameter):
    parameter = _object(parameter, "Parameter")
    ref = parameter.get("$ref")
    if ref is None:
        return parameter
    if not isinstance(ref, str) or not ref.startswith("#/components/parameters/"):
        raise ValueError("Adapter generation supports local component parameter references.")
    components = _object(spec.get("components"), "OpenAPI components")
    parameters = _object(components.get("parameters"), "Component parameters")
    key = ref.removeprefix("#/components/parameters/").replace("~1", "/").replace("~0", "~")
    resolved = _object(parameters.get(key), "Referenced parameter")
    if "$ref" in resolved:
        raise ValueError("Adapter generation supports one local parameter reference per parameter.")
    return resolved


def _parameters(spec, path_item, operation):
    merged = {}
    for scope in (path_item, operation):
        parameters = scope.get("parameters", [])
        if not isinstance(parameters, list):
            raise ValueError("OpenAPI parameters must be an array.")
        for entry in parameters:
            parameter = _local_parameter(spec, entry)
            location, name = parameter.get("in"), parameter.get("name")
            if not isinstance(location, str) or not isinstance(name, str) or not name:
                raise ValueError("An OpenAPI parameter needs a name and a location.")
            merged[(location, name)] = parameter

    supported = []
    for (location, name), parameter in merged.items():
        required = location == "path" or parameter.get("required") is True
        if location not in {"path", "query"}:
            if required:
                raise ValueError("Adapters cannot send required headers or cookies.")
            continue
        schema = parameter.get("schema")
        value_type = schema.get("type") if isinstance(schema, dict) else None
        default_style = "simple" if location == "path" else "form"
        if (
            not isinstance(value_type, str)
            or value_type not in SCALAR_TYPES
            or parameter.get("style", default_style) != default_style
        ):
            if required:
                raise ValueError(f"Parameter '{name}' requires unsupported serialization.")
            continue
        supported.append({"location": location, "name": name, "type": value_type, "required": required})
    return supported


def _base_url(spec, source, item, operation):
    servers = operation.get("servers") or item.get("servers") or spec.get("servers") or [{"url": "/"}]
    if not isinstance(servers, list):
        raise ValueError("OpenAPI servers must be an array.")
    server = _object(servers[0], "OpenAPI server")
    url = server.get("url")
    if not isinstance(url, str) or not url:
        raise ValueError("The server needs a URL.")
    variables = _object(server.get("variables", {}), "OpenAPI server variables")
    for key in TEMPLATE.findall(url):
        variable = _object(variables.get(key), "Server variable")
        default = variable.get("default")
        if not isinstance(default, str):
            raise ValueError(f"Server variable '{key}' needs a default string.")
        url = url.replace("{" + key + "}", default)
    if source:
        url = urljoin(source, url)
    return public_url(url)


def _adapter(spec, source, payload):
    requested = payload.get("operation_id")
    if not isinstance(requested, str) or not requested:
        raise ValueError("Provide an operation_id from the inspection result.")
    matches = [entry for entry in _operations(spec) if entry[0] == requested]
    if len(matches) != 1:
        raise ValueError("The operation_id must identify exactly one operation.")
    operation_id, method, path, item, operation = matches[0]
    if method != "GET":
        raise ValueError("Callable adapters support read-only GET operations.")
    security = operation.get("security", spec.get("security", []))
    if not isinstance(security, list) or (security and {} not in security):
        raise ValueError("This operation requires authentication. Adapters use public endpoints.")
    request_body = operation.get("requestBody")
    if isinstance(request_body, dict) and (request_body.get("required") or "$ref" in request_body):
        raise ValueError("The operation requires a request body. Adapters use body-free GET.")
    parameters = _parameters(spec, item, operation)
    adapter = {
        "operation_id": operation_id,
        "method": method,
        "base_url": _base_url(spec, source, item, operation),
        "path": path,
        "parameters": parameters,
    }
    _adapter_parts(adapter)
    return adapter


def _adapter_parts(adapter):
    adapter = _object(adapter, "Adapter")
    if adapter.get("method") != "GET":
        raise ValueError("Callable adapters must use GET.")
    base = urlsplit(public_url(adapter.get("base_url")))
    path = adapter.get("path")
    if (
        base.query or not isinstance(path, str) or not path.startswith("/")
        or path.startswith("//") or any(marker in path for marker in ("?", "#", "\\"))
    ):
        raise ValueError("Use a base URL and an absolute path template without a query or fragment.")
    parameters = adapter.get("parameters")
    if not isinstance(parameters, list) or len(parameters) > 50:
        raise ValueError("Adapter parameters must be an array of at most 50 entries.")
    identities = set()
    path_names = set()
    for entry in parameters:
        parameter = _object(entry, "Adapter parameter")
        location, name, value_type = parameter.get("location"), parameter.get("name"), parameter.get("type")
        if (
            not isinstance(location, str) or location not in {"path", "query"}
            or not isinstance(name, str) or not name
            or not isinstance(value_type, str) or value_type not in SCALAR_TYPES
            or type(parameter.get("required")) is not bool
            or (location, name) in identities
        ):
            raise ValueError("Invalid or duplicate adapter parameter.")
        identities.add((location, name))
        if location == "path":
            path_names.add(name)
    unresolved = TEMPLATE.sub("", path)
    if "{" in unresolved or "}" in unresolved or set(TEMPLATE.findall(path)) != path_names:
        raise ValueError("Path templates and path parameters do not match.")
    return base, path, parameters


def _scalar(value, value_type, name):
    expected = {
        "string": (str,),
        "boolean": (bool,),
        "integer": (int,),
        "number": (int, float),
    }
    if type(value) not in expected[value_type] or (
        type(value) is float and not math.isfinite(value)
    ):
        raise ValueError(f"Parameter '{name}' must be a {value_type}.")
    if value_type == "boolean":
        return "true" if value else "false"
    return str(value)


def _bound_url(adapter, arguments):
    base, path, parameters = _adapter_parts(adapter)
    arguments = _object(arguments, "Adapter arguments")
    path_values = _object(arguments.get("path", {}), "Path arguments")
    query_values = _object(arguments.get("query", {}), "Query arguments")
    extras = {
        (location, name)
        for location, values in (("path", path_values), ("query", query_values))
        for name in values
    }
    query = []
    resolved_path = {}
    for parameter in parameters:
        name, location = parameter["name"], parameter["location"]
        values = path_values if location == "path" else query_values
        extras.discard((location, name))
        if name not in values:
            if parameter["required"] or location == "path":
                raise ValueError(f"Provide {location} parameter '{name}'.")
            continue
        value = _scalar(values[name], parameter["type"], name)
        if location == "query":
            query.append((name, value))
        else:
            if value in {"", ".", ".."}:
                raise ValueError(f"Path parameter '{name}' must be a nonempty path component.")
            resolved_path[name] = quote(value, safe="")
    if extras:
        raise ValueError("Arguments contain an undeclared path or query parameter.")
    path = TEMPLATE.sub(lambda match: resolved_path[match.group(1)], path)
    url = urlunsplit(("https", base.netloc, base.path.rstrip("/") + path, urlencode(query), ""))
    return public_url(url)


async def _request(url):
    response = await fetch(url)
    result = {
        "url": response.url,
        "status": response.status,
        "ok": 200 <= response.status < 300,
        "content_type": response.content_type,
    }
    if response.content_type == "application/json" or response.content_type.endswith("+json"):
        body = response.json()
        encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
        if len(encoded) <= MAX_OUTPUT:
            return {**result, "body": body, "truncated": False}
        return {**result, "body_preview": encoded[:MAX_OUTPUT], "truncated": True}
    if response.content_type.startswith("text/"):
        text = response.text()
        return {**result, "body": text[:MAX_OUTPUT], "truncated": len(text) > MAX_OUTPUT}
    if response.body:
        raise ValueError("The REST endpoint must return JSON or plain text.")
    return {**result, "body": None, "truncated": False}


async def run(payload, services):
    action = payload.get("action", "request" if "url" in payload else "inspect")
    if action == "request":
        if payload.get("method", "GET") != "GET":
            raise ValueError("AgentAPI supports public, read-only GET requests.")
        return await _request(payload.get("url"))
    if action == "call":
        url = _bound_url(payload.get("adapter"), payload.get("arguments", {}))
        return await _request(url)
    if action in ("inspect", "adapter"):
        spec, source = await _load_spec(payload)
        if action == "inspect":
            return _inspect(spec, source)
        return {"adapter": _adapter(spec, source, payload)}
    raise ValueError("Choose action 'inspect', 'adapter', 'request', or 'call'.")
