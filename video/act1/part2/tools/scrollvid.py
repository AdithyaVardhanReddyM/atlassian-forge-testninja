"""scrollvid.py: render a smooth scroll over a stitched page (hi/<NAME>-clean.png + hi/<NAME>-head.png) as hi/<OUT>.mp4.
Keys are (t, offset) pairs, eased between; the drawn cursor sits still on screen like in the real take.
usage: python3 tools/scrollvid.py NAME OUT DUR t:o t:o ... [cursor=x,y]
"""
import sys, json, subprocess, numpy as np, cv2
name, out, dur = sys.argv[1], sys.argv[2], float(sys.argv[3])
keys, cur = [], None
for a in sys.argv[4:]:
    if a.startswith("cursor="): cur = tuple(map(int, a[7:].split(",")))
    else: keys.append(tuple(map(float, a.split(":"))))
canvas = cv2.imread(f"hi/{name}-clean.png"); head = cv2.imread(f"hi/{name}-head.png")
HS = head.shape[0]; H, W = 1620, 2880
tpl = cv2.imread("fonts/cursor-tpl.png"); g = cv2.cvtColor(tpl, cv2.COLOR_BGR2GRAY)
alpha = np.clip((250 - g.astype(np.float32)) / 40, 0, 1)[..., None]
ease = lambda k: 4 * k ** 3 if k < .5 else 1 - (-2 * k + 2) ** 3 / 2


def off(t):
    if t <= keys[0][0]: return keys[0][1]
    for (t0, o0), (t1, o1) in zip(keys, keys[1:]):
        if t <= t1: return o0 + (o1 - o0) * ease((t - t0) / (t1 - t0)) if t1 > t0 else o1
    return keys[-1][1]


p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", "30",
                      "-i", "-", "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p", f"hi/{out}.mp4"],
                     stdin=subprocess.PIPE)
for i in range(int(round(dur * 30))):
    o = min(off(i / 30), canvas.shape[0] - (H - HS) - 1.001); oi = int(np.floor(o)); fr = o - oi
    body = canvas[oi:oi + H - HS + 1].astype(np.float32)
    body = body[:-1] * (1 - fr) + body[1:] * fr
    f = np.vstack([head, body.astype(np.uint8)])
    if cur:
        x, y = cur; th, tw = tpl.shape[:2]
        roi = f[y:y + th, x:x + tw].astype(np.float32)
        f[y:y + th, x:x + tw] = (roi * (1 - alpha) + tpl * alpha).astype(np.uint8)
    p.stdin.write(f.tobytes())
p.stdin.close(); p.wait(); print(f"hi/{out}.mp4")
