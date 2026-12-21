"""boxcheck.py VIDEO OUTPREFIX: full-resolution crop around every box (at its middle), labelled shot#box, 2x4 sheets."""
import sys, os, subprocess, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw
import cut
video, pre = sys.argv[1], sys.argv[2]
items, t = [], 0.0
for s in cut.SHOTS:
    for k, b in enumerate(s.get("boxes", [])):
        a, e = b[0], min(b[1], s["dur"])
        x0, y0, x1, y1 = [v / 1.5 for v in b[2:]]
        items.append((round(t + min(a + 0.6, (a + e) / 2), 2), f"{s['name']}#{k}", (x0, y0, x1, y1)))
    t += s["dur"]
CW, CH = 940, 260
sheets = []
for n in range(0, len(items), 8):
    g = Image.new("RGB", (CW * 2, CH * 4), "white")
    for i, (x, name, (x0, y0, x1, y1)) in enumerate(items[n:n + 8]):
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(x), "-i", video, "-frames:v", "1", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        if len(raw) < 1920 * 1080 * 3: continue
        im = Image.fromarray(np.frombuffer(raw, np.uint8).reshape(1080, 1920, 3))
        cx0, cy0, cx1, cy1 = max(0, x0 - 40), max(0, y0 - 40), min(1920, x1 + 40), min(1080, y1 + 40)
        c = im.crop((int(cx0), int(cy0), int(cx1), int(cy1)))
        c.thumbnail((CW - 6, CH - 20))
        tile = Image.new("RGB", (CW, CH), (235, 235, 235)); tile.paste(c, (3, 18))
        ImageDraw.Draw(tile).text((4, 3), f"{name} @{x}", fill=(200, 0, 0))
        g.paste(tile, ((i % 2) * CW, (i // 2) * CH))
    p = f"{pre}{n // 8}.png"; g.save(p); sheets.append(p)
print("\n".join(sheets))
