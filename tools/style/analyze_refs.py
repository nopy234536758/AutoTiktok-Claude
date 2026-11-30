#!/usr/bin/env python3
"""Measures the editing style of reference videos (used by the style-analyst agent).

Usage (it is heavy: always through bin/heavy):
  bin/heavy python3 tools/style/analyze_refs.py <video or folder> [...] --out media/references/<name>/analysis
Options:
  --threshold 0.3     scene-change sensitivity (lower = more cuts detected)
  --no-transcribe     skip the transcription even if faster-whisper is installed
  --model small       faster-whisper model (tiny, base, small, medium)

For each video it writes into <out>/<video>/:
  analysis.json   duration, resolution, fps, cuts, shot durations, loudness, speech ratio, words
  frames/         hook frames (0 to 3 s) and one frame per shot (max 40), to look at
  transcript.txt  the words with timestamps (if faster-whisper is available)
and <out>/summary.md: averages over all the videos (to paste into the recipe).

Needs ffmpeg and ffprobe. Optional: faster-whisper (pip) for the voice and the words per second.
Nothing is uploaded anywhere: everything stays on the PC.
"""
import argparse
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from settings import setting  # noqa: E402

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
MAX_SHOT_FRAMES = 40
HOOK_TIMES = (0.0, 0.5, 1.0, 1.5, 2.0, 3.0)


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace")


def probe(path):
    r = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)])
    data = json.loads(r.stdout or "{}")
    info = {"duration": float(data.get("format", {}).get("duration", 0) or 0),
            "width": None, "height": None, "fps": None, "has_audio": False}
    for s in data.get("streams", []):
        if s.get("codec_type") == "video" and info["width"] is None:
            info["width"], info["height"] = s.get("width"), s.get("height")
            num, _, den = str(s.get("avg_frame_rate", "0/1")).partition("/")
            try:
                info["fps"] = round(float(num) / float(den or 1), 2)
            except (ValueError, ZeroDivisionError):
                pass
        elif s.get("codec_type") == "audio":
            info["has_audio"] = True
    return info


def detect_cuts(path, threshold):
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-an",
             "-vf", f"select='gt(scene,{threshold})',showinfo", "-f", "null", "-"])
    return [round(float(m), 3) for m in re.findall(r"pts_time:([0-9.]+)", r.stderr)]


def loudness(path):
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn",
             "-af", "ebur128=peak=true", "-f", "null", "-"])
    tail = r.stderr[-3000:]
    lufs = re.findall(r"I:\s+(-?[0-9.]+) LUFS", tail)
    peak = re.findall(r"Peak:\s+(-?[0-9.]+) dBFS", tail)
    return (float(lufs[-1]) if lufs else None, float(peak[-1]) if peak else None)


def speech_ratio(path, duration):
    """Share of the video that is not silence (rough idea of how much voice/music fills it)."""
    r = run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn",
             "-af", "silencedetect=noise=-35dB:d=0.3", "-f", "null", "-"])
    silent = sum(float(x) for x in re.findall(r"silence_duration: ([0-9.]+)", r.stderr))
    return round(max(0.0, 1 - silent / duration), 2) if duration else None


def grab(path, t, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", str(path),
         "-frames:v", "1", "-vf", "scale=360:-2", "-q:v", "4", str(dest)])
    return dest.is_file()


WHISPER_CODE = r"""
import json, sys
from faster_whisper import WhisperModel
m = WhisperModel(sys.argv[2], device="cpu", compute_type="int8")
segs, info = m.transcribe(sys.argv[1], word_timestamps=True, vad_filter=True)
lines, words = [], []
for s in segs:
    lines.append(f"[{s.start:6.2f} → {s.end:6.2f}] {s.text.strip()}")
    words.extend(w.word.strip() for w in (s.words or []))
print(json.dumps({"language": info.language, "lines": lines, "words": len(words),
                  "first_words": " ".join(words[:25])}))
"""


def transcribe(path, model_name):
    try:
        from faster_whisper import WhisperModel  # optional
    except ImportError:
        py = setting("WHISPER_PYTHON")  # a venv python with faster-whisper (see install.sh)
        if not py or not Path(py).is_file():
            return None
        r = run([py, "-I", "-c", WHISPER_CODE, str(path), model_name])
        try:
            return json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return None
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, info = model.transcribe(str(path), word_timestamps=True, vad_filter=True)
    words, lines = [], []
    for seg in segments:
        lines.append(f"[{seg.start:6.2f} → {seg.end:6.2f}] {seg.text.strip()}")
        words.extend(seg.words or [])
    return {"language": info.language, "lines": lines, "words": len(words),
            "first_words": " ".join(w.word.strip() for w in words[:25])}


