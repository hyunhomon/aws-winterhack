"""Check a live ACP agent from a temporary signed uAgents identity."""

import argparse
import asyncio
import json

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement, ChatMessage, StartSessionContent, TextContent, chat_protocol_spec,
)
from uagents_core.identity import is_valid_address
from uagents_core.types import DeliveryStatus

from agentmesh.cli import seed_for
from agentmesh.runtime import load_object


async def verify_many(requests, endpoint, port, seconds):
    seed = seed_for("smoke")
    agent = Agent(
        name="AgentMeshSmoke", seed=seed, port=port, endpoint=endpoint,
        enable_agent_inspector=False, publish_agent_details=False,
    )
    protocol = Protocol(spec=chat_protocol_spec)
    loop = asyncio.get_running_loop()
    answers = {address: loop.create_future() for address in requests}

    @protocol.on_message(ChatMessage)
    async def receive(ctx: Context, sender: str, message: ChatMessage):
        await ctx.send(sender, ChatAcknowledgement(acknowledged_msg_id=message.msg_id))
        answer = answers.get(sender)
        if answer is not None and message.text() and not answer.done():
            try:
                answer.set_result(load_object(message.text()))
            except ValueError as exc:
                answer.set_exception(exc)

    @protocol.on_message(ChatAcknowledgement)
    async def acknowledge(_ctx: Context, _sender: str, _message: ChatAcknowledgement):
        pass

    async def send(ctx, address, prompt):
        answer = answers[address]
        packet = ChatMessage(content=[StartSessionContent(), TextContent(prompt)])
        try:
            status = await ctx.send(address, packet)
            if status.status not in (DeliveryStatus.SENT, DeliveryStatus.DELIVERED):
                raise RuntimeError(f"ACP delivery failed: {status.detail}")
        except Exception as exc:
            if not answer.done():
                answer.set_exception(exc)

    @agent.on_event("startup")
    async def start(ctx: Context):
        # Almanac registration and the server start on separate tasks from this callback.
        await asyncio.sleep(5)
        await asyncio.gather(*(send(ctx, address, prompt) for address, prompt in requests.items()))

    agent.include(protocol, publish_manifest=True)
    agent.setup()
    server = asyncio.create_task(agent.start_server())
    try:
        _, pending = await asyncio.wait(answers.values(), timeout=seconds)
        for waiter in pending:
            waiter.set_exception(TimeoutError("No ACP reply arrived before the deadline"))
        return dict(zip(answers, await asyncio.gather(*answers.values(), return_exceptions=True)))
    finally:
        await agent._shutdown([server])


async def verify(address, endpoint, port, prompt, seconds):
    result = (await verify_many({address: prompt}, endpoint, port, seconds))[address]
    if isinstance(result, Exception):
        raise result
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("address")
    parser.add_argument("--endpoint", required=True, help="Public URL of this test client's /submit")
    parser.add_argument("--port", type=int, default=8015)
    parser.add_argument("--prompt", default='{"action":"ping"}')
    parser.add_argument("--seconds", type=int, default=40)
    args = parser.parse_args()
    if not args.address.startswith("agent1") or not is_valid_address(args.address):
        parser.error("A Fetch.ai agent address is required")
    result = asyncio.run(verify(args.address, args.endpoint, args.port, args.prompt, args.seconds))
    print(json.dumps(result, indent=2, ensure_ascii=True))
    raise SystemExit(0 if result.get("ok") else 1)
