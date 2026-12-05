#!/usr/bin/env python3
"""Telegram alert when a scheduled post is not ticked 20 minutes after its time.

List read from brain/publishing-schedule.md:
    - [ ] 2030-01-31 07:00 | @account | video name
Jarvis ticks the box once the video has been seen online.
Runs outside the Claude session (systemd timer), so it survives naps, restarts and crashes.
It never posts anything: it only warns. Needs TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in config.env.
"""
import re
import shlex
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

STUDIO = Path(__file__).resolve().parents[1]
SCHEDULE = STUDIO / "brain/publishing-schedule.md"
SENT = STUDIO / ".jarvis/alerts_sent"
DELAY = timedelta(minutes=20)
LINE = re.compile(r"^- \[ \] (\d{4}-\d\d-\d\d \d\d:\d\d) \| (.+)$")


def setting(name):
    for line in (STUDIO / "config.env").read_text().splitlines():
        if line.startswith(name + "="):
            value = shlex.split(line.split("=", 1)[1], comments=True)
            if value:
                return value[0]
    sys.exit(f"{name} missing from config.env")


def send(text):
    data = urllib.parse.urlencode({"chat_id": setting("TELEGRAM_CHAT_ID"), "text": text}).encode()
    try:
        urllib.request.urlopen(f"https://api.telegram.org/bot{setting('TELEGRAM_BOT_TOKEN')}/sendMessage", data, timeout=20)
    except OSError as e:
        # never print the URL: it contains the token
        sys.exit(f"Telegram send failed: {type(e).__name__}")


def main():
    if not SCHEDULE.exists():
        return
    sent = set(SENT.read_text().splitlines()) if SENT.exists() else set()
    for line in SCHEDULE.read_text().splitlines():
        line = line.strip()
        m = LINE.match(line)
        if not m or line in sent:
            continue
        if datetime.now() < datetime.strptime(m[1], "%Y-%m-%d %H:%M") + DELAY:
            continue
        send(f"Scheduled post at {m[1][11:]} not confirmed: {m[2]}. Message me so I can check.")
        SENT.parent.mkdir(exist_ok=True)
        with SENT.open("a") as f:
            f.write(line + "\n")


if __name__ == "__main__":
    main()