def analyse(path, out, args):
    d = out / re.sub(r"[^A-Za-z0-9_-]+", "-", path.stem).strip("-")[:60]
    d.mkdir(parents=True, exist_ok=True)
    info = probe(path)
    dur = info["duration"]
    cuts = [c for c in detect_cuts(path, args.threshold) if 0.05 < c < dur - 0.05]
    bounds = [0.0] + cuts + [dur]
    shots = [round(b - a, 2) for a, b in zip(bounds, bounds[1:]) if b - a > 0.02]
    for t in HOOK_TIMES:
        if t < dur:
            grab(path, t, d / "frames" / f"hook_{t:04.1f}s.jpg")
    step = max(1, len(shots) // MAX_SHOT_FRAMES + (1 if len(shots) % MAX_SHOT_FRAMES else 0))
    for i in range(0, len(shots), step):
        mid = bounds[i] + shots[i] / 2
        grab(path, mid, d / "frames" / f"shot_{i + 1:03d}_{mid:06.2f}s.jpg")
    lufs, peak = loudness(path) if info["has_audio"] else (None, None)
    res = {
        "file": str(path), **info,
        "cuts": cuts, "shots": len(shots),
        "shot_avg": round(statistics.mean(shots), 2) if shots else None,
        "shot_median": round(statistics.median(shots), 2) if shots else None,
        "shot_min": min(shots) if shots else None, "shot_max": max(shots) if shots else None,
        "cuts_per_10s": round(len(cuts) / dur * 10, 2) if dur else None,
        "first_cut": cuts[0] if cuts else None,
        "loudness_lufs": lufs, "true_peak_dbfs": peak,
        "sound_ratio": speech_ratio(path, dur) if info["has_audio"] else None,
    }
    if info["has_audio"] and not args.no_transcribe:
        tr = transcribe(path, args.model)
        if tr:
            (d / "transcript.txt").write_text("\n".join(tr["lines"]) + "\n", encoding="utf-8")
            res.update(language=tr["language"], words=tr["words"], first_words=tr["first_words"],
                       words_per_second=round(tr["words"] / dur, 2) if dur else None)
        else:
            res["transcript"] = "faster-whisper not installed: listen to the voice another way"
    (d / "analysis.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    return res


def summary(results):
    def avg(key):
        vals = [r[key] for r in results if isinstance(r.get(key), (int, float))]
        return round(statistics.mean(vals), 2) if vals else "?"
    lines = ["# Measured style (averages)", "",
             f"- Videos analysed: {len(results)}",
             f"- Duration: {avg('duration')} s",
             f"- Format: " + ", ".join(sorted({f"{r['width']}x{r['height']} @ {r['fps']} fps" for r in results})),
             f"- Shots per video: {avg('shots')} · average shot {avg('shot_avg')} s · median {avg('shot_median')} s",
             f"- Cuts per 10 s: {avg('cuts_per_10s')} · first cut at {avg('first_cut')} s",
             f"- Loudness: {avg('loudness_lufs')} LUFS · true peak {avg('true_peak_dbfs')} dBFS",
             f"- Sound fills {avg('sound_ratio')} of the time",
             f"- Words per second: {avg('words_per_second')}", "",
             "## Per video", ""]
    for r in results:
        lines.append(f"- {Path(r['file']).name}: {r['duration']:.1f} s, {r['shots']} shots "
                     f"(avg {r['shot_avg']} s), {r.get('words_per_second', '?')} words/s, "
                     f"hook: \"{r.get('first_words', '?')}\"")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description="Measures the editing style of reference videos.")
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--threshold", type=float, default=0.3)
    ap.add_argument("--no-transcribe", action="store_true")
    ap.add_argument("--model", default="small")
    args = ap.parse_args()

    videos = []
    for i in args.inputs:
        p = Path(i).expanduser()
        if p.is_dir():
            videos += sorted(x for x in p.rglob("*") if x.suffix.lower() in VIDEO_EXT)
        elif p.is_file():
            videos.append(p)
    if not videos:
        print("No video found.", file=sys.stderr)
        return 1
    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for v in videos:
        print(f"… {v.name}", flush=True)
        try:
            results.append(analyse(v, out, args))
        except Exception as e:  # one broken file must not stop the others
            print(f"! {v.name}: {e}", file=sys.stderr)
    if not results:
        return 1
    (out / "summary.md").write_text(summary(results), encoding="utf-8")
    print(f"✓ {len(results)} video(s) analysed → {out}/summary.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
