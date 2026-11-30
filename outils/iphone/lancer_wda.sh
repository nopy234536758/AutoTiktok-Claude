#!/bin/bash
# Lance WebDriverAgent sur l'iPhone (USB) et ouvre le port 8100 sur le PC.
# Prérequis : iPhone déverrouillé (pour monter l'image développeur), mode développeur activé,
# WebDriverAgent installé sur l'iPhone (voir README). Testé jusqu'à iOS 16.
# Réglages lus dans config.env : PMD3 (chemin de pymobiledevice3), WDA_BUNDLE (bundle id du runner).
STUDIO="$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)"
# shellcheck source=/dev/null
[[ -f "$STUDIO/config.env" ]] && source "$STUDIO/config.env"
P="${PMD3:-pymobiledevice3}"
BUNDLE="${WDA_BUNDLE:?Renseigne WDA_BUNDLE dans config.env (ex. com.facebook.WebDriverAgentRunner.xctrunner.<TEAMID>)}"
LOG=/tmp/wda
mkdir -p $LOG
$P mounter auto-mount || { echo "Montage DDI raté (iPhone verrouillé ?)"; exit 1; }
pgrep -f "dvt xcuitest" >/dev/null || nohup $P developer dvt xcuitest "$BUNDLE" > $LOG/run.log 2>&1 &
pgrep -f "usbmux forward 8100" >/dev/null || nohup $P usbmux forward 8100 8100 > $LOG/fwd.log 2>&1 &
for i in $(seq 1 30); do curl -s -m 3 http://127.0.0.1:8100/status | grep -q '"ready" : true' && { echo "WDA prêt sur http://127.0.0.1:8100"; exit 0; }; sleep 2; done
echo "WDA ne répond pas, voir $LOG/run.log"; exit 1
