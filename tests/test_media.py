import asyncio
import base64
import hashlib
import io

import pytest
from PIL import Image

from agentmesh.agents import canvas, pitch


def test_canvas_generates_edits_and_converts_image():
    card = asyncio.run(canvas.run({
        "action": "generate", "prompt": "AgentMesh winter launch", "subtitle": "December 18",
        "width": 320, "height": 180,
    }, None))["artifact"]
    data = base64.b64decode(card["data_base64"])
    assert card["sha256"] == hashlib.sha256(data).hexdigest()
    with Image.open(io.BytesIO(data)) as source:
        assert source.format == "PNG"
        assert source.size == (320, 180)
        assert len(source.getcolors(10000)) > 3

    edited = asyncio.run(canvas.run({
        "action": "edit", "image_base64": card["data_base64"], "crop": [0, 0, 120, 80],
        "rotate": 90, "width": 40, "grayscale": True,
    }, None))["artifact"]
    with Image.open(io.BytesIO(base64.b64decode(edited["data_base64"]))) as source:
        assert source.size == (40, 60)
        assert all(red == green == blue for _, (red, green, blue, _) in source.getcolors(source.width * source.height))

    converted = asyncio.run(canvas.run({
        "action": "convert", "image_base64": edited["data_base64"], "format": "jpeg",
    }, None))["artifact"]
    with Image.open(io.BytesIO(base64.b64decode(converted["data_base64"]))) as source:
        assert source.format == "JPEG"
        assert source.size == (40, 60)


def test_canvas_validates_corrupt_images_and_supports_metadata_only():
    with pytest.raises(ValueError, match="valid PNG"):
        asyncio.run(canvas.run({
            "action": "convert", "image_base64": "aW52YWxpZA==", "format": "webp",
        }, None))
    result = asyncio.run(canvas.run({"prompt": "AgentMesh", "include_data": False}, None))
    assert result["artifact"]["bytes"] > 0
    assert "data_base64" not in result["artifact"]


def test_pitch_produces_aligned_storyboard_captions_and_video():
    result = asyncio.run(pitch.run({
        "product": "AgentMesh", "audience": "Winterhack builders",
        "problem": "Integrations consume demo time.",
        "features": ["Probe external agent availability", "Validate structured payloads"],
        "duration_seconds": 20, "render_video": True,
    }, None))
    assert "Meet AgentMesh" in result["script"]
    assert len(result["storyboard"]) == 4
    assert "00:00:00,000 -->" in result["captions_srt"]
    assert " --> 00:00:20,000" in result["captions_srt"]
    assert result["storyboard"][-1]["end_seconds"] == 20
    for previous, current in zip(result["storyboard"], result["storyboard"][1:]):
        assert previous["end_seconds"] == current["start_seconds"]
    data = base64.b64decode(result["video"]["data_base64"])
    assert data[4:8] == b"ftyp"
    assert len(data) == result["video"]["bytes"]
    assert result["video"]["sha256"] == hashlib.sha256(data).hexdigest()


def test_pitch_requires_demo_beats():
    with pytest.raises(ValueError, match="features"):
        asyncio.run(pitch.run({"product": "AgentMesh"}, None))
