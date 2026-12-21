"""Mix Part 1: narration lines at the times cut.py wrote (renders/part2-vo.json), the cold open's music underneath
(groove section, quiet, ducked under the voice), levelled to -16 LUFS, muxed with the picture.
usage: python3 tools/mix.py [tag]   ->  part1.mp4 (or renders/part1<tag>.mp4)
"""
import json, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MUSIC = f"{ROOT}/../../cold-open/assets/music/afro-wave.mp3"
MUSIC_FROM = 13.76  # groove A starts here (cold-open SPEC)
LOOP = 20 * 2.285714  # groove A, melodic part and climax: 20 bars at 105 BPM, ends before the song's last bar


def music_bed(T):
    """Repeat the 20-bar section on the bar line, so the bed never falls back to the song's silent intro."""
    bed = f"{ROOT}/renders/music-bed.wav"
    n = int(T // LOOP) + 2
    parts = "".join(f"[1:a]atrim={MUSIC_FROM}:{MUSIC_FROM + LOOP + 0.06},asetpts=PTS-STARTPTS[p{i}];" for i in range(n))
    chain, last = parts, "p0"
    for i in range(1, n):
        chain += f"[{last}][p{i}]acrossfade=d=0.06:c1=tri:c2=tri[x{i}];"
        last = f"x{i}"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-i", MUSIC,
                    "-filter_complex", chain.rstrip(";").replace(f"[{last}]", "") if False else chain + f"[{last}]anull[o]",
                    "-map", "[o]", "-ar", "48000", "-t", f"{T + 1}", bed], check=True)
    return bed


SPEED = float(os.environ.get("SPEED", "1.07"))  # whole-video speed-up: picture and voice together (pitch kept), music untouched


def main():
    tag = sys.argv[1] if len(sys.argv) > 1 else ""
    plan = json.load(open(f"{ROOT}/renders/part2-vo{tag}.json"))
    video = f"{ROOT}/renders/part2-video{tag}.mp4"
    out = f"{ROOT}/part2.mp4" if not tag else f"{ROOT}/renders/part2{tag}.mp4"
    T = round(plan["duration"] / SPEED, 3)
    inputs = ["-i", video, "-i", music_bed(T)]
    chains, labels = [], []
    for i, (lid, at) in enumerate(plan["vo"]):
        inputs += ["-i", f"{ROOT}/audio/lines/{lid}.wav"]
        ms = int(at / SPEED * 1000)
        chains.append(f"[{i + 2}:a]aresample=48000,atempo={SPEED},adelay={ms}|{ms},apad[v{i}]")
        labels.append(f"[v{i}]")
    n = len(labels)
    graph = ";".join(chains) + f";{''.join(labels)}amix=inputs={n}:normalize=0:duration=longest," \
        f"atrim=0:{T},asplit=2[vo][key];" \
        f"[1:a]atrim=0:{T},asetpts=PTS-STARTPTS,aresample=48000,volume=0.14," \
        f"afade=t=in:d=1.2,afade=t=out:st={T - 3}:d=3[mu];" \
        f"[mu][key]sidechaincompress=threshold=0.02:ratio=6:attack=40:release=600[duck];" \
        f"[vo][duck]amix=inputs=2:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=9[a];[0:v]setpts=PTS/{SPEED},fps=30[v]"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[v]",
                    "-map", "[a]", "-c:v", "libx264", "-crf", "16", "-preset", "slow", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-t", f"{T}", out], check=True)
    print(out, T)


if __name__ == "__main__":
    main()
