"""Assemble Act 1 from the processed takes (cuts/) and the narration (audio/vo-raw.mp3).

Each beat is a list of (take, start, end, speed) pieces cut to the beat's length; the beat's
narration line starts 0.3 s in. Music: the cold open's track, quietly, under everything.
usage: python3 tools/build.py   ->  renders/act1-roughcut.mp4
"""
import os, subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CUTS, OUT = f"{ROOT}/cuts", f"{ROOT}/renders"
VO = f"{ROOT}/audio/vo-raw.mp3"
MUSIC = f"{ROOT}/../cold-open/assets/music/afro-wave.mp3"

# (beat, seconds, narration line start-end in vo-raw.mp3, pieces)
BEATS = [
    ("A1", 10, (0.00, 6.86), [("T1", 0.5, 4.0, 1), ("T1", 18, 28, 3.3), ("T1", 60, 70, 3.3)]),
    ("A2", 8, (7.27, 10.71), [("T1", 95, 175, 10)]),
    ("A3", 10, (11.13, 15.30), [("T3", 8, 24, 4), ("T3b", 3, 27, 4)]),
    ("A4", 6, (15.74, 18.17), [("T4", 8, 28, 6.7), ("T56", 140, 152, 4)]),
    ("A5", 12, (18.56, 23.72), [("T56", 78, 90, 3), ("T56", 109, 121, 3), ("T56", 124, 133, 2.25)]),
    ("A6", 8, (24.12, 27.31), [("T56", 0, 6, 1.5), ("T56", 16, 40, 6)]),
    ("A7", 6, (27.74, 30.14), [("T7", 0, 21, 3.5)]),
    ("A8", 10, (30.51, 34.75), [("T8", 30, 48, 4.5), ("T8", 62, 90, 7), ("T8", 176, 200, 12)]),
    ("B1", 9, (35.18, 40.71), [("T9", 2, 20, 4.5), ("T9", 62, 82, 4)]),
    ("B2", 7, (41.04, 44.31), [("T9", 85, 140, 7.86)]),
    ("B3", 6, (44.73, 47.74), [("T9", 160, 226, 11)]),
    ("B4", 5, (48.17, 50.64), [("T9", 240, 258, 3.6)]),
    ("C1", 7, (51.13, 55.02), [("C1", 0, 28, 4)]),
    ("C2", 5, (55.40, 56.94), [("C2", 13, 43, 6)]),
    ("C3", 8, (57.28, 59.56), [("C3", 10, 80, 8.75)]),
]


def run(args):
    subprocess.run(args, check=True)


def main():
    os.makedirs(OUT, exist_ok=True)
    tmp = f"{OUT}/.parts"
    os.makedirs(tmp, exist_ok=True)
    parts, t = [], 0.0
    delays = []
    for name, secs, (a, b), pieces in BEATS:
        inputs, chains = [], []
        for i, (take, s, e, speed) in enumerate(pieces):
            inputs += ["-ss", f"{s}", "-to", f"{e}", "-i", f"{CUTS}/{take}.mp4"]
            chains.append(f"[{i}:v]setpts=(PTS-STARTPTS)/{speed},fps=30,format=yuv420p[v{i}]")
        joined = "".join(f"[v{i}]" for i in range(len(pieces)))
        graph = ";".join(chains) + f";{joined}concat=n={len(pieces)}:v=1:a=0,trim=0:{secs}," \
            f"tpad=stop_mode=clone:stop_duration={secs},trim=0:{secs},setpts=PTS-STARTPTS[out]"
        part = f"{tmp}/{name}.mp4"
        run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph,
             "-map", "[out]", "-c:v", "libx264", "-crf", "17", "-preset", "fast", "-an", part])
        parts.append(part)
        delays.append((a, b, t + 0.3))
        t += secs
    with open(f"{tmp}/list.txt", "w") as f:
        f.writelines(f"file '{p}'\n" for p in parts)
    video = f"{tmp}/video.mp4"
    run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i",
         f"{tmp}/list.txt", "-c", "copy", video])
    # Narration: each line moved to its beat. Music: groove from 13.76 s, quiet, faded.
    vo_chains = [f"[1:a]atrim={a}:{b},asetpts=PTS-STARTPTS,adelay={int(d*1000)}|{int(d*1000)}[l{i}]"
                 for i, (a, b, d) in enumerate(delays)]
    mix = "".join(f"[l{i}]" for i in range(len(delays)))
    graph = (";".join(vo_chains) + f";{mix}amix=inputs={len(delays)}:normalize=0,volume=1.0[vo];"
             f"[2:a]atrim=13.76:{13.76 + t},asetpts=PTS-STARTPTS,volume=0.13,"
             f"afade=t=in:d=1.5,afade=t=out:st={t - 2.5}:d=2.5[mu];"
             "[vo][mu]amix=inputs=2:normalize=0,loudnorm=I=-16:TP=-1.5[a]")
    out = f"{OUT}/act1-roughcut.mp4"
    run(["ffmpeg", "-loglevel", "error", "-y", "-i", video, "-i", VO, "-stream_loop", "-1",
         "-i", MUSIC, "-filter_complex", graph, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
         "-c:a", "aac", "-b:a", "192k", "-shortest", out])
    print(out, round(t, 1), "s")


if __name__ == "__main__":
    main()
