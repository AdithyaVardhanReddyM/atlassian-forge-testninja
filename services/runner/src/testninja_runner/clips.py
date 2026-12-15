"""Short animated clips of failed steps, for the pull request comment.

GitHub and Bitbucket play a GIF inline but not a video, so each failed criterion gets a GIF of
the last seconds before the tester judged it. Many apps use a fraction of a wide screen, so the
clip is cropped to where the page has content: ffmpeg's bbox filter on the inverted frames finds
everything darker than a light background. On a dark page the box is the whole frame, which
leaves the clip uncropped.
"""

from __future__ import annotations

import logging
import re

log = logging.getLogger(__name__)

CLIP_SECONDS = 14.0
MAX_BYTES = 4_000_000
WIDTH = 800
_BOX = re.compile(r"x1:(\d+) x2:(\d+) y1:(\d+) y2:(\d+)")


def window(started: float | None, judged: float | None,
           length: float | None) -> tuple[float, float] | None:
    """The part of the recording to show: up to 14 seconds ending just after the verdict."""
    if judged is None:
        return None
    end = judged + 0.8
    if length:
        end = min(end, length)
    start = max(started or 0.0, end - CLIP_SECONDS, 0.0)
    return (round(start, 1), round(end, 1)) if end - start >= 2 else None


def crop_box(bbox_log: str, width: int, height: int, pad: int = 40) -> tuple[int, int, int, int] | None:
    """(w, h, x, y) around every frame's content, or None to keep the whole frame."""
    boxes = [tuple(map(int, m)) for m in _BOX.findall(bbox_log)]
    if not boxes or not width or not height:
        return None
    x1 = max(min(b[0] for b in boxes) - pad, 0)
    x2 = min(max(b[1] for b in boxes) + pad, width)
    y1 = max(min(b[2] for b in boxes) - pad, 0)
    y2 = min(max(b[3] for b in boxes) + pad, height)
    w, h = x2 - x1, y2 - y1
    # Keep a readable minimum, centred on the content.
    min_w, min_h = min(640, width), min(360, height)
    if w < min_w:
        x1 = max(0, min(x1 - (min_w - w) // 2, width - min_w))
        w = min_w
    if h < min_h:
        y1 = max(0, min(y1, height - min_h))
        h = min_h
    if w * h > 0.85 * width * height:
        return None
    return w - w % 2, h - h % 2, x1, y1


def gif_filter(crop: tuple[int, int, int, int] | None) -> str:
    head = f"crop={crop[0]}:{crop[1]}:{crop[2]}:{crop[3]}," if crop else ""
    return (f"{head}fps=8,scale='min({WIDTH},iw)':-2:flags=lanczos,split[a][b];"
            "[a]palettegen=max_colors=128:stats_mode=diff[p];"
            "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle")


async def make_clips(browser, results: list, upload, workdir, length: float | None,
                     recording: str = "/tmp/run.webm") -> dict[str, str]:
    """GIFs for the failed criteria; returns {position: evidence path}."""
    latest: dict[int, object] = {}
    for r in results:
        latest[r.position] = r
    size = (await browser.sh(
        f"ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 "
        f"{recording}", check=False)).strip().split(",")
    try:
        width, height = int(size[0]), int(size[1])
    except (ValueError, IndexError):
        width = height = 0
    clips: dict[str, str] = {}
    for position, r in sorted(latest.items()):
        if r.status != "failed":
            continue
        span = window(r.started_at, r.at_seconds, length)
        if not span:
            continue
        start, end = span
        try:
            bbox = await browser.sh(
                f"ffmpeg -v info -ss {start} -to {end} -i {recording} "
                f"-vf 'fps=2,negate,bbox=min_val=40' -f null - 2>&1 | grep -o 'x1:.*y2:[0-9]*'",
                timeout=60, check=False)
            crop = crop_box(bbox, width, height)
            remote = f"/tmp/clip-{position}.gif"
            await browser.sh(
                f"ffmpeg -v error -y -ss {start} -to {end} -i {recording} "
                f"-vf \"{gif_filter(crop)}\" -loop 0 {remote}", timeout=120)
            local = workdir / f"clip-{position}.gif"
            await browser.download(remote, str(local))
            if local.stat().st_size > MAX_BYTES:
                log.info("clip for criterion %s is too large, skipped", position)
                continue
            clips[str(position)] = await upload(str(local), f"criterion-{position}.gif",
                                                "image/gif")
        except Exception as err:  # noqa: BLE001  (a clip is a nicety; the results stand)
            log.warning("clip for criterion %s failed: %s", position, err)
    return clips
