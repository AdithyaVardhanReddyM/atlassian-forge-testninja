"""gridshot.py out.png take:t [take:t ...]: frames at 960x540 with a grid every 240 source px (2880x1620 coords), 2 per image row."""
import sys, subprocess, numpy as np
from PIL import Image, ImageDraw
out, specs = sys.argv[1], sys.argv[2:]
W, H = 960, 540
g = Image.new("RGB", (W * 2, H * ((len(specs) + 1) // 2)), "white")
for i, sp in enumerate(specs):
    take, t = sp.rsplit(":", 1)
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", t, "-i", f"hi/{take}.mp4", "-frames:v", "1",
                          "-vf", f"scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    im = Image.fromarray(np.frombuffer(raw, np.uint8).reshape(H, W, 3)).copy()
    d = ImageDraw.Draw(im)
    for x in range(0, 2880, 240):
        d.line([(x / 3, 0), (x / 3, H)], fill=(0, 200, 255), width=1); d.text((x / 3 + 2, 2), str(x), fill=(0, 120, 255))
    for y in range(0, 1620, 120):
        d.line([(0, y / 3), (W, y / 3)], fill=(255, 120, 200) if y % 240 else (255, 0, 160), width=1); d.text((2, y / 3 + 1), str(y), fill=(220, 0, 140))
    d.text((W - 120, 4), sp, fill=(255, 0, 0))
    g.paste(im, ((i % 2) * W, (i // 2) * H))
g.save(out); print(out)
