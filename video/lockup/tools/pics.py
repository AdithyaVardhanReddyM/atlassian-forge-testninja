"""pics.py: the lockup's fifteen pictures, each one whole UI piece from a clean take of Act 1 / Act 2
(source px of the 2880x1620 takes in video/act*/part*/hi), padded with its own edge colour to a near-square
card so the component's cover-crop only ever trims padding. -> public/pics/p00..p14.png
usage: uv run --with pillow --with numpy python tools/pics.py
"""
import os, subprocess, numpy as np
from PIL import Image
V = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # video/
OUT = os.path.join(V, "lockup", "public", "pics")
W, H, FILL = 1000, 1060, 0.86  # card size; the piece fills at most this share of it
PICS = [
    # wall (0-6): 0, 3, 4 sit dimmed at the edges; 1, 2, 5, 6 go on into the row
    ("act1/part1/hi/P1.mp4", 125.6, (930, 240, 2660, 1600)),     # 0 Stayloft: live browser, Confirm and pay
    ("act1/part2/hi/P3.mp4", 27.2, (190, 360, 1690, 1618)),      # 1 Brindlepay: Android + iPhone side by side
    ("act2/part5/hi/N6.mp4", 13.0, (2165, 105, 2875, 1250)),     # 2 Movelark: Rovo Release Tester's answer
    ("act1/part1/hi/P2C.mp4", 8.25, (580, 590, 1820, 1545), [(1458, 1050, 1512, 1130)]),  # 3 Stayloft: blast radius (cursor out)
    ("act1/part2/hi/G2c.mp4", 131.4, (60, 350, 1830, 1590)),     # 4 Brindlepay: Needs work, 9 of 12
    ("act2/part5/hi/N9.mp4", 31.0, (2060, 380, 2872, 1345)),     # 5 Movelark: approve on the Bitbucket card
    ("act2/part3/hi/T10.mp4", 60.4, (200, 380, 1760, 1600)),     # 6 Tillvane: failure analysis
    # row (7-10)
    ("act1/part1/hi/T8.mp4", 3.0, (590, 450, 2040, 1560)),       # 7 Stayloft: All clear, 14 of 14
    ("act1/part1/hi/P3.mp4", 177.6, (60, 430, 1830, 1480)),      # 8 Stayloft: WCAG 2.2 AA audit
    ("act2/part3/hi/T17.mp4", 14.7, (60, 290, 1830, 1590), [(745, 880, 1185, 1018)]),      # 9 Tillvane: TestNinja tab, every run by commit
    ("act2/part5/hi/N8.mp4", 66.0, (1040, 380, 2420, 1170)),     # 10 Movelark: Confluence results macro
    # swaps (11-14)
    ("act2/part5/hi/N4.mp4", 20.0, (2170, 120, 2870, 1450)),     # 11 Movelark: release write-up
    ("act1/part2/hi/V4.mp4", 144.2, (1010, 150, 1870, 1620)),    # 12 Brindlepay: the phone recording
    ("act2/part5/hi/N13.mp4", 23.0, (640, 120, 2250, 720)),     # 13 Movelark: builds in Development
    ("act2/part4/hi/T16.mp4", 2.9, (300, 480, 2580, 1500)),      # 14 Movelark: quality report
]


def frame(path, t):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(t), "-i", path, "-frames:v", "1", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(1620, 2880, 3)


os.makedirs(OUT, exist_ok=True)
for i, (path, t, (x0, y0, x1, y1), *rest) in enumerate(PICS):
    full = frame(os.path.join(V, path), t).copy()
    for (px0, py0, px1, py1) in (rest[0] if rest else []):  # paint out a cursor with the colour just left of it
        full[py0:py1, px0:px1] = full[py0:py1, px0 - 6:px0 - 5]
    piece = full[y0:y1, x0:x1]
    edge = np.concatenate([piece[0], piece[-1], piece[:, 0], piece[:, -1]])
    bg = tuple(int(v) for v in np.median(edge, axis=0))
    im = Image.fromarray(piece)
    k = min(W * FILL / im.width, H * FILL / im.height)
    im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    card = Image.new("RGB", (W, H), bg)
    card.paste(im, ((W - im.width) // 2, (H - im.height) // 2))
    card.save(os.path.join(OUT, f"p{i:02d}.png"))
print(len(PICS), "pictures ->", OUT)
