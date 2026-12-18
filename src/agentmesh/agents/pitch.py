"""Draft demo scripts, timed storyboards, caption files, and MP4 videos."""

import asyncio
import base64
import hashlib
import subprocess
import tempfile
from pathlib import Path

from PIL import ImageDraw, ImageFont

from .canvas import _generate, _text, _wrap

_MAX_VIDEO_BYTES = 524_288


def _sentence(text):
    if text.endswith((".", "?", "!")):
        return text
    return text + "."


def _timecode(seconds):
    hours, rem = divmod(seconds, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},000"


def _storyboard(product, audience, problem, features, call_to_action, duration):
    opening = f"{_sentence(problem)} Meet {product}." if problem else f"Meet {product}, built for {audience}."
    slides = [
        ("Hook", f"Introduce {product} to {audience}.", opening),
        *(
            (f"Demo {index}", f"Show {feature[0].lower() + feature[1:]} in action.", _sentence(feature))
            for index, feature in enumerate(features, 1)
        ),
        ("Call to action", "Close on the next step for the audience.", _sentence(call_to_action)),
    ]
    weights = [len(narration.split()) for _, _, narration in slides]
    if sum(weights) > duration * 3:
        raise ValueError("narration exceeds 180 words per minute; shorten the brief or increase duration")
    extra_seconds = duration - 2 * len(slides)
    durations = [2 + extra_seconds * weight // sum(weights) for weight in weights]
    for index in range(duration - sum(durations)):
        durations[index] += 1
    result = []
    start = 0
    for index, ((title, visual, narration), seconds) in enumerate(zip(slides, durations), 1):
        end = start + seconds
        result.append({
            "scene": index,
            "title": title,
            "visual": visual,
            "narration": narration,
            "start_seconds": start,
            "end_seconds": end,
        })
        start = end
    return result


def _video(product, storyboard, include_data):
    try:
        from imageio_ffmpeg import get_ffmpeg_exe

        ffmpeg = get_ffmpeg_exe()
    except (ImportError, RuntimeError) as exc:
        raise ValueError("MP4 rendering requires imageio-ffmpeg and an available FFmpeg executable") from exc
    with tempfile.TemporaryDirectory(prefix="agentpitch-") as tmp:
        directory = Path(tmp)
        inputs = []
        for scene in storyboard:
            img = _generate({
                "prompt": product,
                "title": product if scene["scene"] == 1 else scene["title"],
                "subtitle": scene["visual"],
                "width": 640,
                "height": 360,
            })
            draw = ImageDraw.Draw(img)
            font = ImageFont.load_default(19)
            draw.rectangle((0, 257, 640, 360), fill="#080D1C")
            lines = _wrap(draw, scene["narration"], font, 560, 3)
            draw.multiline_text((40, 269), "\n".join(lines), font=font, fill="#F2F7FF", spacing=3)
            draw.rectangle((0, 355, 640 * scene["scene"] // len(storyboard), 359), fill="#66EAD5")
            name = f"scene-{scene['scene']}.png"
            img.save(directory / name)
            seconds = scene["end_seconds"] - scene["start_seconds"]
            inputs.extend([f"file '{name}'", f"duration {seconds}"])
        inputs.append(f"file '{name}'")
        (directory / "slides.txt").write_text("\n".join(inputs) + "\n", encoding="ascii")
        try:
            subprocess.run(
                [
                    ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "1",
                    "-i", "slides.txt", "-t", str(storyboard[-1]["end_seconds"]), "-r", "12",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "28", "-movflags", "+faststart",
                    "agentpitch.mp4",
                ],
                cwd=directory,
                check=True,
                capture_output=True,
                timeout=25,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("video render timed out; try a shorter duration") from exc
        except (OSError, subprocess.CalledProcessError) as exc:
            raise ValueError("FFmpeg could not render the captioned MP4") from exc
        output = directory / "agentpitch.mp4"
        if output.stat().st_size > _MAX_VIDEO_BYTES:
            raise ValueError("rendered MP4 exceeds 512 KiB; try a shorter duration")
        data = output.read_bytes()
    result = {
        "filename": "agentpitch.mp4",
        "media_type": "video/mp4",
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "width": 640,
        "height": 360,
        "duration_seconds": storyboard[-1]["end_seconds"],
    }
    if include_data:
        result["data_base64"] = base64.b64encode(data).decode("ascii")
    return result


async def run(payload: dict, services) -> dict:
    product = _text(payload.get("product", ""), "product", 70, required=True)
    audience = _text(payload.get("audience", "hackathon builders"), "audience", 80, required=True)
    problem = _text(payload.get("problem", ""), "problem", 120)
    features = payload.get("features")
    if not isinstance(features, list) or not 1 <= len(features) <= 4:
        raise ValueError("features must be a list of one to four short demo beats")
    features = [_text(feature, "feature", 75, required=True) for feature in features]
    call_to_action = _text(
        payload.get("call_to_action", f"Try {product} in your workflow"),
        "call_to_action",
        100,
        required=True,
    )
    duration = payload.get("duration_seconds", 30)
    if type(duration) is not int or not 15 <= duration <= 60:
        raise ValueError("duration_seconds must be an integer from 15 to 60")
    render_video = payload.get("render_video", False)
    include_data = payload.get("include_data", True)
    if type(render_video) is not bool or type(include_data) is not bool:
        raise ValueError("render_video and include_data must be true or false")
    storyboard = _storyboard(product, audience, problem, features, call_to_action, duration)
    captions = [
        f"{scene['scene']}\n"
        f"{_timecode(scene['start_seconds'])} --> {_timecode(scene['end_seconds'])}\n"
        f"{scene['narration']}"
        for scene in storyboard
    ]
    result = {
        "product": product,
        "duration_seconds": duration,
        "script": " ".join(scene["narration"] for scene in storyboard),
        "storyboard": storyboard,
        "captions_srt": "\n\n".join(captions) + "\n",
    }
    if render_video:
        result["video"] = await asyncio.to_thread(_video, product, storyboard, include_data)
    return result
