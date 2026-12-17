"""One look by the model at a few pictures, answered as JSON (comparing platforms and designs).

The configured model thinks before it answers, so calls get room for that, and one more try when
the answer comes back empty. Usage is added to the run's figures for its spending limit.
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging

log = logging.getLogger("testninja.vision")

# Numbered boxes are drawn in this red, on the pictures the model reads.
MARK = (220, 30, 60)


def data_url(img, quality: int = 80) -> str:
    """A PIL image as a JPEG data URL."""
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def draw_boxes(img, boxes: list[tuple[int, dict]], scale: float = 1.0):
    """Number each box ({x, y, w, h} in the picture's own pixels before `scale`) on a copy."""
    from PIL import ImageDraw
    out = img.convert("RGB").copy()
    draw = ImageDraw.Draw(out)
    for n, b in boxes:
        x0, y0 = b["x"] * scale - 2, b["y"] * scale - 2
        x1, y1 = (b["x"] + b["w"]) * scale + 2, (b["y"] + b["h"]) * scale + 2
        draw.rectangle((x0, y0, x1, y1), outline=MARK, width=3)
        label = str(n)
        top = max(0, y0 - 18)
        draw.rectangle((x0, top, x0 + 10 + 8 * len(label), top + 17), fill=MARK)
        draw.text((x0 + 4, top + 2), label, fill=(255, 255, 255))
    return out


def fit(img, height: int | None = None, width: int | None = None):
    """The picture scaled to a height (or width), never up."""
    w, h = img.size
    if height and h > height:
        return img.resize((max(1, round(w * height / h)), height))
    if width and w > width:
        return img.resize((width, max(1, round(h * width / w))))
    return img


def side_by_side(left, right, gap: int = 36):
    """Two pictures next to each other on white, tops aligned."""
    from PIL import Image
    h = max(left.height, right.height)
    out = Image.new("RGB", (left.width + gap + right.width, h), (255, 255, 255))
    out.paste(left.convert("RGB"), (0, 0))
    out.paste(right.convert("RGB"), (left.width + gap, 0))
    return out


async def ask_json(prompt: str, images: list[str], usage: dict, *, max_tokens: int = 10000,
                   timeout: float = 150) -> dict | None:
    """The model's JSON answer about the pictures, or None when it gave none. The model is
    asked to think briefly: comparing two pictures needs looking, not long reasoning, and a long
    think can use up the answer's room."""
    import litellm
    from .agent import litellm_model, model_prices
    model, extra = litellm_model()
    if "extra_body" in extra:
        extra = {**extra, "extra_body": {**extra["extra_body"], "reasoning": {"effort": "low"}}}
    content = [{"type": "text", "text": prompt},
               *({"type": "image_url", "image_url": {"url": u}} for u in images)]
    for attempt in range(2):
        try:
            res = await asyncio.wait_for(litellm.acompletion(
                model=model, max_tokens=max_tokens, temperature=0.1,
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": content}], **extra), timeout=timeout)
        except Exception as err:  # the comparison stands without the model's words
            log.warning("vision call failed (attempt %d): %s", attempt + 1, err)
            if attempt:
                return None
            await asyncio.sleep(3)          # often a passing upstream error: try once more
            continue
        u = getattr(res, "usage", None)
        if u:
            price_in, price_out = model_prices()
            usage["tokensIn"] = usage.get("tokensIn", 0) + (u.prompt_tokens or 0)
            usage["tokensOut"] = usage.get("tokensOut", 0) + (u.completion_tokens or 0)
            usage["costUsd"] = round(usage.get("costUsd", 0)
                                     + (u.prompt_tokens or 0) / 1e6 * price_in
                                     + (u.completion_tokens or 0) / 1e6 * price_out, 4)
            usage["modelCalls"] = usage.get("modelCalls", 0) + 1
        text = (res.choices[0].message.content or "").strip()
        if not text:
            log.info("vision answer empty (finish %s), attempt %d",
                     res.choices[0].finish_reason, attempt + 1)
            continue
        try:
            return json.loads(text[text.find("{"):text.rfind("}") + 1])
        except ValueError:
            log.warning("vision answer was not JSON: %.300s", text)
            return None
    return None


def box_from(value, width: float, height: float) -> dict | None:
    """A box the model gave as fractions [x, y, w, h] (or {x, y, w, h}), in pixels."""
    try:
        if isinstance(value, dict):
            x, y, w, h = (float(value[k]) for k in ("x", "y", "w", "h"))
        else:
            x, y, w, h = (float(v) for v in value[:4])
    except (TypeError, ValueError, KeyError, IndexError):
        return None
    if max(x, y, w, h) > 1.5:            # given in pixels after all
        return {"x": x, "y": y, "w": w, "h": h}
    if w <= 0 or h <= 0:
        return None
    return {"x": x * width, "y": y * height, "w": w * width, "h": h * height}
