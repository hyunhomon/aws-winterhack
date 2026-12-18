import asyncio
import json
from uuid import uuid4

import pytest
from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement, ChatMessage, StartSessionContent, TextContent, chat_protocol_spec,
)

from agentmesh.agents import bridge, flow, probe
from agentmesh.cli import make_agent
from agentmesh.services import PeerError, Services


async def test_bridge_validates_structured_data_and_refuses_remote_schemas():
    payload = {
        "input": "product,score\nMesh,8",
        "format": "csv",
        "schema": {"type": "array", "items": {"type": "object", "properties": {
            "score": {"type": "integer"},
        }}},
    }
    result = await bridge.run(payload, Services())
    assert result["data"] == [{"product": "Mesh", "score": "8"}]
    assert result["validation"]["valid"] is False
    assert result["validation"]["errors"][0]["path"] == [0, "score"]
    with pytest.raises(ValueError, match="Unsupported"):
        await bridge.run({"input": {}, "schema": {"$ref": "https://example.org/a"}}, Services())


async def test_probe_reports_reply_and_failure():
    async def reply(_target, _payload, _timeout):
        return {"text": "Status: READY", "data": None}

    async def unreachable(_target, _payload, _timeout):
        raise PeerError("Timed out")

    request = {"address": "test-target", "contains": "ready"}
    assert (await probe.run(request, Services(reply)))["status"] == "passed"
    assert (await probe.run(request, Services(unreachable)))["status"] == "unreachable"


async def test_flow_retries_then_uses_fallback_and_forwards_prior_output():
    calls = []

    async def fake(target, payload, _timeout):
        calls.append((target, payload))
        if target == "unreachable":
            raise PeerError("Timed out")
        return {"text": "done", "data": {"value": payload["input"]}}

    result = await flow.run({"stages": [
        [{"id": "discover", "address": "unreachable", "fallback": "backup",
          "input": {"input": "ready"}, "retries": 1}],
        [{"id": "consume", "address": "consumer",
          "input": {"input": {"$from": "discover", "$path": ["value"]}}}],
    ]}, Services(fake))
    assert result["status"] == "passed"
    assert calls == [("unreachable", {"input": "ready"}), ("unreachable", {"input": "ready"}),
                     ("backup", {"input": "ready"}), ("consumer", {"input": "ready"})]
    assert [attempt["status"] for attempt in result["steps"]["discover"]["attempts"]] == [
        "failed", "failed", "passed",
    ]


async def test_real_acp_parallel_exchange_between_independent_identities(monkeypatch):
    monkeypatch.setenv("AGENTMESH_SEED", uuid4().hex)
    bridge_agent = make_agent("bridge", 8001)
    flow_agent = make_agent("flow", 8002)
    buyer = Agent(seed=uuid4().hex, enable_agent_inspector=False, publish_agent_details=False)
    received = asyncio.get_running_loop().create_future()
    chat = Protocol(spec=chat_protocol_spec)

    @chat.on_message(ChatMessage)
    async def reply(ctx: Context, sender: str, message: ChatMessage):
        await ctx.send(sender, ChatAcknowledgement(acknowledged_msg_id=message.msg_id))
        if message.text() and not received.done():
            received.set_result(json.loads(message.text()))

    @chat.on_message(ChatAcknowledgement)
    async def ack(_ctx: Context, _sender: str, _message: ChatAcknowledgement):
        pass

    buyer.include(chat)
    tasks_before = asyncio.all_tasks()
    for agent in (buyer, bridge_agent, flow_agent):
        agent.setup()
    try:
        steps = [{"id": name, "address": bridge_agent.address, "input": {"input": {"name": name}}}
                 for name in ("first", "second")]
        packet = ChatMessage(content=[
            StartSessionContent(), TextContent(json.dumps({"stages": [steps]})),
        ])
        await buyer._build_context().send(flow_agent.address, packet)
        answer = await asyncio.wait_for(received, timeout=4)
        trace = answer["result"]["steps"]
        assert answer["result"]["status"] == "passed"
        assert trace["first"]["output"]["result"]["data"] == {"name": "first"}
        assert trace["second"]["output"]["result"]["data"] == {"name": "second"}
    finally:
        tasks = asyncio.all_tasks() - tasks_before
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
