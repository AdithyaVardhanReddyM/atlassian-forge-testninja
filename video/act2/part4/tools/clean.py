"""clean.py IMG TPL: paint out the drawn cursor (template TPL, shape mask only) and the extension's orange pointer/pill
(orange pixels inside the given boxes x0,y0,x1,y1) in a stitched page image -> IMG-clean.png"""
import sys, cv2, numpy as np
p, tp = sys.argv[1], sys.argv[2]; c = cv2.imread(p); tpl = cv2.imread(tp)
th, tw = tpl.shape[:2]
tmask = (cv2.cvtColor(tpl, cv2.COLOR_BGR2GRAY) < 238).astype(np.uint8) * 255
tmask = cv2.dilate(tmask, np.ones((5, 5), np.uint8))
mask = np.zeros(c.shape[:2], np.uint8)
r = cv2.matchTemplate(c, tpl, cv2.TM_SQDIFF_NORMED)
hits = []
for _ in range(40):
    mn, _, (x, y), _ = cv2.minMaxLoc(r)
    if mn > 0.05: break
    hits.append((x, y)); r[max(0, y - 40):y + 40, max(0, x - 40):x + 40] = 1
hsv = cv2.cvtColor(c, cv2.COLOR_BGR2HSV)
orange = (((hsv[..., 0] <= 20) | (hsv[..., 0] >= 170)) & (hsv[..., 1] > 90) & (hsv[..., 2] > 120)).astype(np.uint8) * 255
for spec in sys.argv[3:]:
    kind, box = spec.split(":"); x0, y0, x1, y1 = map(int, box.split(","))
    if kind == "c":  # a cursor over text: best template match inside the box
        rr = cv2.matchTemplate(c[y0:y1 + th, x0:x1 + tw], tpl, cv2.TM_SQDIFF_NORMED)
        _, _, (x, y), _ = cv2.minMaxLoc(rr); hits.append((x0 + x, y0 + y))
    else:
        m = np.zeros_like(mask); m[y0:y1, x0:x1] = orange[y0:y1, x0:x1]
        mask |= cv2.dilate(m, np.ones((15, 15), np.uint8))
for x, y in hits:
    print("cursor", x, y); mask[y:y + th, x:x + tw] |= tmask
out = cv2.inpaint(c, mask, 4, cv2.INPAINT_TELEA)
# on a plain background, fill the whole mark's box with the background (removes faint shadows too)
n, lab, st, _ = cv2.connectedComponentsWithStats(cv2.dilate(mask, np.ones((9, 9), np.uint8)))
for i in range(1, n):
    x, y, w, h, _ = st[i]; x0, y0, x1, y1 = max(0, x - 8), max(0, y - 8), x + w + 8, y + h + 8
    ring = np.concatenate([c[y0:y0 + 4, x0:x1].reshape(-1, 3), c[y1 - 4:y1, x0:x1].reshape(-1, 3),
                           c[y0:y1, x0:x0 + 4].reshape(-1, 3), c[y0:y1, x1 - 4:x1].reshape(-1, 3)]).astype(int)
    if ring.std(0).max() < 3:
        side = (c[y0:y1, x0 - 3].astype(int) + c[y0:y1, x1 + 2].astype(int)) // 2  # row by row keeps dividers
        out[y0:y1, x0:x1] = side[:, None, :].astype(np.uint8); print("filled", x0, y0, x1, y1)
cv2.imwrite(p.replace(".png", "-clean.png"), out)
