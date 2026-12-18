import asyncio
import json
import logging
import math
from uuid import UUID

from uagents import Agent, Context, Model, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement, ChatMessage, EndSessionContent, MetadataContent,
    StartSessionContent, TextContent, chat_protocol_spec,
)
from uagents_core.identity import is_valid_address
from uagents_core.types import DeliveryStatus

from agentmesh.catalog import CATALOG, load_runner
from agentmesh.services import PeerError, Services


logger = logging.getLogger("agentmesh")
MAX_PAYLOAD = 2_000_000
CHAT_LIMIT = 24_000
MAX_JOBS = 12
MAX_HOPS = 4
JSON_FENCE = chr(96) * 3


def error_result(code: str, message: str) -> dict:
    return {"ok": False, "error": {"code": code, "message": message}}


def json_text(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def load_object(text: str) -> dict:
    if len(text.encode()) > MAX_PAYLOAD:
        raise ValueError("JSON payload is too large")
    if text.startswith(JSON_FENCE) and text.endswith(JSON_FENCE):
        text = text.split("\n", 1)[-1][:-3].strip()
    try:
        value = json.loads(text)
        json_text(value)
    except (ValueError, RecursionError) as exc:
        raise ValueError("Expected valid JSON") from exc
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def chat_preview(value):
    if isinstance(value, dict):
        return {
            key: chat_preview(item)
            for key, item in value.items()
            if not key.lower().endswith(("_base64", "_b64"))
        }
    if isinstance(value, list):
        return [chat_preview(item) for item in value]
    return value


async def invoke(agent_id: str, payload: dict, services: Services, *, log=logger) -> dict:
    entry = CATALOG[agent_id]
    if payload.get("action") in ("ping", "help"):
        return {"ok": True, "agent": entry.name, "result": {
            "status": "ready", "description": entry.description, "example": entry.example,
        }}
    try:
        result = await asyncio.wait_for(load_runner(agent_id)(payload, services), timeout=90)
        json_text(result)
        return {"ok": True, "agent": entry.name, "result": result}
    except TimeoutError:
        failure = error_result("timeout", "The agent exceeded its execution deadline")
    except PeerError as exc:
        failure = error_result("peer_error", str(exc))
    except (ValueError, RecursionError) as exc:
        failure = error_result("invalid_request", str(exc)[:350])
    except Exception as exc:
        log.error(f"{entry.name} failed ({type(exc).__name__}): {exc}")
        failure = error_result("execution_error", "The agent could not complete the request")
    return {"agent": entry.name, **failure}


def receive_payload(agent_id: str, text: str, recipient_address: str | None = None) -> dict:
    text = text.strip()
    # ASI:One can use the agent's address or its AgentMesh handle as a leading mention.
    parts = text.split(maxsplit=1)
    recipients = (recipient_address, f"agentmesh-{agent_id}")
    if len(parts) == 2 and parts[0].removeprefix("@") in recipients:
        text = parts[1]
    if text.startswith(("{", "[", JSON_FENCE)):
        return load_object(text)
    if text.lower() in ("ping", "help", "hello", "hi"):
        return {"action": "ping"}
    entry = CATALOG[agent_id]
    if entry.text_key:
        return {entry.text_key: text}
    raise ValueError(f"Send a JSON request. Example: {json_text(entry.example)}")


def _metadata(message: ChatMessage, key: str) -> str | None:
    for block in message.content:
        if isinstance(block, MetadataContent) and key in block.metadata:
            return block.metadata[key]
    return None


def attach_protocol(agent: Agent, agent_id: str, *, publish_manifest: bool = True):
    protocol = Protocol(spec=chat_protocol_spec)
    # A fresh local uAgents context gives each outgoing call a separate signed session.
    new_context = getattr(agent, "_build_context", None)
    pending: dict[tuple[UUID, str], asyncio.Future] = {}
    jobs: set[asyncio.Task] = set()

    async def call_peer(ctx: Context, target: str, payload: dict | str, timeout: float, hops: int):
        if not is_valid_address(target) or not target.startswith("agent1"):
            raise PeerError("A valid Fetch.ai agent address is required")
        if target == ctx.agent.address or hops >= MAX_HOPS:
            raise PeerError("The requested peer would exceed the workflow hop limit")
        if not math.isfinite(timeout) or not 0 < timeout <= 30:
            raise PeerError("Peer timeout must be greater than zero and at most 30 seconds")
        text = payload if isinstance(payload, str) else json_text(payload)
        if len(text.encode()) > MAX_PAYLOAD:
            raise PeerError("The peer request exceeds the ACP payload limit")
        sender = new_context() if new_context else ctx
        route = (sender.session, target)
        if route in pending:
            raise PeerError("Another call to this peer is active in the same session")
        response = asyncio.get_running_loop().create_future()
        pending[route] = response
        packet = ChatMessage(content=[
            StartSessionContent(), TextContent(text),
            MetadataContent({"agentmesh_hops": str(hops + 1)}),
        ])
        try:
            async with asyncio.timeout(timeout):
                result = await sender.send_raw(
                    target, Model.build_schema_digest(packet), packet.model_dump_json(),
                    timeout=math.ceil(timeout), protocol_digest=protocol.digest,
                )
                if result.status not in (DeliveryStatus.SENT, DeliveryStatus.DELIVERED):
                    raise PeerError("The ACP message could not be delivered")
                return await response
        except TimeoutError as exc:
            raise PeerError("The peer did not reply before the deadline") from exc
        finally:
            pending.pop(route, None)
            response.cancel()

    async def respond(ctx: Context, sender: str, message: ChatMessage, text: str):
        hops = 0
        try:
            hops = int(_metadata(message, "agentmesh_hops") or "0")
            if not 0 <= hops <= MAX_HOPS:
                raise ValueError("The workflow exceeds the ACP hop limit")
            service = Services(lambda address, payload, timeout: call_peer(
                ctx, address, payload, timeout, hops,
            ))
            payload = receive_payload(agent_id, text, ctx.agent.address)
            result = await invoke(agent_id, payload, service, log=ctx.logger)
        except ValueError as exc:
            result = error_result("invalid_request", str(exc))
        try:
            original = json_text(result)
            limit = MAX_PAYLOAD if hops > 0 else CHAT_LIMIT
            reply = original if len(original.encode()) <= limit else json_text(chat_preview(result))
            if len(reply.encode()) > limit:
                reply = json_text(error_result("response_limit", "Narrow the request and try again"))
            await ctx.send(sender, ChatMessage(content=[
                TextContent(reply),
                MetadataContent({"agentmesh_reply_to": str(message.msg_id)}),
                EndSessionContent(),
            ]))
        except Exception as exc:
            ctx.logger.error(f"{CATALOG[agent_id].name} could not send a chat response: {exc}")

    @protocol.on_message(ChatMessage)
    async def on_chat(ctx: Context, sender: str, message: ChatMessage):
        text = message.text().strip()
        waiting = pending.get((ctx.session, sender))
        if waiting is not None and not waiting.done() and text:
            try:
                value = load_object(text)
            except ValueError:
                value = None
            waiting.set_result({"text": text, "data": value})
        await ctx.send(sender, ChatAcknowledgement(acknowledged_msg_id=message.msg_id))
        if waiting is not None or _metadata(message, "agentmesh_reply_to") or not text:
            return
        if len(jobs) >= MAX_JOBS:
            await ctx.send(sender, ChatMessage(content=[
                TextContent(json_text(error_result("busy", "Agent is busy. Retry shortly."))),
                EndSessionContent(),
            ]))
            return
        if agent_id not in ("probe", "flow"):
            await respond(ctx, sender, message, text)
            return
        task = asyncio.create_task(respond(ctx, sender, message, text))
        jobs.add(task)
        task.add_done_callback(jobs.discard)

    @protocol.on_message(ChatAcknowledgement)
    async def on_ack(_ctx: Context, _sender: str, _message: ChatAcknowledgement):
        pass

    @agent.on_event("shutdown")
    async def drain(_ctx: Context):
        for task in jobs.copy():
            task.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)

    agent.include(protocol, publish_manifest=publish_manifest)
    return protocol
