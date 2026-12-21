# Re-time the v3 cold open onto the faster v4 voice without changing anything else.
# Reads the v3 files kept in drafts/v3/ and assets/voice/vo-timing.json (from tools/build-vo.py), writes index.html
# and compositions/. Every time in v3 is mapped through f: piecewise linear between the two voices' speech
# segments, so each word-anchored event stays on its word. The intro clip (s7) keeps its own timing and starts
# 0.116 s before "That's why...", as in v3. Each scene's v3 timeline is played through a warp (its local [v3, v4] knots).
# The music becomes one clip whose drop lands on the first cut and whose climax lands on the intro (12 bars apart),
# then the song's last bar. Run tools/build-vo.py first, then this, then the carve (see SPEC.md).
import json, re

T = json.load(open('assets/voice/vo-timing.json'))
OLD, NEW = T['v3'], T['segments']
INTRO_OLD = 32.67
INTRO_NEW = round(NEW[20][0] - (OLD[20][0] - INTRO_OLD), 3)  # part 20 is "That's why we built TestNinja."
INTRO_DUR = 5.73
BAR = 60 / 105 * 4
DROP_MEDIA, CLIMAX_MEDIA, ENDING_MEDIA = 13.76, 13.76 + 12 * BAR, 57.19

knots = [(0.0, 0.0)]
for (os_, oe), (ns, ne) in zip(OLD, NEW):
    if oe > INTRO_OLD:
        break
    knots += [(os_, ns), (oe, ne)]
knots.append((INTRO_OLD, INTRO_NEW))


def f(t):
    if t >= INTRO_OLD:
        return t - INTRO_OLD + INTRO_NEW
    for (o0, n0), (o1, n1) in zip(knots, knots[1:]):
        if o0 <= t <= o1:
            return n0 if o1 == o0 else n0 + (t - o0) * (n1 - n0) / (o1 - o0)
    return t


r3 = lambda x: f'{x:.3f}'.rstrip('0').rstrip('.')
src = open('drafts/v3/index.html').read()
out = src

# Scene hosts.
hosts = re.findall(r'<div id="(s\w+)" data-composition-id="\1" data-composition-src="compositions/([\w-]+\.html)" data-start="([\d.]+)" data-duration="([\d.]+)"', src)
warps = {}
for sid, file, start, dur in hosts:
    s0, d0 = float(start), float(dur)
    if sid == 's7':
        ns, nd = INTRO_NEW, INTRO_DUR
    else:
        ns, nd = f(s0), f(s0 + d0) - f(s0)
        local = [(0.0, 0.0)] + [(o - s0, f(o) - ns) for o, _ in knots if s0 < o < s0 + d0] + [(d0, nd)]
        warps[file] = [[round(a, 4), round(b, 4)] for a, b in local]
    out = out.replace(f'data-composition-src="compositions/{file}" data-start="{start}" data-duration="{dur}"',
                      f'data-composition-src="compositions/{file}" data-start="{r3(ns)}" data-duration="{r3(nd)}"')
END = INTRO_NEW + INTRO_DUR
out = re.sub(r'(id="root" data-composition-id="main" data-start="0" data-duration=")[\d.]+', lambda m: m.group(1) + r3(END), out)

# Voice.
voice_end = NEW[-1][1]
out = re.sub(r'(<audio id="vo" class="clip" src="assets/voice/vo.wav" data-start="0" data-duration=")[\d.]+', lambda m: m.group(1) + r3(voice_end), out)

# Sound effects: keep each hit one frame after its picture (map the hit, not the file start).
PEAK = {'pop': 0.12, 'click-soft': 0.073, 'whoosh': 0.162, 'whoosh-short': 0.162, 'notification': 0.229, 'ping': 0.324}
def sfx(m):
    name, start = m.group(2), float(m.group(3))
    return f'{m.group(1)}{r3(f(start + PEAK[name]) - PEAK[name])}"'
out = re.sub(r'(<audio id="sfx-[\w-]+" class="clip" src="assets/sfx/([\w-]+)\.mp3" data-start=")([\d.]+)"', sfx, out)

