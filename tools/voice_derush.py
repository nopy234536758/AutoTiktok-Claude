#!/usr/bin/env python3
"""Automatic derush of a voice-over: shortens long silences, optionally speeds up, normalises.

Usage:
  python3 tools/voice_derush.py input.mp3 output.wav [--threshold -40] [--pause 0.3]
                                [--min 0.3] [--speed 1.1] [--cut 40.6-48.1 ...] [--no-norm]

- Every pause longer than --min (s) is brought back to --pause (s), cut in its middle.
  Default: silences longer than 0.3 s become 0.3 s (TTS voices leave long gaps between sentences).
- --speed X speeds the voice up without changing its pitch (ffmpeg atempo, 0.5 to 2.0).
  Use it when the voice is too slow for short videos (1.05 to 1.2 is usually enough).
- --cut A-B removes the range A-B (seconds of the input); can be repeated.
- 12 ms fades at each cut, head and tail cleaned, loudnorm -16 LUFS (unless --no-norm).
Never modifies the input. Light (ffmpeg audio only): no need for bin/heavy.
Check afterwards: ffmpeg -i output.wav -af silencedetect=noise=-40dB:d=0.3 -f null -
"""
import argparse, os, re, subprocess, sys, tempfile


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def duration(f):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f])
    return float(r.stdout.strip())


def silences(f, threshold, d):
    r = run(["ffmpeg", "-hide_banner", "-i", f, "-af", f"silencedetect=noise={threshold}dB:d={d}",
             "-f", "null", "-"])
    s = [float(x) for x in re.findall(r"silence_start: (-?[0-9.]+)", r.stderr)]
    e = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", r.stderr)]
    return [(max(a, 0), e[i] if i < len(e) else None) for i, a in enumerate(s)]


def atempo(speed):
    """atempo accepts 0.5-2.0 per filter: chain them for other values."""
    parts, x = [], speed
    while x > 2.0:
        parts.append("atempo=2.0"); x /= 2.0
    while x < 0.5:
        parts.append("atempo=0.5"); x /= 0.5
    parts.append(f"atempo={x:.4f}")
    return ",".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input"); ap.add_argument("output")
    ap.add_argument("--threshold", type=float, default=-40, help="silence threshold in dB")
    ap.add_argument("--pause", type=float, default=0.3, help="length kept for each long pause (s)")
    ap.add_argument("--min", type=float, default=0.3, dest="mini", help="pauses longer than this are shortened (s)")
    ap.add_argument("--speed", type=float, default=1.0, help="speed factor, e.g. 1.1")
    ap.add_argument("--cut", action="append", default=[], help="range A-B to remove (s)")
    ap.add_argument("--no-norm", action="store_true")
    a = ap.parse_args()

    total = duration(a.input)
    remove = []
    for x, y in ((s, e if e is not None else total) for s, e in silences(a.input, a.threshold, a.mini)):
        if x <= 0.02:                    # leading silence: remove all but 0.03 s
            remove.append((0, max(y - 0.03, 0)))
        elif y >= total - 0.02:          # trailing silence: keep 0.1 s
            remove.append((x + 0.1, total))
        else:                            # long pause: keep --pause in the middle
            remove.append((x + a.pause / 2, y - a.pause / 2))
    for c in a.cut:
        x, y = c.split("-"); remove.append((float(x), float(y)))
    remove = sorted((x, y) for x, y in remove if y > x)
    merged = []
    for x, y in remove:
        if merged and x <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], y))
        else:
            merged.append((x, y))
    keep, pos = [], 0.0
    for x, y in merged:
        if x > pos:
            keep.append((pos, x))
        pos = max(pos, y)
    if pos < total:
        keep.append((pos, total))

    parts, labels = [], []
    for i, (x, y) in enumerate(keep):
        parts.append(f"[0:a]atrim={x:.3f}:{y:.3f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d=0.012,areverse,afade=t=in:d=0.012,areverse[s{i}]")
        labels.append(f"[s{i}]")
    fc = ";".join(parts) + ";" + "".join(labels) + f"concat=n={len(keep)}:v=0:a=1"
    if abs(a.speed - 1.0) > 1e-3:
        fc += "," + atempo(a.speed)
    fc += "[c]" if a.no_norm else ",loudnorm=I=-16:TP=-2:LRA=7[c]"
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as t:
        t.write(fc); script = t.name
    r = run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", a.input,
             "-filter_complex_script", script, "-map", "[c]", "-ar", "44100", a.output])
    os.unlink(script)
    if r.returncode:
        print(r.stderr, file=sys.stderr); sys.exit(1)
    print(f"{total:.1f} s -> {duration(a.output):.1f} s; {len(keep)} segments; speed x{a.speed:g}; {a.output}")


main()
