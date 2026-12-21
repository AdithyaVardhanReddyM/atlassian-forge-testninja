"""Compositor for Part 1: subpixel camera moves over the hi-res takes (2880x1620), highlight boxes, callout cards and
title layers, written as one 1920x1080 30 fps video (no audio; mix.py adds voice and music).

A shot is a dict:
  src     take name in hi/ (2880x1620) or None for a title shot
  t0      source start (s);   speed: source seconds per output second (default 1); freeze: hold the frame at t0
  dur     output seconds
  cam     [(t, cx, cy, z), ...] in source px; z=1 shows the full frame. Eased between keys.
  boxes   [(t_in, t_out, x0, y0, x1, y1), ...] in source px (they follow the camera)
  cards   [(t_in, t_out, overlay_id), ...]   overlays/<id>.png, slide-up + fade
  layers  [(t_in, t_out, overlay_id, kind), ...] full-frame title layers; kind: 'fade' | 'rise'
  xfade   seconds to cross-fade from the previous shot (default 0)
"""
import os, subprocess, numpy as np, cv2
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HI, OV = f"{ROOT}/hi", f"{ROOT}/overlays"
W, H, FPS, SW, SH = 1920, 1080, 30, 2880, 1620
ORANGE = (255, 127, 34)


def ease(k):
    k = min(1.0, max(0.0, k))
    return 4 * k ** 3 if k < .5 else 1 - (-2 * k + 2) ** 3 / 2


def out_ease(k):
    k = min(1.0, max(0.0, k))
    return 1 - (1 - k) ** 3


def cam_at(cam, t):
    if not cam:
        return SW / 2, SH / 2, 1.0
    if t <= cam[0][0]:
        return cam[0][1:]
    for (ta, *a), (tb, *b) in zip(cam, cam[1:]):
        if t <= tb:
            k = ease((t - ta) / max(1e-6, tb - ta))
            # interpolate zoom in log space so it feels even
            z = np.exp(np.log(a[2]) + (np.log(b[2]) - np.log(a[2])) * k)
            return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, z
    return cam[-1][1:]


def frames(shot):
    """Yield BGR source frames for a shot (2880x1620)."""
    n = int(round(shot["dur"] * FPS))
    path = f"{HI}/{shot['src']}.mp4"
    if shot.get("freeze"):
        f = next(_decode(path, shot["t0"], 1 / FPS, 1, 1))
        for _ in range(n):
            yield f
        return
    sp = shot.get("speed", 1)
    k = 0
    if shot.get("play"):  # play this many output seconds, then hold the last frame
        n = int(round(shot["play"] * FPS))
    for f in _decode(path, shot["t0"], shot["dur"] * sp + 1, sp, n):
        yield f
        k += 1
    last = f
    for _ in range(int(round(shot["dur"] * FPS)) - k):
        yield last


def _decode(path, t0, span, speed, n):
    vf = f"setpts=(PTS-STARTPTS)/{speed},fps={FPS}"
    p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-ss", f"{t0:.3f}", "-t", f"{span:.3f}", "-i", path,
                          "-vf", vf, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    size = SW * SH * 3
    got = 0
    while got < n:
        buf = p.stdout.read(size)
        if len(buf) < size:
            break
        got += 1
        yield np.frombuffer(buf, np.uint8).reshape(SH, SW, 3)
    p.kill()


