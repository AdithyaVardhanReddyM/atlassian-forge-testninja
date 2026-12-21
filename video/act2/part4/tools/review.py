"""review.py VIDEO OUTPREFIX: frames at each box's start (+0.45 s) and each shot's middle, labelled, 3x4 sheets."""
import sys, os, json, subprocess, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw
import cut
video, pre = sys.argv[1], sys.argv[2]
marks, t = [], 0.0
for s in cut.SHOTS:
    ts = sorted({round(t + min(b[0] + 0.45, s["dur"] - 0.1), 2) for b in s.get("boxes", [])})
    ts = ts or [round(t + s["dur"] / 2, 2)]
    marks += [(x, s["name"]) for x in ts]
    t += s["dur"]
W, H = 640, 360
for k in range(0, len(marks), 12):
    g = Image.new("RGB", (W * 3, H * 4), "white")
    for i, (x, name) in enumerate(marks[k:k + 12]):
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(x), "-i", video, "-frames:v", "1", "-vf",
                              f"scale={W}:{H}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        if len(raw) < W * H * 3: print("no frame at", x, name); continue
        im = Image.fromarray(np.frombuffer(raw, np.uint8).reshape(H, W, 3).copy()); d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 170, 14], fill=(0, 0, 0)); d.text((3, 1), f"{x:.1f} {name}", fill=(255, 255, 0))
        g.paste(im, ((i % 3) * W, (i // 3) * H))
    g.save(f"{pre}{k // 12}.png"); print(f"{pre}{k // 12}.png")
