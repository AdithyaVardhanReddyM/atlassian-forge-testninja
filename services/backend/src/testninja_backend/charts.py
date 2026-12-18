"""Small chart pictures for Rovo chat answers.

Rovo shows Markdown images, so an answer about pass rates or failure causes can carry a chart:
the backend draws a PNG with Pillow and serves it behind a short-lived signed link
(/chart/<name>.png?e=&k=). The data is in the link's signed payload, not a database, so the
picture is exactly what the answer said and nothing else can be read through it.

Colours follow the panel's: green for passed, red for failed, ninja orange for one series.
"""

from __future__ import annotations

import base64
import hmac
import io
import json
import time
import zlib

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

router = APIRouter()

# The panel's own result colours (styles.css --tn-success, --tn-danger), so a chart in Rovo
# reads like the quality report; single series use ninja orange.
ORANGE, GREEN, RED, INK, MUTED, LINE = "#C4420A", "#3F9B74", "#D94B62", "#1E1F21", "#6D6E6F", \
    "#EDEAE9"
W, H = 560, 340
HOURS = 24


def _sign(text: str) -> str:
    from .sharing import _sign as sign
    return sign(f"chart:{text}")


def chart_url(kind: str, data: dict, hours: int = HOURS) -> str:
    """A link to a chart picture: kind "bars" (labels, values, unit) or "stack" (labels,
    passed, failed)."""
    from .previews import public_url
    payload = base64.urlsafe_b64encode(zlib.compress(json.dumps(
        {"k": kind, **data}, separators=(",", ":")).encode())).decode().rstrip("=")
    until = int(time.time()) + hours * 3600
    return f"{public_url()}/chart/{kind}.png?d={payload}&e={until}&k={_sign(f'{payload}.{until}')}"


@router.get("/chart/{name}")
async def chart(name: str, d: str, e: int, k: str) -> Response:
    if e < time.time() or not hmac.compare_digest(k, _sign(f"{d}.{e}")) or len(d) > 6000:
        raise HTTPException(404)
    try:
        data = json.loads(zlib.decompress(base64.urlsafe_b64decode(d + "=" * (-len(d) % 4))))
    except Exception as err:  # noqa: BLE001
        raise HTTPException(404) from err
    png = draw(data)
    return Response(png, media_type="image/png", headers={"Cache-Control": "public, max-age=3600"})


def _font(size: int):
    from PIL import ImageFont
    for name in ("Inter.ttf", "DejaVuSans.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def draw(data: dict) -> bytes:
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W * 2, H * 2), "white")          # drawn at 2x for sharp text
    g = ImageDraw.Draw(img)
    s = 2
    title, small = _font(17 * s), _font(13 * s)
    g.text((20 * s, 16 * s), str(data.get("title") or "")[:80], fill=INK, font=title)
    labels = [str(x)[:14] for x in data.get("labels") or []][:31]
    left, right, top, bottom = 52 * s, (W - 20) * s, 74 * s, (H - 40) * s
    kind = data.get("k")
    if kind == "stack":
        a = [max(0, int(v or 0)) for v in data.get("passed") or []][:len(labels)]
        b = [max(0, int(v or 0)) for v in data.get("failed") or []][:len(labels)]
        totals = [x + y for x, y in zip(a, b, strict=False)]
        step = max(1, -(-max(totals or [1]) // 4))       # whole numbers on the axis
        top_value = step * 4
        unit = ""
    else:
        a = [max(0.0, float(v or 0)) for v in data.get("values") or []][:len(labels)]
        b = []
        unit = str(data.get("unit") or "")
        top_value = 100.0 if unit == "%" else (max(a or [1]) or 1)
    # Grid: four lines with their values.
    for i in range(5):
        y = bottom - (bottom - top) * i / 4
        g.line([(left, y), (right, y)], fill=LINE, width=s)
        v = top_value * i / 4
        g.text((14 * s, y - 7 * s), f"{v:g}{unit}" if v == int(v) else f"{v:.1f}{unit}",
               fill=MUTED, font=small)
    n = max(1, len(labels))
    slot = (right - left) / n
    bar = max(4 * s, min(28 * s, slot * 0.6))
    for i, label in enumerate(labels):
        x = left + slot * i + (slot - bar) / 2
        top_only = (True, True, False, False)
        if kind == "stack":
            h_ok = (bottom - top) * (a[i] / top_value) if i < len(a) else 0
            h_bad = (bottom - top) * (b[i] / top_value) if i < len(b) else 0
            if h_ok:
                g.rounded_rectangle([x, bottom - h_ok, x + bar, bottom], radius=3 * s,
                                    fill=GREEN, corners=(not h_bad, not h_bad, False, False))
            if h_bad:
                g.rounded_rectangle([x, bottom - h_ok - h_bad, x + bar, bottom - h_ok - s],
                                    radius=3 * s, fill=RED, corners=top_only)
        else:
            v = a[i] if i < len(a) else 0
            h = (bottom - top) * (v / top_value)
            if h:
                g.rounded_rectangle([x, bottom - h, x + bar, bottom], radius=3 * s,
                                    fill=ORANGE, corners=top_only)
        if n <= 10 or i % -(-n // 7) == 0:
            tw = g.textlength(label, font=small)
            g.text((x + bar / 2 - tw / 2, bottom + 8 * s), label, fill=MUTED, font=small)
    if kind == "stack":
        # The legend under the title, so a long title never runs into it.
        y = 40 * s
        g.rounded_rectangle([20 * s, y + 3 * s, 30 * s, y + 13 * s], radius=2 * s, fill=GREEN)
        g.text((36 * s, y), "Passed", fill=MUTED, font=small)
        g.rounded_rectangle([100 * s, y + 3 * s, 110 * s, y + 13 * s], radius=2 * s, fill=RED)
        g.text((116 * s, y), "Failed or not verified", fill=MUTED, font=small)
    out = io.BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()
