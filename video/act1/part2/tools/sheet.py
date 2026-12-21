"""sheet.py out.png take t0 t1 step : contact sheet, 4 columns of 480x270 frames labelled with their time."""
import sys, subprocess, numpy as np
from PIL import Image, ImageDraw
out, take, t0, t1, st = sys.argv[1], sys.argv[2], *map(float, sys.argv[3:6])
ts = []; t = t0
while t <= t1 + 1e-6: ts.append(round(t, 2)); t += st
W, H = 480, 270
g = Image.new("RGB", (W * 4, H * ((len(ts) + 3) // 4)), "white")
src = take if take.endswith(".mp4") else f"hi/{take}.mp4"
for i, t in enumerate(ts):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", src, "-frames:v", "1",
                          "-vf", f"scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    if len(raw) < W * H * 3: continue
    im = Image.fromarray(np.frombuffer(raw, np.uint8).reshape(H, W, 3).copy()); d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 60, 14], fill=(0, 0, 0)); d.text((3, 1), f"{t:.1f}", fill=(255, 255, 0))
    g.paste(im, ((i % 4) * W, (i // 4) * H))
g.save(out); print(out)
