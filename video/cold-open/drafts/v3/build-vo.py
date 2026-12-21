# Build the cold open's narration: Mike take B's opening line (clearer "Easenook") + take A from "A coding agent",
# with the tickets line (take B) inserted after "The order goes to Work.",
# sentence pauses tightened, then sped to 1.12x (pitch kept) and levelled. Writes assets/voice/vo.wav.
import subprocess, re

A = 'assets/voice/mike-a.mp3'
OPEN = 'assets/voice/mike-open-b.mp3'
TICKETS = 'assets/voice/mike-tickets-b.mp3'  # "Within hours, support tickets pile up." (v3)
P1, P2 = 0.45, 0.787  # source-time pauses around the tickets line; P2 tunes when the intro lands (see SPEC)

def silences(path, db=-38, d=0.18):
    out = subprocess.run(['ffmpeg', '-hide_banner', '-i', path, '-af', f'silencedetect=noise={db}dB:d={d}', '-f', 'null', '-'], capture_output=True, text=True).stderr
    s = [float(x) for x in re.findall(r'silence_start: ([0-9.]+)', out)]
    e = [float(x) for x in re.findall(r'silence_end: ([0-9.]+)', out)]
    return list(zip(s, e))

# Target pause (s) after each sentence-ending silence in take A, by the silence's start time.
TARGET = {5.25: .24, 7.94: .30, 9.46: .40, 10.46: .26, 11.91: .28, 13.44: .36, 17.05: .26, 18.15: .26,
          19.35: .30, 20.80: .38, 24.23: .26, 27.21: .36, 30.60: .24, 32.28: .26, 33.94: .50}
M = 0.03  # keep 30 ms of each silence edge so words aren't clipped

sil = [(s, e) for s, e in silences(A) if s > 3.3]
parts = []  # (src, start, end, pad_after)
parts.append((OPEN, 0.0, 2.931 + M, 0.36 - M))  # "Thursday. Easenook's Winter Sale starts tomorrow."
start = 3.37 - M
for s, e in sil:
    key = min(TARGET, key=lambda k: abs(k - s))
    keep = TARGET[key] if abs(key - s) < 0.05 else (e - s)
    if abs(s - 20.80) < 0.05:  # after "The order goes to Work.": insert the tickets line
        parts.append((A, start, s + M, max(0.0, P1 - 2 * M)))
        parts.append((TICKETS, 0.0, 2.886 + M, max(0.0, P2 - M)))
    else:
        parts.append((A, start, s + M, max(0.0, keep - 2 * M)))
    start = e - M
end = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', A], capture_output=True, text=True).stdout)
if start < end - 0.05:
    parts.append((A, start, end, 0.0))

inputs, chains, labels = ['-i', OPEN, '-i', A, '-i', TICKETS], [], []
for i, (src, s, e, pad) in enumerate(parts):
    idx = {OPEN: 0, A: 1, TICKETS: 2}[src]
    gain = {OPEN: ',volume=-2dB', A: '', TICKETS: ',volume=-1.8dB'}[src]
    chains.append(f'[{idx}:a]atrim={s:.3f}:{e:.3f},asetpts=PTS-STARTPTS{gain},apad=pad_dur={pad:.3f}[p{i}]')
    labels.append(f'[p{i}]')
graph = ';'.join(chains) + ';' + ''.join(labels) + f'concat=n={len(parts)}:v=0:a=1,atempo=1.12,loudnorm=I=-16:TP=-1.5:LRA=7[out]'
subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', *inputs, '-filter_complex', graph, '-map', '[out]', '-ar', '44100', '-ac', '1', 'assets/voice/vo.wav'], check=True)
print('parts', len(parts))
