import asyncio
from time import perf_counter

from agentmesh.services import PeerError


def _resolve(value, outputs):
    if isinstance(value, list):
        return [_resolve(item, outputs) for item in value]
    if not isinstance(value, dict):
        return value
    if "$from" not in value:
        return {key: _resolve(item, outputs) for key, item in value.items()}
    source = value["$from"]
    path = value.get("$path", [])
    if not isinstance(source, str) or not isinstance(path, list) or len(path) > 10:
        raise ValueError("Workflow references require a stage ID and an optional path list")
    try:
        result = outputs[source]
        for part in path:
            if isinstance(part, int) and not isinstance(part, bool) and part >= 0 and isinstance(result, list):
                result = result[part]
            elif isinstance(part, str) and isinstance(result, dict):
                result = result[part]
            else:
                raise KeyError(part)
    except (KeyError, IndexError) as exc:
        raise ValueError(f"Cannot resolve workflow reference {source!r}") from exc
    return result


def _validate(stages: list):
    identifiers = set()
    if not isinstance(stages, list) or not 1 <= len(stages) <= 4:
        raise ValueError("stages must contain one to four parallel groups")
    for stage in stages:
        if not isinstance(stage, list) or not 1 <= len(stage) <= 4:
            raise ValueError("A parallel group must contain one to four steps")
        for step in stage:
            if not isinstance(step, dict):
                raise ValueError("Every step must be an object")
            key = step.get("id")
            if not isinstance(key, str) or not 1 <= len(key) <= 40 or key in identifiers:
                raise ValueError("Every step must have a unique ID of at most 40 characters")
            identifiers.add(key)
            address = step.get("address")
            fallback = step.get("fallback")
            timeout = step.get("timeout_seconds", 8)
            retries = step.get("retries", 0)
            if not isinstance(address, str) or not address or not isinstance(fallback, (str, type(None))):
                raise ValueError(f"Invalid peer address in step {key}")
            if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 15:
                raise ValueError(f"Invalid timeout in step {key}")
            if isinstance(retries, bool) or not isinstance(retries, int) or not 0 <= retries <= 2:
                raise ValueError(f"Invalid retry count in step {key}")
    if len(identifiers) > 8:
        raise ValueError("A workflow may contain at most eight steps")


async def _execute(step, outputs, services):
    step_id = step["id"]
    attempts = []
    try:
        request = _resolve(step.get("input", {"action": "ping"}), outputs)
        if not isinstance(request, (str, dict)):
            raise ValueError("A peer input must resolve to an object or string")
    except ValueError as exc:
        return step_id, {"status": "failed", "detail": str(exc), "attempts": attempts}

    endpoints = [step["address"]] * (step.get("retries", 0) + 1)
    if step.get("fallback"):
        endpoints.append(step["fallback"])
    for index, address in enumerate(endpoints, 1):
        started = perf_counter()
        attempt = {"attempt": index, "address": address}
        try:
            reply = await services.call(address, request, step.get("timeout_seconds", 8))
            result = reply["data"] if reply["data"] is not None else reply["text"]
            if isinstance(result, dict) and result.get("ok") is False:
                raise PeerError("Peer reported a structured error")
            attempt["status"] = "passed"
        except PeerError as exc:
            attempt.update(status="failed", detail=str(exc))
        attempt["elapsed_ms"] = round((perf_counter() - started) * 1000, 1)
        attempts.append(attempt)
        if attempt["status"] == "passed":
            return step_id, {"status": "passed", "output": result, "attempts": attempts}
    return step_id, {"status": "failed", "attempts": attempts}


async def run(payload: dict, services) -> dict:
    stages = payload.get("stages")
    _validate(stages)
    trace = {}
    outputs = {}
    status = "passed"
    try:
        async with asyncio.timeout(58):
            for group in stages:
                results = await asyncio.gather(
                    *(_execute(step, outputs, services) for step in group)
                )
                trace.update(results)
                outputs.update(
                    (key, entry["output"]) for key, entry in results if entry["status"] == "passed"
                )
                if len(outputs) != len(trace):
                    status = "partial_failure"
    except TimeoutError:
        status = "timeout"
    skipped = [step["id"] for group in stages for step in group if step["id"] not in trace]
    return {"status": status, "steps": trace, "skipped": skipped}
