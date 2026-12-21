"""fitboxes.py: fit every highlight box to the content under it, on the source frame shown at that moment.
Columns/rows with "ink" (pixels clearly darker or more coloured than the page) are grouped; the box becomes the union of
ink groups it overlaps, grown until no ink is cut at its edges, plus a small margin. Writes renders/boxfit.json
({"shot#k": [x0, y0, x1, y1]}) which cut.py applies; prints the changes.  usage: python3 tools/fitboxes.py [shot ...]
"""
import sys, os, json, subprocess, numpy as np, cv2
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["NO_BOXFIT"] = "1"
import cut
ROOT = cut.ROOT; SW, SH = 2880, 1620
SKIP = {s for s in sys.argv[1:] if s.startswith("-")}


def frame(src, t):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", f"{ROOT}/hi/{src}.mp4", "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(SH, SW, 3)


def ink_mask(f):
    g = f.astype(np.int16)
    bg = np.median(g.reshape(-1, 3)[::97], 0)
    d = np.abs(g - bg).max(2)
    return d > 60


def runs(v, gap):
    idx = np.nonzero(v)[0]
    if not len(idx): return []
    out, a, b = [], idx[0], idx[0]
    for i in idx[1:]:
        if i - b > gap: out.append((a, b)); a = i
        b = i
    out.append((a, b)); return out


def fit(m, box, gapx=34, gapy=14, M=5):
    x0, y0, x1, y1 = map(int, box)
    for _ in range(3):
        sub = m[max(0, y0 + 3):min(SH, y1 - 3), max(0, x0 - 160):min(SW, x1 + 160)]
        off = max(0, x0 - 160)
        rs = [(a + off, b + off) for a, b in runs(sub.any(0), gapx) if b + off >= x0 + 4 and a + off <= x1 - 4]
        if not rs: return None
        nx0, nx1 = min(a for a, _ in rs), max(b for _, b in rs)
        sub = m[max(0, y0 - 60):min(SH, y1 + 60), nx0:nx1 + 1]
        offy = max(0, y0 - 60)
        ry = [(a + offy, b + offy) for a, b in runs(sub.any(1), gapy) if b + offy >= y0 + 4 and a + offy <= y1 - 4]
        if not ry: return None
        ny0, ny1 = min(a for a, _ in ry), max(b for _, b in ry)
        if (nx0, ny0, nx1, ny1) == (x0 + M, y0 + M, x1 - M, y1 - M): break
        x0, y0, x1, y1 = nx0 - M, ny0 - M, nx1 + M, ny1 + M
    return [int(x0), int(y0), int(x1), int(y1)]


out = {}
for s in cut.SHOTS:
    if not s.get("src") or s["name"] in {x[1:] for x in SKIP}: continue
    for k, b in enumerate(s.get("boxes", [])):
        a, e = b[0], min(b[1], s["dur"])
        tb = (a + e) / 2
        if s.get("play"): tb = min(tb, s["play"])
        t = s["t0"] if s.get("freeze") else s["t0"] + tb * s.get("speed", 1)
        f = frame(s["src"], t)
        new = fit(ink_mask(f), b[2:])
        key = f"{s['name']}#{k}"
        if new:
            out[key] = new
            if max(abs(p - q) for p, q in zip(new, b[2:])) > 12: print(key, list(b[2:]), "->", new)
json.dump(out, open(f"{ROOT}/renders/boxfit.json", "w"), indent=0)
