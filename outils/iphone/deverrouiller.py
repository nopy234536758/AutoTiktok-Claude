#!/usr/bin/env python3
"""Déverrouille l'iPhone avec son code (lu dans SECRETS_DIR, jamais affiché).
Réveil par Home, puis tape le code sur le clavier « Enter Passcode » comme un humain
(délais irréguliers). Usage : python3 outils/iphone/deverrouiller.py
"""
import json, random, subprocess, sys, time, urllib.request, os

W = "http://127.0.0.1:8100"
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
from reglages import secret  # noqa: E402
CODE = open(secret("iphone_code.txt")).read().strip()  # fichier hors dépôt, chmod 600
# Centres des touches du pavé « Enter Passcode » en POINTS, écran 375x667 (iPhone 8).
# Disposition standard d'iOS, indépendante du code : relève-les sur une capture pour un autre modèle.
TOUCHES = {"1": (84, 243), "2": (187, 243), "3": (290, 243),
           "4": (84, 331), "5": (187, 331), "6": (290, 331),
           "7": (84, 419), "8": (187, 419), "9": (290, 419), "0": (187, 507)}


def get(path):
    with urllib.request.urlopen(W + path, timeout=10) as f:
        return json.load(f)


def wda(*args):
    subprocess.run([sys.executable, os.path.join(ICI, "wda.py"), *args],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    if not get("/wda/locked")["value"]:
        print("déjà déverrouillé"); return
    wda("home"); time.sleep(random.uniform(0.6, 1.1))
    wda("home"); time.sleep(random.uniform(0.8, 1.4))   # 2e appui : affiche le clavier du code
    for c in CODE:
        x, y = TOUCHES[c]
        wda("tap", str(x + random.randint(-6, 6)), str(y + random.randint(-6, 6)))
        time.sleep(random.uniform(0.18, 0.45))
    time.sleep(1.5)
    print("déverrouillé" if not get("/wda/locked")["value"] else "ÉCHEC : toujours verrouillé")


if __name__ == "__main__":
    main()
