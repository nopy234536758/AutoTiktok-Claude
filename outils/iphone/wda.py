#!/usr/bin/env python3
"""Petit client WebDriverAgent pour un iPhone en USB (port 8100, testé sur iPhone 8 / iOS 16).
Usage :
  wda.py tap X Y            (coordonnées en POINTS : 375x667 sur iPhone 8 = pixels de capture ÷ 2)
  wda.py swipe X1 Y1 X2 Y2  (glisser)
  wda.py home | lock | unlock
  wda.py shot FICHIER.png   (capture via pymobiledevice3, rapide même si une appli rame)
  wda.py launch BUNDLE      (ex. com.zhiliaoapp.musically)
  wda.py type TEXTE
Session créée sans attente d'inactivité (sinon TikTok fige WDA).
"""
import json, subprocess, sys, urllib.request, os

B = "http://127.0.0.1:8100"
SFILE = "/tmp/wda/session"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from reglages import reglage  # noqa: E402
PMD3 = reglage("PMD3", "pymobiledevice3")  # chemin de pymobiledevice3 (ex. dans un venv)


def req(method, path, body=None, timeout=40):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(B + path, data=data, method=method,
                               headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=timeout) as f:
        return json.load(f)


def new_session():
    caps = {"capabilities": {"alwaysMatch": {"shouldWaitForQuiescence": False, "waitForIdleTimeout": 0}}}
    s = req("POST", "/session", caps, 60)["sessionId"]
    req("POST", f"/session/{s}/appium/settings",
        {"settings": {"waitForIdleTimeout": 0, "animationCoolOffTimeout": 0, "snapshotMaxDepth": 30,
                      # indispensable : sinon WDA interroge TikTok et se fige (tap > 40 s)
                      "defaultActiveApplication": "com.apple.springboard",
                      "activeAppDetectionPoint": "0,0"}})
    os.makedirs(os.path.dirname(SFILE), exist_ok=True)
    open(SFILE, "w").write(s)
    return s


def session():
    if os.path.exists(SFILE):
        s = open(SFILE).read().strip()
        try:
            req("GET", f"/session/{s}", timeout=10)
            return s
        except Exception:
            pass
    return new_session()


def main(a):
    cmd = a[0]
    if cmd == "shot":
        subprocess.run([PMD3, "developer", "dvt", "screenshot", a[1]], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        return
    if cmd == "launch":
        subprocess.run([PMD3, "developer", "dvt", "launch", a[1]], check=True, timeout=60)
        return
    if cmd == "lock":
        print(req("POST", "/wda/lock")); return
    if cmd == "unlock":
        print(req("POST", "/wda/unlock")); return
    s = session()
    if cmd == "tap":
        req("POST", f"/session/{s}/wda/tap", {"x": float(a[1]), "y": float(a[2])})
    elif cmd == "swipe":
        x1, y1, x2, y2 = map(float, a[1:5])
        req("POST", f"/session/{s}/wda/dragfromtoforduration",
            {"fromX": x1, "fromY": y1, "toX": x2, "toY": y2, "duration": 0.15})
    elif cmd == "home":
        req("POST", f"/session/{s}/wda/pressButton", {"name": "home"})
    elif cmd == "type":
        req("POST", f"/session/{s}/wda/keys", {"value": list(" ".join(a[1:]))})
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:] or ["?"])
