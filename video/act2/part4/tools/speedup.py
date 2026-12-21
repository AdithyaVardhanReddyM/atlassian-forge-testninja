"""Play the finished Part 4 cut a little faster without re-editing it.

The picture (renders/part4-video.mp4) is sped up by K; every narration line is sped up by K too (pitch kept) and
placed at its time / K; the music bed is laid again at its normal tempo, so it does not sound sped up. Levelled like
mix.py (one measured gain plus a limiter).  usage: python3 tools/speedup.py [K]   ->  part4.mp4
"""
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mix import music_bed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    k = float(sys.argv[1]) if len(sys.argv) > 1 else 1.07
    plan = json.load(open(f"{ROOT}/renders/part4-vo.json"))
    video = f"{ROOT}/renders/part4-video.mp4"
    T = round(plan["duration"] / k, 3)
    fast = f"{ROOT}/renders/part4-video-fast.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", video, "-vf", f"setpts=PTS/{k},fps=30", "-an",
                    "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p", "-t", f"{T}", fast],
                   check=True)
    inputs = ["-i", music_bed(T)]
    chains, labels = [], []
    for i, (lid, at) in enumerate(plan["vo"]):
        inputs += ["-i", f"{ROOT}/audio/lines/{lid}.wav"]
        ms = int(at / k * 1000)
        chains.append(f"[{i + 1}:a]aresample=48000,atempo={k},adelay={ms}|{ms},apad[v{i}]")
        labels.append(f"[v{i}]")
    graph = ";".join(chains) + f";{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest," \
        f"atrim=0:{T},asplit=2[vo][key];" \
        f"[0:a]atrim=0:{T},asetpts=PTS-STARTPTS,aresample=48000,volume=0.14," \
        f"afade=t=in:d=1.2,afade=t=out:st={T - 2}:d=2[mu];" \
        f"[mu][key]sidechaincompress=threshold=0.02:ratio=6:attack=40:release=600[duck];" \
        f"[vo][duck]amix=inputs=2:normalize=0[a]"
    raw = f"{ROOT}/renders/mix-raw-fast.wav"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[a]",
                    "-t", f"{T}", raw], check=True)
    meas = subprocess.run(["ffmpeg", "-hide_banner", "-i", raw, "-af", "ebur128", "-f", "null", "-"],
                          capture_output=True, text=True).stderr
    I = float([ln for ln in meas.splitlines() if ln.strip().startswith("I:")][-1].split()[1])
    out = f"{ROOT}/part4.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", fast, "-i", raw, "-filter_complex",
                    f"[1:a]volume={-16.0 - I:.2f}dB,alimiter=limit=0.84:attack=5:release=50:level=false[a]",
                    "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{T}", out],
                   check=True)
    print(out, T)


if __name__ == "__main__":
    main()
