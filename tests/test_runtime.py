from pathlib import Path

import pytest
from uagents import Agent

from agentmesh.catalog import CATALOG
from agentmesh.runtime import attach_protocol, invoke, load_object, receive_payload
from agentmesh.services import Services


@pytest.mark.parametrize("text", ["null", "[1]", '{"x":NaN}', "{broken"])
def test_load_requires_finite_json_object(text):
    with pytest.raises(ValueError):
        load_object(text)


def test_accepts_fenced_chat_and_plain_text():
    fence = chr(96) * 3
    assert load_object(f'{fence}json\n{{"action":"ping"}}\n{fence}') == {"action": "ping"}
    assert receive_payload("doc", "Minutes") == {"text": "Minutes"}


@pytest.mark.parametrize("prefix", ["", "@"])
def test_accepts_asi_recipient_prefix(prefix):
    recipient = "agent1qf0mstl0dm43qesegkvcw8nl4mlahftmcmn88y2w5896upgddlxmjerxnee"
    body = '{"format":"csv","input":"name,score\\nMesh,8"}'
    assert receive_payload("bridge", f"{prefix}{recipient} {body}", recipient) == {
        "format": "csv", "input": "name,score\nMesh,8",
    }
    assert receive_payload("doc", f"{prefix}{recipient} Minutes", recipient) == {"text": "Minutes"}
    assert receive_payload("doc", "@someone Minutes", recipient) == {"text": "@someone Minutes"}


@pytest.mark.parametrize("handle", ["agentmesh-bridge", "@agentmesh-bridge"])
@pytest.mark.parametrize("format_name", ["csv", "json"])
def test_accepts_asi_handle_only_for_the_target_agent(handle, format_name):
    body = f'{{"format":"{format_name}","input":"Mesh"}}'
    assert receive_payload("bridge", f"{handle} {body}") == {
        "format": format_name, "input": "Mesh",
    }
    other = f"@agentmesh-flow {body}"
    assert receive_payload("bridge", other) == {"input": other}


async def test_all_agents_report_identity_and_usage_without_network(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    from agentmesh.cli import seed_for
    from uagents_core.identity import Identity

    assert len({Identity.from_seed(seed_for(key), 0).address for key in CATALOG}) == len(CATALOG)
    assert seed_for("probe") == seed_for("probe")
    for key, item in CATALOG.items():
        assert (await invoke(key, {"action": "ping"}, Services()))["agent"] == item.name
    agent = Agent(seed=seed_for("probe"), enable_agent_inspector=False)
    assert attach_protocol(agent, "probe", publish_manifest=False).digest in agent.protocols
