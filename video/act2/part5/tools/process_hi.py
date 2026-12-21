"""Turn a raw full-screen take into a clean 1920x1080 clip of Chrome's page area.

Chrome is in full screen with its toolbar hidden, so the page starts under the macOS menu bar
(34 pt). While the Claude extension drives the tab, Chrome shows a "started debugging" bar
(56 pt) that pushes the page down, plus an orange frame and a "Claude is working here" badge
drawn over the page. This finds when the bar is showing, crops each stretch at the right
height, trims the frame and covers the badge with the top bar stretched sideways.

usage: uv run --with pillow python process.py raw/take.mp4 out/take.mp4 [start_s end_s]
"""
import subprocess, sys, tempfile, os
from PIL import Image

MENU, BAR = 34, 56            # points
W, H = 1710, 962              # page area kept, 16:9, points
TRIM_X, TRIM_Y = 8, 6         # frame trim, points (keeps 16:9: 1694x953)


def bar_states(src, fps=10):
    tmp = tempfile.mkdtemp()
    subprocess.run(["ffmpeg", "-loglevel", "error", "-i", src, "-vf",
                    f"fps={fps},crop=600:40:1400:120,scale=60:2", f"{tmp}/%06d.png"], check=True)
    states = []
    for name in sorted(os.listdir(tmp)):  # the bar is a mid grey (~95); dark pages (GitHub) and white pages are not
        im = Image.open(f"{tmp}/{name}").convert("L")
        m = sum(im.getpixel((x, 0)) for x in range(60)) / 60
        states.append(70 < m < 130)
    return states, fps


def segments(states, fps, start, end):
    segs, cur, t0 = [], None, start
    for i, s in enumerate(states):
        t = i / fps
        if t < start or t > end:
            continue
        if cur is None:
            cur, t0 = s, t
        elif s != cur:
            segs.append((t0, t, cur)); cur, t0 = s, t
    segs.append((t0, end, cur))
    return [s for s in segs if s[1] - s[0] > 0.05]


def vf(bar):
    top = MENU + (BAR if bar else 0) + TRIM_Y
    w, h = W - 2 * TRIM_X, round((W - 2 * TRIM_X) * 9 / 16)
    x0, cw = 704 - TRIM_X, 302          # badge, points from the page's left edge
    p = lambda v: v * 2
    if not bar and not os.environ.get("COVER_ALWAYS"):  # extension idle: no badge to cover (part 2 rig)
        return (f"crop={p(w)}:{p(h)}:{p(TRIM_X)}:{p(top)},scale=2880:1620:flags=lanczos,fps=30,format=yuv420p")
    return (f"crop={p(w)}:{p(h)}:{p(TRIM_X)}:{p(top)},split[a][b];"
            f"[b]crop=24:{p(68)}:{p(int(os.environ.get('BADGE_SRC_PT', 0))) or p(x0) - 40}:0,scale={p(cw)}:{p(68)}[s];"
            f"[a][s]overlay={p(x0)}:0,scale=2880:1620:flags=lanczos,fps=30,format=yuv420p")


def main():
    src, out = sys.argv[1], sys.argv[2]
    dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                         "format=duration", "-of", "csv=p=0", src]))
    start = float(sys.argv[3]) if len(sys.argv) > 3 else 0
    end = float(sys.argv[4]) if len(sys.argv) > 4 else dur
    states, fps = bar_states(src)
    segs = segments(states, fps, start, end)
    tmp = tempfile.mkdtemp(); parts = []
    for i, (a, b, bar) in enumerate(segs):
        part = f"{tmp}/{i:03d}.mp4"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{a:.3f}", "-to", f"{b:.3f}",
                        "-i", src, "-filter_complex", vf(bar), "-c:v", "libx264", "-crf", "18",
                        "-preset", "fast", "-an", part], check=True)
        parts.append(part)
    with open(f"{tmp}/list.txt", "w") as f:
        f.writelines(f"file '{p}'\n" for p in parts)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i",
                    f"{tmp}/list.txt", "-c", "copy", out], check=True)
    print(out, [(round(a, 1), round(b, 1), bar) for a, b, bar in segs])


if __name__ == "__main__":
    main()
