"""grid4.py out.png take:t take:t ... (up to 4): 2x2 montage, each frame with a 200 px source grid and labels."""
import sys, subprocess, numpy as np
from PIL import Image, ImageDraw
out, specs = sys.argv[1], sys.argv[2:]
tiles = []
for sp in specs:
    take, t = sp.split(":")
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", t, "-i", f"hi/{take}.mp4", "-frames:v", "1",
                          "-vf", "scale=960:540", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    im = Image.fromarray(np.frombuffer(raw, np.uint8).reshape(540, 960, 3).copy()); d = ImageDraw.Draw(im)
    for x in range(0, 2880, 200):
        d.line([(x / 3, 0), (x / 3, 540)], fill=(255, 0, 0), width=1); d.text((x / 3 + 2, 2), str(x), fill=(255, 0, 0))
    for y in range(0, 1620, 200):
        d.line([(0, y / 3), (960, y / 3)], fill=(255, 0, 0), width=1); d.text((2, y / 3 + 2), str(y), fill=(255, 0, 0))
    d.text((880, 525), sp, fill=(0, 0, 255))
    tiles.append(im)
g = Image.new("RGB", (1920, 1080 if len(tiles) > 2 else 540), "white")
for i, im in enumerate(tiles):
    g.paste(im, ((i % 2) * 960, (i // 2) * 540))
g.save(out)
