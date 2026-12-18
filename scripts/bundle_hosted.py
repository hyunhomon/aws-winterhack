"""Create a single-file Agentverse Hosted project from an AgentMesh capability."""

import argparse
import ast
import json
from pathlib import Path

from agentmesh.catalog import CATALOG


SOURCE = Path(__file__).resolve().parents[1] / "src" / "agentmesh"
HELPERS = {"search": ["public_http"], "api": ["public_http"], "pitch": ["canvas"]}
DEPENDENCIES = {
    "bridge": ["jsonschema"],
    "doc": ["pypdf", "defusedxml"],
    "canvas": ["Pillow"],
    "pitch": ["Pillow", "imageio-ffmpeg"],
}


def source_nodes(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and (
            node.level or node.module == "__future__" or (node.module or "").startswith("agentmesh.")
        ):
            continue
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            continue
        yield node


def bundle(agent_id: str, output: Path):
    item = CATALOG[agent_id]
    sources = [
        SOURCE / "services.py", SOURCE / "runtime.py",
        *(SOURCE / "agents" / f"{name}.py" for name in HELPERS.get(agent_id, [])),
        SOURCE / "agents" / f"{agent_id}.py",
    ]
    code = ["from __future__ import annotations", "from types import SimpleNamespace"]
    code.extend(ast.unparse(node) for source in sources for node in source_nodes(source))
    code.extend([
        f"CATALOG = {{{agent_id!r}: SimpleNamespace(**{vars(item)!r})}}",
        "def load_runner(agent_id):\n    return run",
        "agent = Agent()",
        f"attach_protocol(agent, {agent_id!r})",
    ])
    document = "\n\n".join(code) + "\n"
    compile(document, "agent.py", "exec")
    output.mkdir(parents=True, exist_ok=True)
    (output / "agent.py").write_text(document, encoding="utf-8")
    requirements = ["uagents", "httpx", *DEPENDENCIES.get(agent_id, [])]
    (output / "pyproject.toml").write_text(
        f"[project]\nname = {json.dumps(item.name)}\nversion = \"0.1.0\"\n"
        f"description = {json.dumps(item.description)}\n"
        f"requires-python = \">=3.12\"\ndependencies = {json.dumps(requirements)}\n",
        encoding="utf-8",
    )
    prompt = json.dumps(item.example, ensure_ascii=False)
    (output / "README.md").write_text(
        f"# {item.name}\n\n{item.description}\n\n"
        "Send a JSON object as Agent Chat Protocol text. Ask for help to see a request example.\n\n"
        "## Try it\n\n"
        f"    {prompt}\n\n"
        "See the [AgentMesh integration guide](https://github.com/hyunhomon/aws-winterhack).\n",
        encoding="utf-8",
    )
    config = output / ".avctl" / "config.toml"
    if not config.exists():
        config.parent.mkdir(exist_ok=True)
        config.write_text(
            f"[agent]\nhandle = \"agentmesh-{agent_id}\"\n"
            f"description = {json.dumps(item.description)}\n"
            f"starter_prompts = [{json.dumps(prompt)}]\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", choices=CATALOG)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    bundle(args.agent, args.output or Path(".agentmesh") / "hosted" / args.agent)
