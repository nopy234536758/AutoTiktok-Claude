#!/bin/bash
# Starts WebDriverAgent on the iPhone (USB) and opens port 8100 on the PC.
# Requirements: iPhone unlocked (to mount the developer image), Developer Mode enabled,
# WebDriverAgent installed on the iPhone (see README). Tested up to iOS 16.
# Settings read from config.env: PMD3 (path to pymobiledevice3), WDA_BUNDLE (runner bundle id).
STUDIO="$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)"
# shellcheck source=/dev/null
[[ -f "$STUDIO/config.env" ]] && source "$STUDIO/config.env"
P="${PMD3:-pymobiledevice3}"
BUNDLE="${WDA_BUNDLE:?Set WDA_BUNDLE in config.env (e.g. com.facebook.WebDriverAgentRunner.xctrunner.<TEAMID>)}"
LOG=/tmp/wda
mkdir -p $LOG
$P mounter auto-mount || { echo "DDI mount failed (iPhone locked?)"; exit 1; }
pgrep -f "dvt xcuitest" >/dev/null || nohup $P developer dvt xcuitest "$BUNDLE" > $LOG/run.log 2>&1 &
pgrep -f "usbmux forward 8100" >/dev/null || nohup $P usbmux forward 8100 8100 > $LOG/fwd.log 2>&1 &
for i in $(seq 1 30); do curl -s -m 3 http://127.0.0.1:8100/status | grep -q '"ready" : true' && { echo "WDA ready on http://127.0.0.1:8100"; exit 0; }; sleep 2; done
echo "WDA is not answering, see $LOG/run.log"; exit 1
