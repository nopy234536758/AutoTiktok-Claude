#!/usr/bin/env python3
"""Check a video before delivering it (measurements only, never blocks).

Usage: python3 tools/delivery_check.py VIDEO.mp4 [--min-duration 60] [--fps 60]
       [--max-bitrate 8] [--no-sheet]

Checks what a user otherwise ends up pointing out by hand:
  - duration >= --min-duration (e.g. 60 s for monetised accounts; default 0 = no minimum)
  - 1080x1920, frame rate (if --fps is given), H.264 level <= 4.2, video bitrate <= --max-bitrate
    (higher bitrates tend to lag after the platform's re-encode)
  - sound present, -16.5..-12.5 LUFS integrated, true peak <= -1 dBTP
  - no silent tail at the end (> 0.6 s): cut right after the last word
  - "safe zones" contact sheet: 6 frames with the areas hidden by the TikTok interface in red,
    to look at with Read (one image) before delivering.
Writes the report to <video>.check.txt (with the md5, handy to recognise the right file when
publishing) and prints it (about 10 lines). Exit code always 0. Needs ffmpeg/ffprobe.
Idea inspired by the "delivery gate" of everything-claude-code (MIT); original code.
"""
import argparse, hashlib, json, os, re, subprocess, sys

# Areas covered by the TikTok interface, as fractions of a 1080x1920 frame (approximate;
# adjust for your platform).
ZONES = [  # (x, y, width, height)
    (0.0, 0.0, 1.0, 0.075),      # top: "Following / For you" tabs
    (0.0, 0.78, 1.0, 0.22),      # bottom: handle, caption, sound
    (0.885, 0.30, 0.115, 0.48),  # right: like / comment / share buttons
]


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def probe(video):
    r = run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", video])
    return json.loads(r.stdout or "{}")


def loudness(video):
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", video, "-vn",
             "-af", "ebur128=peak=true", "-f", "null", "-"])
    txt = r.stderr
    i = re.findall(r"I:\s+(-?[\d.]+) LUFS", txt)
    p = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", txt)
    return (float(i[-1]) if i else None), (float(p[-1]) if p and p[-1] != "-inf" else None)


def silent_tail(video, duration):
    start = max(0.0, duration - 4.0)
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{start:.2f}", "-i", video, "-vn",
             "-af", "silencedetect=noise=-45dB:d=0.3", "-f", "null", "-"])
    starts = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", r.stderr)]
    ends = re.findall(r"silence_end: ", r.stderr)
    if starts and len(ends) < len(starts):  # silence running to the end
        return max(0.0, 4.0 - starts[-1]) if starts[-1] >= 0 else 4.0
    return 0.0


def sheet(video, duration, w, h, out):
    tmp = out + ".d"
    os.makedirs(tmp, exist_ok=True)
    boxes = ",".join(
        f"drawbox=x={int(x*w)}:y={int(y*h)}:w={int(bw*w)}:h={int(bh*h)}:color=red@0.18:t=fill,"
        f"drawbox=x={int(x*w)}:y={int(y*h)}:w={int(bw*w)}:h={int(bh*h)}:color=red:t=4"
        for x, y, bw, bh in ZONES)
    frames = []
    for k in range(6):
        t = duration * (k + 0.5) / 6
        f = os.path.join(tmp, f"{k}.png")
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", video, "-frames:v", "1",
             "-vf", f"{boxes},scale=270:-2,drawtext=text='{t:.1f}s':x=8:y=8:fontsize=22:"
             "fontcolor=white:box=1:boxcolor=black@0.6", f])
        if os.path.exists(f):
            frames.append(f)
    if not frames:
        os.rmdir(tmp)
        return None
    inputs = sum([["-i", f] for f in frames], [])
    run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex",
         f"hstack=inputs={len(frames)}" if len(frames) > 1 else "null", out])
    for f in frames:
        os.remove(f)
    os.rmdir(tmp)
    return out if os.path.exists(out) else None


def md5(video):
    h = hashlib.md5()
    with open(video, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--min-duration", type=float, default=0.0, help="seconds, 0 = no minimum")
    ap.add_argument("--fps", type=float, default=0.0, help="expected frame rate, 0 = any")
    ap.add_argument("--max-bitrate", type=float, default=8.0, help="Mbps")
    ap.add_argument("--no-sheet", action="store_true")
    a = ap.parse_args()

    if not os.path.isfile(a.video):
        print(f"WARNING file not found: {a.video}")
        return 0
    info = probe(a.video)
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    has_audio = any(s.get("codec_type") == "audio" for s in info.get("streams", []))
    duration = float(info.get("format", {}).get("duration", 0) or 0)
    w, h = int(v.get("width", 0)), int(v.get("height", 0))
    num, _, den = (v.get("avg_frame_rate") or "0/1").partition("/")
    fps = float(num) / float(den) if float(den or 0) else 0.0
    bitrate = float(v.get("bit_rate") or info.get("format", {}).get("bit_rate") or 0) / 1e6
    level = v.get("level", 0) or 0

    warn, ok = [], []
    (ok if duration >= a.min_duration else warn).append(f"duration {duration:.1f} s (min {a.min_duration:.0f})")
    (ok if (w, h) == (1080, 1920) else warn).append(f"size {w}x{h}")
    if a.fps:
        (ok if abs(fps - a.fps) < 0.5 else warn).append(f"{fps:.2f} fps (expected {a.fps:.0f})")
    else:
        ok.append(f"{fps:.2f} fps")
    (ok if 0 < bitrate <= a.max_bitrate else warn).append(f"video bitrate {bitrate:.1f} Mbps (max {a.max_bitrate:.0f})")
    (ok if v.get("codec_name") == "h264" and 0 < level <= 42 else warn).append(
        f"{v.get('codec_name')} level {level / 10:.1f}")
    if not has_audio:
        warn.append("no audio track")
    else:
        lufs, peak = loudness(a.video)
        if lufs is not None:
            (ok if -16.5 <= lufs <= -12.5 else warn).append(f"loudness {lufs:.1f} LUFS")
        if peak is not None:
            (ok if peak <= -1.0 else warn).append(f"peak {peak:.1f} dBTP (max -1)")
        t = silent_tail(a.video, duration)
        (ok if t <= 0.6 else warn).append(f"silent tail {t:.1f} s (cut right after the last word)")

    lines = [f"Check {os.path.basename(a.video)} — md5 {md5(a.video)[:12]}"]
    lines += [f"WARNING {x}" for x in warn]
    lines.append("OK " + " · ".join(ok))
    if not a.no_sheet and duration > 0 and w:
        p = sheet(a.video, duration, w, h, os.path.splitext(a.video)[0] + "_zones.jpg")
        lines.append(f"Safe-zone sheet (look at it with Read): {p}" if p else "WARNING sheet not created")
    lines.append("Not checked here: real listening, meaning of the pictures, typos on screen.")
    lines.append(f"Result: {len(warn)} point(s) to fix or to report to the user.")
    text = "\n".join(lines)
    try:
        with open(a.video + ".check.txt", "w") as fh:
            fh.write(text + "\n")
    except OSError:
        pass
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
