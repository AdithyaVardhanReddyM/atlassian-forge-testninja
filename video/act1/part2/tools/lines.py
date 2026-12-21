"""Cut the narration take (audio/take-b.mp3, ElevenLabs "Mike", eleven_v4) into one clip per line, using the word
timings in audio/take-b.words.json, sped up a little like the cold open. Writes audio/lines/<id>.wav and
audio/lines.json ({id: seconds}).  usage: python3 tools/lines.py
"""
import json, os, subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = f"{ROOT}/audio"
TEMPO = 1.15
CAP = 0.30  # longest pause kept between two words (take seconds); longer ones are shortened from the middle
LINES = [("chap", 0, 15), ("ticket", 16, 46), ("pr", 47, 54), ("check", 55, 67), ("build", 68, 87),
         ("comment", 88, 122), ("gate", 123, 144), ("jira", 145, 156), ("new", 157, 175), ("live", 176, 190),
         ("phones", 191, 224), ("keyboard", 225, 249), ("cent", 250, 274), ("table", 275, 286), ("bb", 287, 320),
         ("ai", 321, 372), ("ai_n", 373, 378), ("ai_es", 379, 388), ("ai_jb", 389, 404), ("mods", 405, 457),
         ("rovo1", 458, 473), ("rovo1b", 474, 489), ("rovo2", 490, 510), ("rovo3", 511, 537),
         ("rel1", 538, 545), ("rel2", 546, 548), ("rel3", 549, 550), ("rel4", 551, 557),
         ("approvals", 558, 567)]


def main():
    os.makedirs(f"{A}/lines", exist_ok=True)
    out, words = {}, {}
    for lid, a, b, *tk in LINES:
        take = f"take-{tk[0] if tk else 'b'}"
        w = json.load(open(f"{A}/{take}.words.json"))
        s = max(0.0, w[a]["s"] - 0.08)
        if a > 0:
            s = max(s, w[a - 1]["e"] + 0.02)
        e = w[b]["e"] + 0.18
        if b + 1 < len(w):
            e = min(e, w[b + 1]["s"] - 0.03)
        # pieces of the take to keep: long pauses between words are cut down to CAP
        pieces, cur = [], s
        for i in range(a, b):
            g = w[i + 1]["s"] - w[i]["e"]
            if g > CAP:
                pieces.append((cur, w[i]["e"] + CAP / 2)); cur = w[i + 1]["s"] - CAP / 2
        pieces.append((cur, e))
        removed = lambda t: sum(max(0.0, min(t, q0) - p1) for (_, p1), (q0, _) in zip(pieces, pieces[1:]))
        n = len(pieces)
        fc = "".join(f"[0:a]atrim={p0:.3f}:{p1:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.012,areverse,"
                     f"afade=t=in:d=0.012,areverse[p{k}];" for k, (p0, p1) in enumerate(pieces))
        fc += "".join(f"[p{k}]" for k in range(n)) + f"concat=n={n}:v=0:a=1,afade=t=in:d=0.02,areverse,afade=t=in:d=0.06," \
              f"areverse,atempo={TEMPO}[o]"
        dst = f"{A}/lines/{lid}.wav"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", f"{A}/{take}.mp3", "-filter_complex", fc, "-map", "[o]",
                        "-ar", "48000", "-ac", "1", dst], check=True)
        kept = sum(p1 - p0 for p0, p1 in pieces)
        out[lid] = round(kept / TEMPO, 3)
        words[lid] = [[x["w"], round((x["s"] - s - removed(x["s"])) / TEMPO, 3)] for x in w[a:b + 1]]
    json.dump(out, open(f"{A}/lines.json", "w"), indent=1)
    json.dump(words, open(f"{A}/lines-words.json", "w"))
    print(len(out), "lines,", round(sum(out.values()), 1), "s of speech")


if __name__ == "__main__":
    main()
