from dataclasses import dataclass
from importlib import import_module


@dataclass(frozen=True)
class Entry:
    name: str
    price: int
    description: str
    example: dict
    text_key: str | None = None


CATALOG = {
    "probe": Entry("AgentProbe", 3,
        "Call an authorized Fetch.ai chat agent and measure delivery, latency, and response checks.",
        {"address": "<agent address>", "message": "Reply with ready.", "contains": "ready"}),
    "bridge": Entry("AgentBridge", 5,
        "Convert text, CSV, or JSON into structured data and validate it with JSON Schema.",
        {"format": "csv", "input": "name,score\nMesh,8"}, "input"),
    "flow": Entry("AgentFlow", 8,
        "Run a bounded sequence or parallel stages of ACP calls with retries, fallbacks, and a trace.",
        {"stages": [[{"id": "first", "address": "<agent address>", "input": {"input": "ready"}}]]}),
    "search": Entry("AgentSearch", 3,
        "Search live sources and extract text with source URLs. Full-web search uses Tavily when configured.",
        {"action": "search", "query": "Fetch.ai", "limit": 3}, "query"),
    "api": Entry("AgentAPI", 5,
        "Inspect OpenAPI JSON, assemble read-only adapters, and call public HTTPS APIs.",
        {"action": "request", "url": "https://api.github.com/repos/fetchai/uAgents"}),
    "doc": Entry("AgentDoc", 3,
        "Parse PDF, DOCX, or notes into summaries and structured sections with provenance.",
        {"text": "AgentMesh ships eight independent agents. The launch is December 18."}, "text"),
    "canvas": Entry("AgentCanvas", 5,
        "Create prompt-driven procedural graphics and edit or convert image files.",
        {"action": "generate", "prompt": "Winter launch card", "style": "aurora",
         "width": 320, "height": 180, "include_data": False}, "prompt"),
    "pitch": Entry("AgentPitch", 5,
        "Draft a pitch with timed scenes and captions, and optionally render a demo video.",
        {"product": "AgentMesh", "audience": "Winterhack builders",
         "problem": "Integrations consume demo time.",
         "features": ["Probe agents", "Validate payloads", "Orchestrate retries"],
         "duration_seconds": 20}),
}


def load_runner(agent_id: str):
    return import_module(f"agentmesh.agents.{agent_id}").run
