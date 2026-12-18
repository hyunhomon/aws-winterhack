"""Generate branded graphics and transform user-supplied images."""

import asyncio
import base64
import binascii
import hashlib
import io

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

_FORMATS = {"png": ("PNG", "image/png"), "jpeg": ("JPEG", "image/jpeg"),
            "webp": ("WEBP", "image/webp")}
_STYLES = {
    "aurora": ("#0D1730", "#1E3561", "#66EAD5", "#F2F7FF"),
    "ember": ("#261626", "#552932", "#FFBA8B", "#FFF2E8"),
    "paper": ("#182A28", "#34483F", "#DCEDA5", "#FFFCED"),
}
_MAX_INPUT_BYTES = 1_048_576
_MAX_OUTPUT_BYTES = 524_288


def _text(value, field, maximum, *, required=False):
    if not isinstance(value, str) or len(value) > maximum:
        raise ValueError(f"{field} must be text up to {maximum} characters")
    value = " ".join(value.split())
    if required and not value:
        raise ValueError(f"{field} is required")
    return value


def _dimension(value, field, minimum=1):
    if type(value) is not int or not minimum <= value <= 1024:
        raise ValueError(f"{field} must be an integer from {minimum} to 1024")
    return value


def _wrap(draw, text, font, pixels, rows):
    lines = []
    while text and len(lines) < rows:
        end = len(text)
        while end and draw.textlength(text[:end], font=font) > pixels:
            end -= 1
        if not end:
            break
        if end < len(text) and " " in text[:end]:
            end = text.rfind(" ", 0, end + 1)
        lines.append(text[:end])
        text = text[end:].lstrip()
    if text and lines:
        while draw.textlength(lines[-1] + "…", font=font) > pixels:
            lines[-1] = lines[-1][:-1]
        lines[-1] += "…"
    return lines


