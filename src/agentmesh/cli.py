import argparse
import asyncio
import hashlib
import hmac
import json
import os
import secrets
import sys
from pathlib import Path

from uagents import Agent, Bureau
from uagents_core.identity import Identity

from agentmesh.catalog import CATALOG
from agentmesh.runtime import MAX_PAYLOAD, attach_protocol, invoke, load_object
from agentmesh.services import Services


def seed_for(agent_id: str) -> str:
    master = os.getenv("AGENTMESH_SEED")
    if not master:
        file = Path(".agentmesh") / "seed"
        file.parent.mkdir(exist_ok=True)
        try:
            with file.open("x", encoding="utf-8") as stream:
                stream.write(secrets.token_urlsafe(48))
        except FileExistsError:
            pass
        master = file.read_text(encoding="utf-8").strip()
        if not master:
            raise ValueError("Local identity seed file is empty")
    return hmac.new(master.encode(), agent_id.encode(), hashlib.sha256).hexdigest()


def make_agent(agent_id: str, port: int, endpoint: str | None = None, mailbox: bool = False,
               *, publish_manifest: bool = False) -> Agent:
    item = CATALOG[agent_id]
    agent = Agent(
        name=item.name, seed=seed_for(agent_id), port=port,
        endpoint=endpoint, mailbox=mailbox, description=item.description,
        publish_agent_details=bool(endpoint or mailbox),
        enable_agent_inspector=mailbox, handle_messages_concurrently=True,
    )
    attach_protocol(agent, agent_id, publish_manifest=publish_manifest)
    return agent


def _parser():
    parser = argparse.ArgumentParser(description="Run or inspect AgentMesh agents")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    address = commands.add_parser("address")
    address.add_argument("agent", choices=CATALOG)
    execute = commands.add_parser("exec")
    execute.add_argument("agent", choices=CATALOG)
    execute.add_argument("payload", nargs="?", help="JSON object, or read it from stdin")
    run = commands.add_parser("run")
    run.add_argument("agents", nargs="+", choices=[*CATALOG, "all"])
    run.add_argument("--port", type=int, default=8000)
    route = run.add_mutually_exclusive_group()
    route.add_argument("--endpoint", help="Public URL to the uAgents /submit route")
    route.add_argument("--mailbox", action="store_true", help="Connect an existing Agentverse mailbox")
    return parser


def main() -> int:
    parser = _parser()
    args = parser.parse_args()
    if args.command == "list":
        for key, item in CATALOG.items():
            print(f"{key:7} {item.name:12} {item.price}C  {item.description}")
    elif args.command == "address":
        print(Identity.from_seed(seed_for(args.agent), 0).address)
    elif args.command == "exec":
        try:
            payload = load_object(args.payload or sys.stdin.read(MAX_PAYLOAD + 1))
        except ValueError as exc:
            parser.error(str(exc))
        result = asyncio.run(invoke(args.agent, payload, Services()))
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0 if result["ok"] else 1
    elif len(args.agents) > 1 or args.agents == ["all"]:
        if args.mailbox:
            parser.error("Run mailbox identities in separate processes")
        if "all" in args.agents and args.agents != ["all"]:
            parser.error("Use either all or a list of individual agents")
        keys = list(CATALOG) if args.agents == ["all"] else list(dict.fromkeys(args.agents))
        agents = [
            make_agent(key, args.port, args.endpoint, publish_manifest=bool(args.endpoint))
            for key in keys
        ]
        bureau = Bureau(port=args.port, endpoint=args.endpoint)
        for agent in agents:
            bureau.add(agent)
        bureau.run()
    else:
        make_agent(args.agents[0], args.port, args.endpoint, args.mailbox,
                   publish_manifest=bool(args.endpoint or args.mailbox)).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
