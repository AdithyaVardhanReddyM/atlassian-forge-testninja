"""Swap the App map canvas in an older take for the new Flow layout.

The Flow canvas was rebuilt after T4b and T14 were filmed. In those takes the canvas sits still on the left while the
right-hand panel is used, so only the canvas interior changes: each frame's canvas box is found (its top border at one
of the page positions seen in these takes), the inside is cleared to the canvas colour and the new map (cut from T19,
a still of the current map with the Explore panel open) is placed in the middle of the visible part. Frames without a
canvas (the live view) pass through.
usage: python3 tools/patchmap.py hi/T4b.mp4 hi/T4p.mp4
"""
import subprocess, sys
import numpy as np
from PIL import Image

W, H = 2880, 1620
BG = 252
TOPS = (834, 721, 626)
RIGHTS = (1785, 1921)
LEFT = 318


def load_map(src="hi/T19.mp4"):
    f = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", "2", "-i", src, "-frames:v", "1", "-f", "rawvideo",
                        "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    a = np.frombuffer(f, np.uint8).reshape(H, W, 3)
    return a[732:1510, 665:1445].copy(), a[1557:H, LEFT:1788].copy()


def layout(g):
    for top in TOPS:
        if (g[top, 330:1780] < 240).mean() > 0.97 and (g[top - 4, 330:1780] > 245).mean() > 0.5 \
                and (g[top + 20:top + 300, LEFT] < 240).mean() > 0.9:
            for r in RIGHTS:
                if (g[top + 20:top + 300, r - 1:r + 2].min(1) < 240).mean() > 0.9:
                    return top, r
    return None


def main(src, dst):
    mp, legend = load_map()
    mh, mw = mp.shape[:2]
    dec = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-i", src, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           stdout=subprocess.PIPE)
    fps = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=r_frame_rate",
                          "-of", "csv=p=0", src], capture_output=True, text=True).stdout.strip()
    enc = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s",
                            f"{W}x{H}", "-r", fps, "-i", "-", "-c:v", "libx264", "-crf", "14", "-preset", "fast",
                            "-pix_fmt", "yuv420p", dst], stdin=subprocess.PIPE)
    n = hits = 0
    last = None
    while True:
        buf = dec.stdout.read(W * H * 3)
        if len(buf) < W * H * 3:
            break
        a = np.frombuffer(buf, np.uint8).reshape(H, W, 3).copy()
        g = a[:, :, 1]
        lay = layout(g)
        if lay:
            top, right = lay
            last = lay
            bottom = H
            if top == 626 and right == 1785:
                a[1557:H, LEFT:1788] = legend
                bottom = 1556
            a[top + 3:bottom, LEFT + 3:right - 3] = BG
            cx, cy = (LEFT + right) // 2, (top + 3 + bottom) // 2
            y0, x0 = max(top + 6, cy - mh // 2), cx - mw // 2
            h = min(mh, bottom - 2 - y0)
            a[y0:y0 + h, x0:x0 + mw] = mp[:h]
            hits += 1
        enc.stdin.write(a.tobytes())
        n += 1
    enc.stdin.close()
    enc.wait()
    print(dst, n, "frames,", hits, "patched")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
