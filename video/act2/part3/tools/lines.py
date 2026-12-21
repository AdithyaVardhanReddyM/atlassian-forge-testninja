"""Cut the narration takes (audio/take-a.mp3 and take-b.mp3, ElevenLabs "Mike", eleven_v4) into one clip per line.

Word timings come from audio/take-*.words.json (faster-whisper). Each line is one or more word ranges of a take.
Cleanup, decided from the audio itself rather than the word timings (which can be off by a syllable):
- pauses: any stretch quieter than SIL_DB longer than CAP is shortened to CAP, cut in its middle with short fades;
- breaths: noisy (spectrally flat), quiet frames between words are turned down by BREATH_DB;
- a high-pass at 70 Hz and a light FFT denoise on the take.
Then the line is sped up by TEMPO (MCP lines by FAST). Writes audio/lines/<id>.wav, audio/lines.json ({id: seconds})
and audio/lines-words.json ({id: [[word, seconds into the clip], ...]}).  usage: python3 tools/lines.py
"""
import json, os, subprocess
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = f"{ROOT}/audio"
SR = 48000
TEMPO, FAST = 1.2, 1.27
CAP = 0.22          # longest pause kept (take seconds)
SIL_DB = -40.0      # a 10 ms frame quieter than this is silence
BREATH_DB = -22.0   # how far breaths are turned down
GAIN = {"a": 0.0, "b": -1.2}  # take-b is a little louder than take-a
R = lambda *r: list(r)
LINES = [("chap", R((0, 23))), ("ticket", R((24, 42))), ("pr", R((43, 49))), ("askcard", R((50, 83))),
         ("ask", R((84, 104))), ("yes", R((105, 111))), ("written", R((112, 125))), ("guide", R((126, 154))),
         ("signin", R((155, 194))), ("status1", R((0, 28)), "b"), ("status2", R((29, 48)), "b"), ("failcard", R((228, 241))), ("fail", R((242, 258))),
         ("logs", R((259, 279))), ("seen", R((280, 300))), ("code", R((301, 310))), ("bug", R((311, 326))),
         ("known", R((327, 366))),
         ("mcpcard", R((375, 397)), "a", FAST), ("agent1", R((398, 407)), "a", FAST),
         ("agent2", R((418, 429)), "a", FAST), ("agent3", R((430, 439), (442, 445)), "a", FAST),
         ("accept", R((446, 464))), ("byhand", R((465, 509))), ("validator", R((510, 535))),
         ("approve", R((536, 546))), ("activity", R((547, 577))), ("lozenge", R((578, 588))),
         ("mods", R((49, 94)), "b"), ("check", R((638, 666))), ("checkres", R((667, 696))), ("byline", R((697, 719)))]

_cache = {}


def load(take):
    if take not in _cache:
        pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", f"{A}/take-{take}.mp3", "-af",
                              f"highpass=f=70,afftdn=nr=8:nf=-50,volume={GAIN[take]}dB", "-ac", "1", "-ar", str(SR),
                              "-f", "f32le", "-"], capture_output=True, check=True).stdout
        _cache[take] = (np.frombuffer(pcm, np.float32).copy(), json.load(open(f"{A}/take-{take}.words.json")))
    return _cache[take]


def span(w, a, b):
    s = max(0.0, w[a]["s"] - 0.08)
    if a > 0:
        s = max(s, w[a - 1]["e"] + 0.02)
    e = w[b]["e"] + 0.18
    if b + 1 < len(w):
        e = min(e, w[b + 1]["s"] - 0.03)
    return s, e


def frames(x):
    """10 ms frames: level (dB) and spectral flatness."""
    n = 480
    k = len(x) // n
    f = x[:k * n].reshape(k, n)
    db = 20 * np.log10(np.sqrt((f ** 2).mean(1)) + 1e-9)
    P = np.abs(np.fft.rfft(f * np.hanning(n), axis=1)) ** 2 + 1e-12
    flat = np.exp(np.log(P).mean(1)) / P.mean(1)
    return db, flat