def view(src, cx, cy, z):
    """Camera: source point (cx,cy) to frame centre, z=1 -> whole 2880 frame fits 1920."""
    s = z * W / SW
    if s < 1:  # downscale with area filtering first, then a subpixel shift
        rw, rh = SW * s, SH * s
        small = cv2.resize(src, (int(np.ceil(rw)), int(np.ceil(rh))), interpolation=cv2.INTER_AREA)
        sx, sy = small.shape[1] / SW, small.shape[0] / SH
        M = np.float32([[1, 0, W / 2 - cx * sx], [0, 1, H / 2 - cy * sy]])
        return cv2.warpAffine(small, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    M = np.float32([[s, 0, W / 2 - cx * s], [0, s, H / 2 - cy * s]])
    return cv2.warpAffine(src, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


_png = {}


def png(oid):
    if oid not in _png:
        im = np.array(Image.open(f"{OV}/{oid}.png").convert("RGBA"))
        ys, xs = np.nonzero(im[:, :, 3])
        box = (ys.min(), ys.max() + 1, xs.min(), xs.max() + 1) if len(ys) else (0, 1, 0, 1)
        rgb = im[:, :, [2, 1, 0]].astype(np.float32)
        a = im[:, :, 3:4].astype(np.float32) / 255
        _png[oid] = (rgb, a, box)
    return _png[oid]


def blend(frame, oid, alpha, dy=0, full=False):
    if alpha <= 0:
        return frame
    rgb, a, (y0, y1, x0, x1) = png(oid)
    if full:
        y0, y1, x0, x1 = 0, H, 0, W
    dy = int(round(dy))
    ty0, ty1 = max(0, y0 + dy), min(H, y1 + dy)
    if ty1 <= ty0:
        return frame
    sy0, sy1 = ty0 - dy, ty1 - dy
    A = a[sy0:sy1, x0:x1] * alpha
    reg = frame[ty0:ty1, x0:x1].astype(np.float32)
    frame[ty0:ty1, x0:x1] = (reg * (1 - A) + rgb[sy0:sy1, x0:x1] * A).astype(np.uint8)
    return frame


def draw_box(frame, rect, alpha, grow):
    x0, y0, x1, y1 = rect
    pad = 6 + 10 * (1 - grow)
    x0, y0, x1, y1 = x0 - pad, y0 - pad, x1 + pad, y1 + pad
    m = 8
    bx0, by0 = int(max(0, x0 - m)), int(max(0, y0 - m))
    bx1, by1 = int(min(W, x1 + m)), int(min(H, y1 + m))
    if bx1 <= bx0 or by1 <= by0:
        return frame
    S = 3
    lay = Image.new("RGBA", ((bx1 - bx0) * S, (by1 - by0) * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    d.rounded_rectangle([(x0 - bx0) * S, (y0 - by0) * S, (x1 - bx0) * S, (y1 - by0) * S], radius=14 * S,
                        outline=ORANGE + (255,), width=5 * S)
    lay = np.array(lay.resize((bx1 - bx0, by1 - by0), Image.LANCZOS)).astype(np.float32)
    A = lay[:, :, 3:4] / 255 * alpha
    reg = frame[by0:by1, bx0:bx1].astype(np.float32)
    frame[by0:by1, bx0:bx1] = (reg * (1 - A) + lay[:, :, [2, 1, 0]] * A).astype(np.uint8)
    return frame


def env(t, a, b, fin=.35, fout=.25):
    if t < a or t > b:
        return 0.0, 0.0
    k_in = out_ease((t - a) / fin)
    k_out = 1 - ease((t - (b - fout)) / fout) if t > b - fout else 1
    return min(k_in, k_out), k_in


def render_shot(shot, write, prev_tail):
    n = int(round(shot["dur"] * FPS))
    src_iter = frames(shot) if shot.get("src") else None
    bg = shot.get("bg", (12, 11, 11))
    xf = int(round(shot.get("xfade", 0) * FPS))
    tail = None
    for i in range(n):
        t = i / FPS
        if src_iter is not None:
            cx, cy, z = cam_at(shot.get("cam"), t)
            if z >= 1:  # keep the camera window inside the frame (edge pixels would otherwise smear outwards)
                hw, hh = SW / (2 * z), SH / (2 * z)
                cx, cy = min(max(cx, hw), SW - hw), min(max(cy, hh), SH - hh)
            raw = next(src_iter)
            if shot.get("patch"):  # paint out small fixed marks (the extension's pointer) in source px
                raw = raw.copy()
                mask = np.zeros(raw.shape[:2], np.uint8)
                for (px0, py0, px1, py1) in shot["patch"]:
                    mask[py0:py1, px0:px1] = 255
                raw = cv2.inpaint(raw, mask, 5, cv2.INPAINT_TELEA)
            fr = view(raw, cx, cy, z)
            s = z * W / SW
            for (a, b, X0, Y0, X1, Y1) in shot.get("boxes", []):
                al, gr = env(t, a, b, .4, .3)
                if al > 0:
                    r = ((X0 - cx) * s + W / 2, (Y0 - cy) * s + H / 2, (X1 - cx) * s + W / 2, (Y1 - cy) * s + H / 2)
                    fr = draw_box(fr, r, al, gr)
        else:
            fr = np.full((H, W, 3), bg, np.uint8)
        for (a, b, oid, *kind) in shot.get("layers", []):
            al, k = env(t, a, b, .6, .4)
            dy = 24 * (1 - k) if (kind and kind[0] == "rise") else 0
            fr = blend(fr, oid, al, dy)
        for (a, b, oid) in shot.get("cards", []):
            al, k = env(t, a, b, .4, .3)
            fr = blend(fr, oid, al, 30 * (1 - k))
        if prev_tail is not None and i < xf:
            k = ease((i + 1) / (xf + 1))
            fr = cv2.addWeighted(prev_tail, 1 - k, fr, k, 0)
        write(fr)
        tail = fr
    return tail


def render(shots, out):
    p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                          "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "16", "-preset", "medium",
                          "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
    tail = None
    for k, sh in enumerate(shots):
        tail = render_shot(sh, lambda f: p.stdin.write(f.tobytes()), tail)
        print(f"  shot {k + 1}/{len(shots)} {sh.get('name', '')} {sh['dur']:.1f}s", flush=True)
    p.stdin.close()
    p.wait()
