"""speedup.py F: the finished cut played F times faster. Picture and narration speed up together (voice pitch kept),
the music bed stays at its own tempo, re-mixed like mix.py.  usage: python3 tools/speedup.py 1.1  ->  part1.mp4
"""
import json, os, subprocess, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, f"{ROOT}/tools")
import mix
F = float(sys.argv[1])
src_video = f"{ROOT}/renders/part1-video.mp4"
fast = f"{ROOT}/renders/part1-video-fast.mp4"
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", src_video, "-vf", f"setpts=PTS/{F},fps=30", "-c:v", "libx264",
                "-crf", "16", "-preset", "medium", "-pix_fmt", "yuv420p", fast], check=True)
plan = json.load(open(f"{ROOT}/renders/part1-vo.json"))
os.makedirs(f"{ROOT}/audio/lines-fast", exist_ok=True)
for lid in {l for l, _ in plan["vo"]}:
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", f"{ROOT}/audio/lines/{lid}.wav", "-af", f"atempo={F}",
                    f"{ROOT}/audio/lines-fast/{lid}.wav"], check=True)
T = round(plan["duration"] / F, 2)
json.dump({"duration": T, "vo": [(l, round(t / F, 3)) for l, t in plan["vo"]]}, open(f"{ROOT}/renders/part1-vo-fast.json", "w"))
print(fast, T)
