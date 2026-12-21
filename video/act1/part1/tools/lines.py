"""Cut the narration take (audio/take-b.mp3, ElevenLabs "Mike", eleven_v4) into one clip per line, using the word
timings in audio/take-b.words.json, sped up a little like the cold open. Writes audio/lines/<id>.wav and
audio/lines.json ({id: seconds}).  usage: python3 tools/lines.py
"""
import json, os, subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = f"{ROOT}/audio"
TEMPO = 1.15
CAP = 0.30  # longest pause kept between two words (take seconds); longer pauses are shortened from the middle
LINES = [("intro1", 0, 12), ("stay", 33, 38), ("pr", 50, 57),
         ("trigger", 58, 78), ("flex", 101, 111), ("back", 112, 117), ("bug", 118, 128),
         ("new", 148, 155), ("gate", 156, 168), ("expected", 177, 186),
         ("recording", 187, 195), ("analysis", 196, 206), ("api", 207, 222), ("line", 223, 238), ("spec", 239, 251),
         ("visual", 252, 262), ("a11y", 263, 270), ("rerun", 271, 280), ("browsers", 281, 291), ("safari", 292, 300),
         ("currency", 309, 319), ("links", 323, 346), ("fix", 347, 351), ("retest", 352, 364),
         ("approve", 365, 373), ("merged", 374, 383), ("outro", 390, 403),
         # second take (audio/take-d.mp3), 20 Dec: longer intro, ticket, live link, comment, Jira, countries, Confluence
         ("intro2", 0, 21, "d"), ("intro3", 22, 46, "d"), ("ticket", 47, 95, "d"), ("sandbox", 96, 125, "d"),
         ("comment", 126, 172, "d"), ("jira", 173, 193, "d"), ("places", 194, 233, "d"),
         ("rep1", 234, 245, "d"), ("rep2", 246, 248, "d"), ("rep3", 249, 254, "d"), ("rep4", 255, 265, "d"),
         ("playback", 0, 21, "e2")]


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
