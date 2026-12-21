"""words.py audio/take.mp3 -> audio/take.words.json (faster-whisper small.en word timings)"""
import sys, json, subprocess, numpy as np
from faster_whisper import WhisperModel
src = sys.argv[1]
pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", src, "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                     capture_output=True, check=True).stdout
audio = np.frombuffer(pcm, np.float32)
segs, _ = WhisperModel("small.en", compute_type="int8").transcribe(audio, word_timestamps=True)
words = [{"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)} for s in segs for w in s.words]
json.dump(words, open(src.rsplit(".", 1)[0] + ".words.json", "w"))
print(" ".join(f"{i}:{w['w']}" for i, w in enumerate(words)))
