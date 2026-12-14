"""Builds the TestNinja app icon as SVG. Usage: python3 build_icon.py testninja-icon.svg

Canvas 1024x1024, key light from the top left. Everything is generated here so the
icon can be tweaked and rebuilt; export PNGs from the SVG with any browser."""
import math, sys

def squircle(n=4.2, a=512, steps=720):
    p = []
    for i in range(steps):
        t = 2*math.pi*i/steps; c, s = math.cos(t), math.sin(t)
        p.append(f"{512+a*math.copysign(abs(c)**(2/n), c):.2f} {512+a*math.copysign(abs(s)**(2/n), s):.2f}")
    return "M" + " L".join(p) + " Z"

def poly(pts):
    return "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + " Z"

DY = 22            # shift the face down a little to balance the tile
XK = 872           # knot centre x

def band_edges(x):
    t = (x + 40) / 1104
    top = 270 - 56*t + 40*math.sin(math.pi*t)
    bot = top + 150
    pinch = 26*math.exp(-((x - XK)/62)**2)     # fabric gathers into the knot
    return top + pinch + DY, bot - pinch + DY

xs = [-40 + i*1104/220 for i in range(221)]
BAND = poly([(x, band_edges(x)[0]) for x in xs] + [(x, band_edges(x)[1]) for x in reversed(xs)])
BAND_TOP_LINE = "M" + " L".join(f"{x:.1f} {band_edges(x)[0]:.1f}" for x in xs)
kt, kb = band_edges(XK); KY = (kt + kb)/2

def bez(p0, p1, p2, p3, t):
    u = 1-t
    return tuple(u**3*a + 3*u*u*t*b + 3*u*t*t*c + t**3*d for a, b, c, d in zip(p0, p1, p2, p3))