# Music: one clip (drop on the first cut, climax on the intro), then the song's last bar.
cut = f(2.95)
assert abs((INTRO_NEW - cut) - 12 * BAR) < 0.02, (INTRO_NEW - cut)
edit = INTRO_NEW + BAR
m1_dur = edit + 0.02
lane = [(0, 0.8), (cut - 0.1, 0.8), (cut, 0.6), (INTRO_NEW - 0.02, 0.6), (INTRO_NEW + 0.03, 0.65),
        (voice_end + 0.05, 0.65), (voice_end + 0.4, 0.85), (m1_dur, 0.85)]
lane_json = json.dumps({'version': 1, 'lanes': [{'target': 'volume', 'points': [{'t': round(t, 3), 'v': v} for t, v in lane]}]}, separators=(',', ':')).replace('"', '&quot;')
music = (
    '      <!-- Music: the user\'s "Afro Wave Dynamics" (105 BPM, bar 2.2857 s), cut on downbeats into two clips:\n'
    f'           1. from {DROP_MEDIA - cut:.3f} s: the build, its drop (13.76 s) on the first cut at {cut:.2f}, groove A, the melodic part,\n'
    f'              and the climax (41.19 s, 12 bars later) on the intro at {INTRO_NEW:.2f};\n'
    '           2. the song\'s own last bar and ending (57.19 s), resolving under the closing line.\n'
    '           Bed at 0.6 under the voice, carved (strength 0.4) so it dips only while Mike speaks and only in his bands; 0.85 under the intro\'s music-only part. -->\n'
    f'      <audio id="music-1" class="clip" src="assets/music/afro-wave.mp3" data-start="0" data-duration="{m1_dur:.3f}" data-media-start="{DROP_MEDIA - cut:.3f}" data-volume="1" data-fade-out="0.04" data-track-index="11" data-automation="{lane_json}"></audio>\n'
    f'      <audio id="music-2" class="clip" src="assets/music/afro-wave.mp3" data-start="{edit - 0.02:.3f}" data-duration="2.86" data-media-start="{ENDING_MEDIA - 0.02:.2f}" data-volume="0.85" data-fade-in="0.04" data-fade-out="0.3" data-track-index="13"></audio>\n'
)
out = re.sub(r'      <!-- Music:.*?</audio>\n(?:      <audio id="music-\d".*?</audio>\n)*', lambda m: music, out, flags=re.S)
assert out.count('id="music-') == 2, out.count('id="music-')
open('index.html', 'w').write(out)

# Scenes: play each v3 timeline through its warp.
for file, w in warps.items():
    s = open(f'drafts/v3/{file}').read()
    sid = re.search(r'window\.__timelines\["(\w+)"\] = tl;', s).group(1)
    code = (
        '      // v4 speed-up (tools/retime.py): play this v3 timeline on the faster voice. Knots are [v3, v4] local seconds.\n'
        f'      const WARP = {json.dumps(w)};\n'
        '      const warped = gsap.timeline({ paused: true });\n'
        '      for (let i = 1; i < WARP.length; i++) {\n'
        '        const [o0, n0] = WARP[i - 1], [o1, n1] = WARP[i];\n'
        '        warped.fromTo(tl, { time: o0 }, { time: o1, duration: n1 - n0, ease: "none", immediateRender: false }, n0);\n'
        '      }\n'
        f'      window.__timelines["{sid}"] = warped;'
    )
    s = s.replace(f'      window.__timelines["{sid}"] = tl;', code)
    open(f'compositions/{file}', 'w').write(s)
open('compositions/s7-intro.html', 'w').write(open('drafts/v3/s7-intro.html').read())

print(f'cut {cut:.3f}  intro {INTRO_NEW:.3f}  end {END:.3f}  voice end {voice_end:.3f}  music edit {edit:.3f}')
print('"TestNinja" vs paper cut: v3', round(33.72 - INTRO_OLD, 3), 'v4', round(f(33.72) if 33.72 < INTRO_OLD else NEW[20][0] + (33.72 - OLD[20][0]) * (NEW[20][1] - NEW[20][0]) / (OLD[20][1] - OLD[20][0]) - INTRO_NEW, 3))
for sid, file, start, dur in hosts:
    print(sid, 'v3', start, dur)
