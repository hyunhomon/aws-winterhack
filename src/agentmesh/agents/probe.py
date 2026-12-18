from time import perf_counter

from agentmesh.services import PeerError


async def run(payload: dict, services) -> dict:
    address = payload.get("address")
    message = payload.get("message", "ping")
    contains = payload.get("contains")
    timeout = payload.get("timeout_seconds", 10)
    if not isinstance(address, str) or not address:
        raise ValueError("address is required")
    if not isinstance(message, (str, dict)):
        raise ValueError("message must be a string or JSON object")
    if contains is not None and (not isinstance(contains, str) or not contains.strip()):
        raise ValueError("contains must be a nonempty substring")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 < timeout <= 30:
        raise ValueError("timeout_seconds must be greater than zero and at most 30")
    started = perf_counter()
    try:
        reply = await services.call(address, message, timeout)
    except PeerError as exc:
        return {"address": address, "status": "unreachable",
                "elapsed_ms": round((perf_counter() - started) * 1000, 1), "detail": str(exc)}
    text = reply["text"]
    confirmed = contains is None or contains.casefold() in text.casefold()
    return {
        "address": address, "status": "passed" if confirmed else "unexpected_response",
        "elapsed_ms": round((perf_counter() - started) * 1000, 1),
        "contains": contains, "reply_preview": text[:2000],
    }
