#!/usr/bin/env python3
"""Keeps brain/log.md and brain/tasks.md short (CLAUDE.md loads them into EVERY session).

Usage: python3 tools/log_rotation.py            -> preview, touches nothing
       python3 tools/log_rotation.py --apply [--days 2] [--max 60] [--quiet]

log.md: entries "- YYYY-MM-DD …" older than --days (and "resumed after nap" lines) move to the end
of brain/log-archive/YYYY-MM.md. If the log is still longer than --max lines, the oldest entries
move too. Empty "## DD/MM" day headings are removed. Everything else (summaries, waiting items)
stays. tasks.md: top-level "- [x]" lines (and their indented follow-ups) move to
brain/tasks-archive.md. Nothing is deleted: everything is moved, and git keeps the history.
Prints one line so that Jarvis summarises the archived days under "Previous days" in the log.
Run at session start by bin/session-start.
Idea inspired by the bounded start-up context of everything-claude-code (MIT); original code.
"""
import argparse, datetime as dt, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRAIN = os.path.join(ROOT, "brain")
ENTRY = re.compile(r"^- (\d{4}-\d{2}-\d{2})\b")
NAP = re.compile(r"resumed after (a )?nap|resumed after (a )?restart", re.I)
DAY_HEADING = re.compile(r"^## \d{2}/\d{2}\s*$")


def read(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read().splitlines()


def append(p, lines, header):
    new = not os.path.exists(p)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "a", encoding="utf-8") as fh:
        if new:
            fh.write(header + "\n\n")
        fh.write("\n".join(lines) + "\n")


def rotate_log(path, days, maxi, apply):
    lines = read(path)
    limit = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    out = {}  # index -> date
    for i, l in enumerate(lines):
        m = ENTRY.match(l)
        if m and (m.group(1) < limit or NAP.search(l)):
            out[i] = m.group(1)
    dated = sorted((ENTRY.match(l).group(1), i) for i, l in enumerate(lines)
                   if ENTRY.match(l) and i not in out)
    left = len(lines) - len(out)
    for d, i in dated:  # still too long: remove the oldest
        if left <= maxi:
            break
        out[i] = d
        left -= 1
    if not out:
        return 0, None
    kept = [l for i, l in enumerate(lines) if i not in out]
    clean = []  # drop "## DD/MM" headings that became empty
    for k, l in enumerate(kept):
        if DAY_HEADING.match(l):
            nxt = next((x for x in kept[k + 1:] if x.strip()), "")
            if not nxt.startswith("- "):
                continue
        clean.append(l)
    dates = sorted(set(out.values()))
    if apply:
        by_month = {}
        for i in sorted(out):
            by_month.setdefault(out[i][:7], []).append(lines[i])
        for month, ls in by_month.items():
            append(os.path.join(BRAIN, "log-archive", f"{month}.md"), ls,
                   f"# Archived log {month} (moved by tools/log_rotation.py)")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(clean) + "\n")
    return len(out), (dates[0], dates[-1])


def rotate_tasks(path, apply):
    lines = read(path)
    out, inside = [], False
    for i, l in enumerate(lines):
        if l.startswith("- [x]"):
            inside = True
            out.append(i)
        elif inside and l.startswith("  ") and l.strip():
            out.append(i)
        else:
            inside = False
    if out and apply:
        today = dt.date.today().isoformat()
        append(os.path.join(BRAIN, "tasks-archive.md"),
               [f"<!-- archived on {today} -->"] + [lines[i] for i in out],
               "# Finished tasks (moved by tools/log_rotation.py)")
        s = set(out)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(l for i, l in enumerate(lines) if i not in s) + "\n")
    return len(out)


def main():
    global BRAIN
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--days", type=int, default=2)
    ap.add_argument("--max", type=int, default=60)
    ap.add_argument("--quiet", action="store_true", help="print nothing when there is nothing to do")
    ap.add_argument("--brain", help="other folder (tests)")
    a = ap.parse_args()
    if a.brain:
        BRAIN = a.brain
    try:
        n, span = rotate_log(os.path.join(BRAIN, "log.md"), a.days, a.max, a.apply)
        t = rotate_tasks(os.path.join(BRAIN, "tasks.md"), a.apply)
    except OSError as e:
        if not a.quiet:
            print(f"[log_rotation] skipped: {e}")
        return 0
    if not n and not t and a.quiet:
        return 0
    verb = "moved" if a.apply else "to move (preview)"
    msg = f"[log_rotation] log: {n} line(s) {verb}"
    if span:
        msg += f" ({span[0]} → {span[1]}, into log-archive/)"
    msg += f"; tasks: {t} [x] line(s) {verb}."
    if n and a.apply:
        msg += ' Summarise these days in one line each under "Previous days" in the log.'
    print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