def ramp_gain(mask_db, n=480, smooth=0.012):
    """Per-sample gain from a per-frame dB array, smoothed so there are no steps."""
    g = np.repeat(10 ** (mask_db / 20), n)
    k = int(smooth * SR)
    return np.convolve(g, np.ones(k) / k, mode="same")


def clip(take, ranges):
    """The line's samples, cleaned, plus a function from take time to seconds into the (pre-tempo) clip."""
    x, w = load(take)
    out, marks, t_out = [], [], 0.0
    for a, b in ranges:
        s, e = span(w, a, b)
        seg = x[int(s * SR):int(e * SR)].copy()
        db, flat = frames(seg)
        # breaths: flat, quiet frames that fall between words
        att = np.zeros_like(db)
        for i in range(a, b):
            g0, g1 = w[i]["e"] + 0.03 - s, w[i + 1]["s"] - 0.03 - s
            for f in range(max(0, int(g0 * 100)), min(len(db), int(g1 * 100))):
                if flat[f] > 0.07 and db[f] < -24:
                    att[f] = BREATH_DB
        seg[:len(att) * 480] *= ramp_gain(att)[:len(att) * 480]
        # long pauses: silent runs over CAP, shortened from the middle
        sil = db < SIL_DB
        cuts, f = [], 0
        while f < len(sil):
            if sil[f]:
                g = f
                while g < len(sil) and sil[g]:
                    g += 1
                if (g - f) / 100 > CAP and f > 0 and g < len(sil):
                    mid = (f + g) / 200
                    cuts.append((mid - ((g - f) / 100 - CAP) / 2, mid + ((g - f) / 100 - CAP) / 2))
                f = g
            else:
                f += 1
        keep, cur = [], 0.0
        for c0, c1 in cuts:
            keep.append((cur, c0)); cur = c1
        keep.append((cur, len(seg) / SR))
        fade = int(0.008 * SR)
        for p0, p1 in keep:
            piece = seg[int(p0 * SR):int(p1 * SR)].copy()
            if len(piece) > 2 * fade:
                piece[:fade] *= np.linspace(0, 1, fade); piece[-fade:] *= np.linspace(1, 0, fade)
            out.append(piece)
        marks.append((s, e, t_out, cuts))
        t_out += sum(p1 - p0 for p0, p1 in keep)
        if (a, b) != ranges[-1]:
            out.append(np.zeros(int(0.12 * SR), np.float32)); t_out += 0.12

    def where(t, k):
        s, e, base, cuts = marks[k]
        r = min(max(t - s, 0.0), e - s)
        return base + r - sum(min(r, c1) - c0 for c0, c1 in cuts if r > c0)
    y = np.concatenate(out)
    n = min(len(y), int(0.02 * SR)); y[:n] *= np.linspace(0, 1, n)
    n = min(len(y), int(0.06 * SR)); y[-n:] *= np.linspace(1, 0, n)
    return y, where, w


def main():
    os.makedirs(f"{A}/lines", exist_ok=True)
    out, words = {}, {}
    for lid, ranges, *rest in LINES:
        take = rest[0] if rest else "a"
        tempo = rest[1] if len(rest) > 1 else TEMPO
        y, where, w = clip(take, ranges)
        dst = f"{A}/lines/{lid}.wav"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-",
                        "-af", f"atempo={tempo}", "-ar", "48000", "-ac", "1", dst], input=y.tobytes(), check=True)
        out[lid] = round(len(y) / SR / tempo, 3)
        words[lid] = [[x["w"], round(where(x["s"], k) / tempo, 3)] for k, (a, b) in enumerate(ranges)
                      for x in w[a:b + 1]]
    json.dump(out, open(f"{A}/lines.json", "w"), indent=1)
    json.dump(words, open(f"{A}/lines-words.json", "w"))
    print(len(out), "lines,", round(sum(out.values()), 1), "s of speech")


if __name__ == "__main__":
    main()
