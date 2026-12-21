"""stitch.py: make a clean scroll of a long page from still moments of a take (no extension pills, no cursor).

Frames at the given times are aligned by their vertical scroll offset (sticky header rows 0..HS kept from the first),
merged with a per-pixel median (drops the cursor), and saved as hi/<out>.png (tall) + hi/<out>.json (offsets).
usage: python3 tools/stitch.py TAKE OUT HS t1 t2 ...
"""
import sys, json, subprocess, numpy as np, cv2
take, out, HS, ts = sys.argv[1], sys.argv[2], int(sys.argv[3]), [float(t) for t in sys.argv[4:]]
W, H = 2880, 1620


def frame(t):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", f"hi/{take}.mp4", "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(H, W, 3).copy()


def offset(a, b):
    ga = cv2.cvtColor(a[HS:], cv2.COLOR_BGR2GRAY).astype(np.float32)
    gb = cv2.cvtColor(b[HS:], cv2.COLOR_BGR2GRAY).astype(np.float32)
    best = None
    for d in range(0, H - HS - 80, 2):
        e = np.abs(ga[d:, 200:2600:3] - gb[:ga.shape[0] - d, 200:2600:3]).mean()
        if best is None or e < best[0]: best = (e, d)
    d0 = best[1]
    for d in range(max(0, d0 - 3), d0 + 4):
        e = np.abs(ga[d:, 200:2600] - gb[:ga.shape[0] - d, 200:2600]).mean()
        if e <= best[0]: best = (e, d)
    return best[1], best[0]


frames = [frame(t) for t in ts]
offs, keep = [0], [0]
for i in range(1, len(frames)):
    d, e = offset(frames[keep[-1]], frames[i])
    print(ts[i], "offset", d, "err", round(float(e), 2))
    if d == 0: continue
    keep.append(i); offs.append(offs[-1] + d)
frames = [frames[i] for i in keep]
total = offs[-1] + (H - HS)
canvas = np.zeros((total, W, 3), np.uint8)
for y in range(total):
    rows = [f[HS + y - o] for f, o in zip(frames, offs) if 0 <= y - o < H - HS]
    canvas[y] = np.median(np.stack(rows), 0).astype(np.uint8) if len(rows) > 2 else (rows[0] if len(rows) == 1 else np.maximum(rows[0], rows[1]))
cv2.imwrite(f"hi/{out}.png", canvas)
cv2.imwrite(f"hi/{out}-head.png", frames[0][:HS])
json.dump({"times": [ts[i] for i in keep], "offsets": offs, "height": total, "hs": HS}, open(f"hi/{out}.json", "w"))
print("canvas", canvas.shape, "keep", [ts[i] for i in keep], offs)
