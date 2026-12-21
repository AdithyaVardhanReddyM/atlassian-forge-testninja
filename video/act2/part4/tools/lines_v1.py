"""Cut the narration take (audio/take-a.mp3, ElevenLabs "Mike", eleven_v4) into one clip per line, using the word
timings in audio/take-a.words.json, sped up a little like the cold open. Writes audio/lines/<id>.wav and
audio/lines.json ({id: seconds}).  usage: python3 tools/lines.py
"""
import json, os, subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
A = f"{ROOT}/audio"
TEMPO = 1.12
LINES = [("chap", 0, 34), ("beyond", 35, 62), ("spec", 63, 89), ("explore", 90, 116), ("diff", 117, 148),
         ("kept1", 149, 154), ("kept2", 158, 166), ("run3", 167, 184), ("suitepage", 185, 204), ("xcard", 205, 221), ("explorers", 222, 259),
         ("live", 260, 287), ("map", 288, 306), ("problems", 307, 341), ("gift", 342, 351), ("gaps", 352, 383),
         ("covtests", 384, 396), ("report", 397, 421), ("dash", 422, 433), ("jcard", 434, 439), ("request", 440, 469),
         ("repro", 470, 483), ("reproduced", 484, 510), ("bug", 511, 530), ("fixpr", 531, 546), ("fixres", 547, 571),
         ("reply", 572, 588), ("notes", 589, 608), ("portal", 609, 616), ("notrepro", 617, 634), ("scard", 635, 641),
         ("setup", 642, 669), ("outro", 670, 680)]


def main():
    os.makedirs(f"{A}/lines", exist_ok=True)
    out, words = {}, {}
    for lid, a, b, *tk in LINES:
        take = f"take-{tk[0] if tk else 'a'}"
        w = json.load(open(f"{A}/{take}.words.json"))
        s = max(0.0, w[a]["s"] - 0.08)
        if a > 0:
            s = max(s, w[a - 1]["e"] + 0.02)
        e = w[b]["e"] + 0.18
        if b + 1 < len(w):
            e = min(e, w[b + 1]["s"] - 0.03)
        dst = f"{A}/lines/{lid}.wav"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", f"{A}/{take}.mp3", "-af",
                        f"atrim={s:.3f}:{e:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,areverse,afade=t=in:d=0.06,"
                        f"areverse,atempo={TEMPO}", "-ar", "48000", "-ac", "1", dst], check=True)
        out[lid] = round((e - s) / TEMPO, 3)
        words[lid] = [[x["w"], round((x["s"] - s) / TEMPO, 3)] for x in w[a:b + 1]]
    json.dump(out, open(f"{A}/lines.json", "w"), indent=1)
    json.dump(words, open(f"{A}/lines-words.json", "w"))
    print(len(out), "lines,", round(sum(out.values()), 1), "s of speech")


if __name__ == "__main__":
    main()
