# Build the cold open's narration from Mike's takes:
#   take B of the opening line (clearer "Easenook") + take A from "A coding agent",
#   with the tickets line (take B) inserted after "The order goes to Work.",
#   sentence pauses set per config, then sped up (pitch kept) and levelled to -16 LUFS.
# Writes assets/voice/vo.wav and assets/voice/vo-timing.json: every speech segment's start/end in the output,
# for this config and for v3, so tools/retime.py can map v3's scene timings onto the new voice.
#   python3 tools/build-vo.py            # v4 (default)
#   python3 tools/build-vo.py --config v3
import json, re, subprocess, sys

A = 'assets/voice/mike-a.mp3'
OPEN = 'assets/voice/mike-open-b.mp3'
TICKETS = 'assets/voice/mike-tickets-b.mp3'  # "Within hours, support tickets pile up."
M = 0.03  # keep 30 ms of each silence edge so words aren't clipped

# Pauses are in source seconds (before the speed-up), keyed by where take A's silence starts.
CONFIGS = {
    # v3: 38.4 s film. P2 put "That's why..." on the music's climax with a repeated bar.
    'v3': dict(tempo=1.12, open_pad=0.36, P1=0.45, P2=0.787, target={
        5.25: .24, 7.94: .30, 9.46: .40, 10.46: .26, 11.91: .28, 13.44: .36, 17.05: .26, 18.15: .26,
        19.35: .30, 24.23: .26, 27.21: .36, 30.60: .24, 32.28: .26, 33.94: .50}),
    # v4: same film, a little faster: voice 1.165x, sentence pauses about a quarter shorter.
    # Tempo (with a 0.40 s beat before "That's why") is solved so the drop -> climax span is exactly 12 bars of the music.
    'v4': dict(tempo=1.165, open_pad=0.28, P1=0.32, P2=0.55, target={
        5.25: .18, 7.94: .24, 9.46: .30, 10.46: .20, 11.91: .22, 13.44: .28, 17.05: .20, 18.15: .20,
        19.35: .24, 24.23: .20, 27.21: .28, 30.60: .18, 32.28: .20, 33.94: .40}),
}


def silences(path, db=-38, d=0.18):
    out = subprocess.run(['ffmpeg', '-hide_banner', '-i', path, '-af', f'silencedetect=noise={db}dB:d={d}', '-f', 'null', '-'], capture_output=True, text=True).stderr
    s = [float(x) for x in re.findall(r'silence_start: ([0-9.]+)', out)]
    e = [float(x) for x in re.findall(r'silence_end: ([0-9.]+)', out)]
    return list(zip(s, e))


def plan(cfg):
    """The (src, start, end, pad_after) parts, in source seconds."""
    target = cfg['target']
    sil = [(s, e) for s, e in silences(A) if s > 3.3]
    parts = [(OPEN, 0.0, 2.931 + M, cfg['open_pad'] - M)]  # "Thursday. Easenook's Winter Sale starts tomorrow."
    start = 3.37 - M
    for s, e in sil:
        if abs(s - 20.80) < 0.05:  # after "The order goes to Work.": insert the tickets line
            parts.append((A, start, s + M, max(0.0, cfg['P1'] - 2 * M)))
            parts.append((TICKETS, 0.0, 2.886 + M, max(0.0, cfg['P2'] - M)))
        else:
            key = min(target, key=lambda k: abs(k - s))
            keep = target[key] if abs(key - s) < 0.05 else (e - s)
            parts.append((A, start, s + M, max(0.0, keep - 2 * M)))
        start = e - M
    end = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', A], capture_output=True, text=True).stdout)
    if start < end - 0.05:
        parts.append((A, start, end, 0.0))
    return parts


def segments(parts, tempo):
    """Each part's speech start and end in the output (after the speed-up)."""
    t, out = 0.0, []
    for _, s, e, pad in parts:
        out.append([round(t / tempo, 4), round((t + e - s) / tempo, 4)])
        t += (e - s) + pad
    return out


def build(parts, tempo, path='assets/voice/vo.wav'):
    inputs, chains, labels = ['-i', OPEN, '-i', A, '-i', TICKETS], [], []
    for i, (src, s, e, pad) in enumerate(parts):
        idx = {OPEN: 0, A: 1, TICKETS: 2}[src]
        gain = {OPEN: ',volume=-2dB', A: '', TICKETS: ',volume=-1.8dB'}[src]
        chains.append(f'[{idx}:a]atrim={s:.3f}:{e:.3f},asetpts=PTS-STARTPTS{gain},apad=pad_dur={pad:.3f}[p{i}]')
        labels.append(f'[p{i}]')
    graph = ';'.join(chains) + ';' + ''.join(labels) + f'concat=n={len(parts)}:v=0:a=1,atempo={tempo},loudnorm=I=-16:TP=-1.5:LRA=7[out]'
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', *inputs, '-filter_complex', graph, '-map', '[out]', '-ar', '44100', '-ac', '1', path], check=True)


if __name__ == '__main__':
    name = sys.argv[sys.argv.index('--config') + 1] if '--config' in sys.argv else 'v4'
    cfg = CONFIGS[name]
    parts = plan(cfg)
    build(parts, cfg['tempo'])
    timing = {'config': name, 'tempo': cfg['tempo'], 'segments': segments(parts, cfg['tempo']),
              'v3': segments(plan(CONFIGS['v3']), CONFIGS['v3']['tempo'])}
    with open('assets/voice/vo-timing.json', 'w') as f:
        json.dump(timing, f, indent=1)
    print(name, 'parts', len(parts), 'voice ends', timing['segments'][-1][1])
