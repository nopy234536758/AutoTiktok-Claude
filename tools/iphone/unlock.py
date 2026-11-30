#!/usr/bin/env python3
"""Unlocks the iPhone with its passcode (read from SECRETS_DIR, never printed).
Wakes it with Home, then types the passcode on the "Enter Passcode" keypad like a human
(irregular delays). Usage: python3 tools/iphone/unlock.py
"""
import json, random, subprocess, sys, time, urllib.request, os

W = "http://127.0.0.1:8100"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from settings import secret  # noqa: E402
CODE = open(secret("iphone_code.txt")).read().strip()  # file outside the repo, chmod 600
# Centres of the "Enter Passcode" keypad keys in POINTS, 375x667 screen (iPhone 8).
# Standard iOS layout, independent of the code: measure them on a screenshot for another model.
KEYS = {"1": (84, 243), "2": (187, 243), "3": (290, 243),
        "4": (84, 331), "5": (187, 331), "6": (290, 331),
        "7": (84, 419), "8": (187, 419), "9": (290, 419), "0": (187, 507)}


def get(path):
    with urllib.request.urlopen(W + path, timeout=10) as f:
        return json.load(f)


def wda(*args):
    subprocess.run([sys.executable, os.path.join(HERE, "wda.py"), *args],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    if not get("/wda/locked")["value"]:
        print("already unlocked"); return
    wda("home"); time.sleep(random.uniform(0.6, 1.1))
    wda("home"); time.sleep(random.uniform(0.8, 1.4))   # 2nd press: shows the passcode keypad
    for c in CODE:
        x, y = KEYS[c]
        wda("tap", str(x + random.randint(-6, 6)), str(y + random.randint(-6, 6)))
        time.sleep(random.uniform(0.18, 0.45))
    time.sleep(1.5)
    print("unlocked" if not get("/wda/locked")["value"] else "FAILED: still locked")


if __name__ == "__main__":
    main()