def _generate(payload):
    prompt = _text(payload.get("prompt", ""), "prompt", 300, required=True)
    title = _text(payload.get("title", prompt), "title", 300, required=True)
    subtitle = _text(payload.get("subtitle", ""), "subtitle", 200)
    style = _text(payload.get("style", "aurora"), "style", 20)
    if style not in _STYLES:
        raise ValueError("style must be aurora, ember, or paper")
    width = _dimension(payload.get("width", 640), "width", 160)
    height = _dimension(payload.get("height", 360), "height", 120)
    base, surface, accent, foreground = _STYLES[style]
    img = Image.new("RGB", (width, height), base)
    draw = ImageDraw.Draw(img)
    padding = max(10, min(width, height) // 10)
    digest = hashlib.sha256(prompt.encode("utf-8")).digest()
    offset = digest[0] * height // 512
    draw.polygon(
        [(width * 5 // 8, 0), (width, 0), (width, height),
         (width * 4 // 5, height), (width // 2, offset)],
        fill=surface,
    )
    draw.line((padding, padding, padding * 4, padding), fill=accent, width=3)
    font_size = min(66, max(14, min(width // 15, height // 6)))
    title_font = ImageFont.load_default(size=font_size)
    subtitle_font = ImageFont.load_default(size=max(10, round(font_size * 0.48)))
    y = padding * 2
    for line in _wrap(draw, title, title_font, width - padding * 2, 3):
        draw.text((padding, y), line, fill=foreground, font=title_font)
        y += round(font_size * 1.15)
    y += padding // 2
    for line in _wrap(draw, subtitle, subtitle_font, width - padding * 2, 2):
        if y + subtitle_font.size > height - padding // 2:
            break
        draw.text((padding, y), line, fill=accent, font=subtitle_font)
        y += round(subtitle_font.size * 1.25)
    return img


def _load_image(encoded):
    if not isinstance(encoded, str) or len(encoded) > 4 * ((_MAX_INPUT_BYTES + 2) // 3):
        raise ValueError("image_base64 must encode at most 1 MiB of image data")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("image_base64 must be valid standard base64") from exc
    if len(raw) > _MAX_INPUT_BYTES:
        raise ValueError("image_base64 must encode at most 1 MiB of image data")
    try:
        with Image.open(io.BytesIO(raw), formats=[name for name, _ in _FORMATS.values()]) as source:
            if source.width > 2048 or source.height > 2048:
                raise ValueError("source image dimensions must be at most 2048 × 2048")
            if getattr(source, "n_frames", 1) != 1:
                raise ValueError("source image must be a single frame")
            return ImageOps.exif_transpose(source).convert("RGBA")
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError) as exc:
        raise ValueError("image_base64 must encode a valid PNG, JPEG, or WebP image") from exc


def _transform(img, payload):
    if "crop" in payload:
        crop = payload["crop"]
        if not isinstance(crop, list) or len(crop) != 4 or any(type(x) is not int for x in crop):
            raise ValueError("crop must be [left, top, right, bottom] in pixels")
        left, top, right, bottom = crop
        if not (0 <= left < right <= img.width and 0 <= top < bottom <= img.height):
            raise ValueError("crop must be inside the source image and have nonzero area")
        img = img.crop(tuple(crop))
    rotation = payload.get("rotate", 0)
    if type(rotation) not in (int, float) or not -360 <= rotation <= 360:
        raise ValueError("rotate must be a finite angle between -360 and 360 degrees")
    if rotation:
        img = img.rotate(rotation, expand=True, resample=Image.Resampling.BICUBIC)
    if "width" in payload or "height" in payload:
        width = _dimension(payload["width"], "width") if "width" in payload else None
        height = _dimension(payload["height"], "height") if "height" in payload else None
        if width is None:
            width = _dimension(max(1, round(height * img.width / img.height)), "width")
        if height is None:
            height = _dimension(max(1, round(width * img.height / img.width)), "height")
        img = img.resize((width, height), Image.Resampling.LANCZOS)
    grayscale = payload.get("grayscale", False)
    if type(grayscale) is not bool:
        raise ValueError("grayscale must be true or false")
    if grayscale:
        alpha = img.getchannel("A")
        img = ImageOps.grayscale(img).convert("RGBA")
        img.putalpha(alpha)
    overlay = _text(payload.get("overlay", ""), "overlay", 120)
    if overlay:
        draw = ImageDraw.Draw(img)
        size = max(10, min(img.width, img.height) // 12)
        font = ImageFont.load_default(size)
        lines = _wrap(draw, overlay, font, max(1, img.width - size), 3)
        draw.multiline_text((size // 2, size // 2), "\n".join(lines), font=font,
                            fill="white", stroke_width=1, stroke_fill="black")
    return img


def _image_artifact(img, format_name, include_data):
    if not isinstance(format_name, str):
        raise ValueError("format must be png, jpeg, or webp")
    format_name = format_name.lower()
    if format_name == "jpg":
        format_name = "jpeg"
    if format_name not in _FORMATS:
        raise ValueError("format must be png, jpeg, or webp")
    if max(img.size) > 2048:
        raise ValueError("result dimensions exceed 2048 pixels; provide width or height to resize")
    if format_name == "jpeg" and img.mode == "RGBA":
        rgb = Image.new("RGB", img.size, "white")
        rgb.paste(img, mask=img.getchannel("A"))
        img = rgb
    format_label, media_type = _FORMATS[format_name]
    buffer = io.BytesIO()
    img.save(buffer, format=format_label)
    data = buffer.getvalue()
    if len(data) > _MAX_OUTPUT_BYTES:
        raise ValueError("encoded result exceeds 512 KiB; use a smaller size or JPEG/WebP")
    result = {
        "filename": f"agentcanvas.{format_name}",
        "media_type": media_type,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "width": img.width,
        "height": img.height,
    }
    if include_data:
        result["data_base64"] = base64.b64encode(data).decode("ascii")
    return result


def _run(payload):
    action = payload.get("action", "generate")
    include_data = payload.get("include_data", True)
    if type(include_data) is not bool:
        raise ValueError("include_data must be true or false")
    if action == "generate":
        img = _generate(payload)
    elif action == "edit":
        img = _transform(_load_image(payload.get("image_base64")), payload)
    elif action == "convert":
        img = _load_image(payload.get("image_base64"))
        if "format" not in payload:
            raise ValueError("format is required for conversion")
    else:
        raise ValueError("action must be generate, edit, or convert")
    return {"action": action, "artifact": _image_artifact(img, payload.get("format", "png"), include_data)}


async def run(payload: dict, services) -> dict:
    return await asyncio.to_thread(_run, payload)