def ribbon(p, w0, w1, twist=None, cut=14, steps=80):
    """Ribbon along a cubic. Returns list of (polygon, is_back_face)."""
    L, R, F = [], [], []
    for i in range(steps+1):
        t = i/steps
        x, y = bez(*p, t); x2, y2 = bez(*p, min(t+1e-3, 1)) if t < 1 else bez(*p, t)
        if t == 1:
            xa, ya = bez(*p, t-1e-3); dx, dy = x-xa, y-ya
        else:
            dx, dy = x2-x, y2-y
        d = math.hypot(dx, dy); nx, ny = -dy/d, dx/d
        w = (w0 + (w1-w0)*t)/2
        f = 1.0
        if twist: f = math.cos(math.pi*min(max((t - twist[0])/twist[1], 0), 1))
        sw = w*(f if abs(f) > 0.22 else math.copysign(0.22, f if f else 1))
        ext = cut*(1 if i == steps else 0)*(1 if f >= 0 else -1)
        L.append((x + nx*sw + dx/d*ext, y + ny*sw + dy/d*ext)); R.append((x - nx*sw - dx/d*ext, y - ny*sw - dy/d*ext)); F.append(f)
    if not twist:
        return [(poly(L + R[::-1]), False)]
    # split where the ribbon turns over (f changes sign)
    parts, start = [], 0
    for i in range(1, len(F)):
        if (F[i] >= 0) != (F[i-1] >= 0) or i == len(F)-1:
            end = i
            parts.append((poly(L[start:end+1] + R[start:end+1][::-1]), F[start] < 0 or F[(start+end)//2] < 0))
            start = i
    return parts

TA = ((XK+10, KY+6), (XK+70, KY+12), (XK+112, KY+70), (XK+118, KY+176))
TB = ((XK-6, KY+24), (XK+30, KY+90), (XK+6, KY+170), (XK+46, KY+290))
tailA = ribbon(TA, 62, 54)
tailB = ribbon(TB, 60, 50)

SLIT = ("M262 488 L494 546 Q512 551 530 546 L762 488 "
        "C818 474 842 510 838 566 C832 660 786 712 712 712 "
        "L312 712 C238 712 192 660 186 566 C182 510 206 474 262 488 Z")
EYES = [(398, 614), (626, 614)]
ER = 74      # eye width radius
ERY = 90     # eye height radius: taller than wide

TILE = squircle()

def path(d, **a):
    attrs = " ".join(f'{k.replace("_","-")}="{v}"' for k, v in a.items())
    return f'<path d="{d}" {attrs}/>'

tailA_svg = "".join(path(d, fill="url(#tailBack)" if back else "url(#tailA)") for d, back in tailA)
tailB_svg = "".join(path(d, fill="url(#tailBack)" if back else "url(#tailB)") for d, back in tailB)
tail_shadow = "".join(path(d) for d, _ in tailA + tailB)
ca = [bez(*TA, t/20) for t in range(2, 19)]
TA_SHEEN = "M" + " L".join(f"{x-6:.1f} {y-8:.1f}" for x, y in ca)

def knot_path(cx, cy, rx, ry, rot, wob):
    pts = []
    for i in range(120):
        a = 2*math.pi*i/120
        r = 1 + wob*math.sin(3*a + 0.6)
        x, y = rx*r*math.cos(a), ry*r*math.sin(a)
        c, s_ = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        pts.append((cx + x*c - y*s_, cy + x*s_ + y*c))
    return poly(pts)
KNOT = knot_path(XK+4, KY+2, 42, 54, -18, 0.05)
KNOT_SHADOW = knot_path(XK+10, KY+12, 50, 62, -18, 0.0)

svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" width="1024" height="1024">
<defs>
  <clipPath id="tile"><path d="{TILE}"/></clipPath>
  <clipPath id="slit"><path d="{SLIT}" transform="translate(0 {DY})"/></clipPath>
  <clipPath id="fabric"><path d="{BAND}"/>{"".join(path(d) for d,_ in tailA+tailB)}<path d="{KNOT}"/></clipPath>
  <clipPath id="eyes">{"".join(f'<ellipse cx="{x}" cy="{y+DY}" rx="{ER}" ry="{ERY}"/>' for x,y in EYES)}</clipPath>

  <linearGradient id="hood" x1="140" y1="0" x2="884" y2="1024" gradientUnits="userSpaceOnUse">
    <stop offset="0" stop-color="#FFB347"/>
    <stop offset=".3" stop-color="#FF7F22"/>
    <stop offset=".66" stop-color="#F94E1C"/>
    <stop offset="1" stop-color="#D42B16"/>
  </linearGradient>
  <radialGradient id="keylight" cx="360" cy="190" r="560" gradientUnits="userSpaceOnUse">
    <stop offset="0" stop-color="#FFE3A3" stop-opacity=".6"/>
    <stop offset=".5" stop-color="#FFC56E" stop-opacity=".14"/>
    <stop offset="1" stop-color="#FFC56E" stop-opacity="0"/>
  </radialGradient>
  <radialGradient id="vignette" cx="512" cy="480" r="720" gradientUnits="userSpaceOnUse">
    <stop offset=".6" stop-color="#C21A0C" stop-opacity="0"/>
    <stop offset="1" stop-color="#B0160A" stop-opacity=".42"/>
  </radialGradient>
  <radialGradient id="cheek" cx="512" cy="880" r="380" gradientUnits="userSpaceOnUse">
    <stop offset="0" stop-color="#FF9A4A" stop-opacity=".22"/>
    <stop offset="1" stop-color="#FF9A4A" stop-opacity="0"/>
  </radialGradient>
  <linearGradient id="rimTop" x1="0" y1="0" x2="0" y2="1024" gradientUnits="userSpaceOnUse">
    <stop offset="0" stop-color="#FFF4DA" stop-opacity=".9"/>
    <stop offset=".2" stop-color="#FFF4DA" stop-opacity="0"/>
  </linearGradient>
  <linearGradient id="rimBottom" x1="0" y1="0" x2="0" y2="1024" gradientUnits="userSpaceOnUse">
    <stop offset=".72" stop-color="#7C0E04" stop-opacity="0"/>
    <stop offset="1" stop-color="#7C0E04" stop-opacity=".6"/>
  </linearGradient>

  <linearGradient id="band" x1="0" y1="{230+DY}" x2="0" y2="{440+DY}" gradientUnits="userSpaceOnUse">
    <stop offset="0" stop-color="#5C6070"/>
    <stop offset=".14" stop-color="#33353F"/>
    <stop offset=".55" stop-color="#1D1E25"/>
    <stop offset="1" stop-color="#0C0D11"/>
  </linearGradient>
  <linearGradient id="bandWrap" x1="-40" y1="0" x2="1064" y2="0" gradientUnits="userSpaceOnUse">
    <stop offset="0" stop-color="#000" stop-opacity=".6"/>
    <stop offset=".18" stop-color="#000" stop-opacity="0"/>
    <stop offset=".9" stop-color="#000" stop-opacity="0"/>
    <stop offset="1" stop-color="#000" stop-opacity=".4"/>
  </linearGradient>
  <linearGradient id="tailA" x1="{XK}" y1="{KY}" x2="{XK+150}" y2="{KY+170}" gradientUnits="userSpaceOnUse">
    <stop offset="0" stop-color="#121318"/><stop offset=".3" stop-color="#3E4150"/>
    <stop offset=".62" stop-color="#262832"/><stop offset="1" stop-color="#14151A"/>
  </linearGradient>
  <linearGradient id="tailB" x1="{XK}" y1="{KY}" x2="{XK+60}" y2="{KY+300}" gradientUnits="userSpaceOnUse">
    <stop offset="0" stop-color="#0D0E12"/><stop offset=".3" stop-color="#30323D"/>
    <stop offset=".75" stop-color="#363946"/><stop offset="1" stop-color="#17181E"/>
  </linearGradient>
  <linearGradient id="tailBack" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#08090C"/><stop offset="1" stop-color="#1A1B21"/>
  </linearGradient>
  <linearGradient id="knot" x1="{XK-60}" y1="{KY-70}" x2="{XK+50}" y2="{KY+70}" gradientUnits="userSpaceOnUse">
    <stop offset="0" stop-color="#666A7C"/><stop offset=".35" stop-color="#33353F"/>
    <stop offset="1" stop-color="#0C0D11"/>
  </linearGradient>

  <linearGradient id="skin" x1="0" y1="{480+DY}" x2="0" y2="{712+DY}" gradientUnits="userSpaceOnUse">
    <stop offset="0" stop-color="#F3D2B0"/><stop offset=".42" stop-color="#FFF0DD"/>
    <stop offset="1" stop-color="#FADFC2"/>
  </linearGradient>
  <radialGradient id="eye" cx=".36" cy=".3" r=".85">
    <stop offset="0" stop-color="#3B3E4D"/><stop offset=".5" stop-color="#15161C"/>
    <stop offset="1" stop-color="#06070A"/>
  </radialGradient>

  <filter id="b18" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="18"/></filter>
  <filter id="b10" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="10"/></filter>
  <filter id="b6" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="6"/></filter>
  <filter id="b2" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="2"/></filter>
  <filter id="grain" x="0" y="0" width="100%" height="100%">
    <feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="2" seed="7" stitchTiles="stitch"/>
    <feColorMatrix type="saturate" values="0"/>
  </filter>
  <pattern id="twill" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(-48)">
    <rect width="5" height="2" fill="#fff" opacity=".9"/>
  </pattern>
</defs>

<g clip-path="url(#tile)">
  <rect width="1024" height="1024" fill="url(#hood)"/>
  <rect width="1024" height="1024" fill="url(#keylight)"/>
  <rect width="1024" height="1024" fill="url(#cheek)"/>
  <rect width="1024" height="1024" fill="url(#vignette)"/>

  <!-- shadow cast by the band and tails on the hood -->
  <g fill="#6A0E04" opacity=".45" filter="url(#b18)" transform="translate(8 26)">
    <path d="{BAND}"/>{tail_shadow}<path d="{KNOT}"/>
  </g>
  <g fill="#5A0A02" opacity=".35" filter="url(#b6)" transform="translate(3 8)">
    <path d="{BAND}"/>{tail_shadow}
  </g>

  <!-- band -->
  <path d="{BAND}" fill="url(#band)"/>
  <path d="{BAND}" fill="url(#bandWrap)"/>
  <!-- folds gathering into the knot -->
  <g fill="none" stroke-linecap="round" filter="url(#b2)">
    <path d="M{XK-230} {KY-30} C {XK-160} {KY-30}, {XK-90} {KY-22}, {XK-40} {KY-12}" stroke="#000" stroke-opacity=".5" stroke-width="7"/>
    <path d="M{XK-226} {KY-38} C {XK-156} {KY-38}, {XK-88} {KY-30}, {XK-40} {KY-20}" stroke="#80849A" stroke-opacity=".28" stroke-width="4"/>
    <path d="M{XK-170} {KY+36} C {XK-120} {KY+32}, {XK-74} {KY+22}, {XK-40} {KY+10}" stroke="#000" stroke-opacity=".5" stroke-width="7"/>
    <path d="M{XK-166} {KY+28} C {XK-118} {KY+24}, {XK-74} {KY+14}, {XK-40} {KY+3}" stroke="#80849A" stroke-opacity=".24" stroke-width="4"/>
    <path d="M{XK+110} {KY-44} C {XK+90} {KY-34}, {XK+64} {KY-22}, {XK+40} {KY-12}" stroke="#000" stroke-opacity=".4" stroke-width="6"/>
  </g>
  <path d="{BAND_TOP_LINE}" fill="none" stroke="#A3A7B8" stroke-opacity=".55" stroke-width="5" filter="url(#b2)" transform="translate(0 4)"/>

  <!-- tails -->
  {tailB_svg}
  <path d="M{XK+4} {KY+60} C {XK+26} {KY+110}, {XK+10} {KY+180}, {XK+36} {KY+260}" fill="none" stroke="#80849A" stroke-opacity=".3" stroke-width="10" stroke-linecap="round" filter="url(#b6)"/>
  {tailA_svg}
  <path d="{TA_SHEEN}" fill="none" stroke="#8A8EA2" stroke-opacity=".35" stroke-width="10" stroke-linecap="round" filter="url(#b6)"/>

  <!-- knot -->
  <path d="{KNOT_SHADOW}" fill="#000" opacity=".55" filter="url(#b6)"/>
  <path d="{KNOT}" fill="url(#knot)"/>
  <g fill="none" stroke-linecap="round" filter="url(#b2)">
    <path d="M{XK-30} {KY-34} C {XK-16} {KY-50}, {XK+8} {KY-56}, {XK+26} {KY-48}" stroke="#B4B8CA" stroke-opacity=".55" stroke-width="6"/>
    <path d="M{XK+30} {KY-40} C {XK+14} {KY-6}, {XK+2} {KY+20}, {XK-26} {KY+44}" stroke="#000" stroke-opacity=".65" stroke-width="9"/>
    <path d="M{XK+22} {KY-46} C {XK+6} {KY-12}, {XK-8} {KY+14}, {XK-34} {KY+36}" stroke="#7E8296" stroke-opacity=".4" stroke-width="4"/>
    <path d="M{XK-40} {KY+8} C {XK-38} {KY+30}, {XK-26} {KY+48}, {XK-6} {KY+56}" stroke="#000" stroke-opacity=".4" stroke-width="6"/>
  </g>
  <!-- woven texture on all fabric -->
  <g clip-path="url(#fabric)">
    <rect width="1024" height="1024" fill="url(#twill)" opacity=".035"/>
    <rect width="1024" height="1024" filter="url(#grain)" opacity=".12" style="mix-blend-mode:overlay"/>
  </g>

  <!-- eye opening -->
  <g transform="translate(0 {DY})">
    <path d="{SLIT}" fill="none" stroke="#FFC685" stroke-opacity=".6" stroke-width="10" transform="translate(0 7)" filter="url(#b2)"/>
    <path d="{SLIT}" fill="none" stroke="#9A2608" stroke-opacity=".6" stroke-width="12" filter="url(#b2)"/>
    <path d="{SLIT}" fill="url(#skin)"/>
  </g>
  <g clip-path="url(#slit)">
    <path d="M0 0 H1024 V1024 H0 Z {SLIT}" transform="translate(0 {DY+28})" fill-rule="evenodd" fill="#7E2C0E" opacity=".6" filter="url(#b18)"/>
    <g fill="#6A3014" opacity=".28" filter="url(#b10)">
      {"".join(f'<ellipse cx="{x+4}" cy="{y+DY+12}" rx="{ER+2}" ry="{ERY+2}"/>' for x,y in EYES)}
    </g>
    {"".join(f'<ellipse cx="{x}" cy="{y+DY}" rx="{ER}" ry="{ERY}" fill="url(#eye)"/>' for x,y in EYES)}
    <g clip-path="url(#eyes)">
      <g fill="#5E6378" opacity=".55" filter="url(#b10)">
        {"".join(f'<ellipse cx="{x+10}" cy="{y+DY+ERY-4}" rx="{ER*0.7}" ry="18"/>' for x,y in EYES)}
      </g>
    </g>
    {"".join(f'<ellipse cx="{x+22}" cy="{y+DY-34}" rx="20" ry="23" fill="#fff"/><circle cx="{x-24}" cy="{y+DY+34}" r="7" fill="#fff" opacity=".65"/>' for x,y in EYES)}
  </g>

  <rect width="1024" height="1024" filter="url(#grain)" opacity=".08" style="mix-blend-mode:overlay"/>

  <path d="{TILE}" fill="none" stroke="url(#rimTop)" stroke-width="10"/>
  <path d="{TILE}" fill="none" stroke="url(#rimBottom)" stroke-width="12"/>
</g>
</svg>
'''
open(sys.argv[1], "w").write(svg)
