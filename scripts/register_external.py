"""Register a running public uAgent with the official Agentverse SDK."""

import argparse
import json
import os
from urllib.parse import urlsplit

from uagents_core.config import AgentverseConfig
from uagents_core.contrib.protocols.chat import chat_protocol_spec
from uagents_core.identity import Identity
from uagents_core.utils.registration import (
    AgentverseRegistrationRequest,
    AgentverseRequestError,
    RegistrationRequestCredentials,
    register_agent,
)
from uagents import Protocol

from agentmesh.catalog import CATALOG
from agentmesh.cli import seed_for


def register(agent_id: str, endpoint: str, token: str):
    item = CATALOG[agent_id]
    seed = seed_for(agent_id)
    address = Identity.from_seed(seed, 0).address
    readme = (
        f"# {item.name}\n\n{item.description}\n\n"
        "Send a JSON object as Agent Chat Protocol text. Example:\n\n"
        f"    {json.dumps(item.example)}\n\n"
        "[AgentMesh integration guide](https://github.com/hyunhomon/aws-winterhack)"
    )
    details = AgentverseRegistrationRequest(
        name=item.name, handle=f"agentmesh-{agent_id}", endpoint=endpoint, active=True,
        protocols=[Protocol(spec=chat_protocol_spec).digest],
        description=item.description, readme=readme, track_interactions=False,
    )
    register_agent(
        details, AgentverseConfig(),
        RegistrationRequestCredentials(agent_seed_phrase=seed, agentverse_api_key=token),
    )
    return {"name": item.name, "address": address,
            "profile": f"https://agentverse.ai/agents/details/{address}/profile",
            "chat": f"https://asi1.ai/ai/{address}"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", choices=CATALOG)
    parser.add_argument("--endpoint", required=True, help="Public HTTPS /submit endpoint")
    args = parser.parse_args()
    endpoint = urlsplit(args.endpoint)
    if endpoint.scheme != "https" or not endpoint.hostname or endpoint.path != "/submit":
        parser.error("Provide a public HTTPS URL ending in /submit")
    key = os.getenv("AGENTVERSE_API_KEY")
    if not key:
        parser.error("Set AGENTVERSE_API_KEY in your deployment environment")
    try:
        print(json.dumps(register(args.agent, args.endpoint, key), indent=2))
    except AgentverseRequestError as exc:
        parser.exit(1, f"Agentverse registration failed: {exc}\n")
