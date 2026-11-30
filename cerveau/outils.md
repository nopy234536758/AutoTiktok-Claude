# Tools
<!-- Jarvis: complete this file when the user shows you a tool (path, command, example). -->

## humain.py — drive the phones at human speed
- Path: `outils/tel/humain.py`. Manual at the top of the file.
- `python3 outils/tel/humain.py --tel android|iphone ouvrir-tiktok | scroll N | profil | changer-compte HANDLE | fermer | taper "text" | tap X Y | appui-long X Y | glisser X1 Y1 X2 Y2`
- Limits: on iPhone, `fermer` = Home + lock (double Home is not possible through WDA); on Android
  gestures go through `input motionevent`. Captcha (Android, via uiautomator) → stop, exit code 3.
- Put it in every phone-agent brief (see `prompts/telephones.md`) instead of raw wda.py / adb input.

## iPhone — WebDriverAgent
- `outils/iphone/lancer_wda.sh` (start), `outils/iphone/wda.py` (tap, swipe, home, lock, shot),
  `outils/iphone/deverrouiller.py` (passcode from `SECRETS_DIR/iphone_code.txt`).

## LocalSend — send a file to a phone on the LAN
- `python3 outils/localsend_envoi.py <file> [ip] [--nom <part of the device name>]`

## Voice-over
- `<your TTS tool, voice IDs and daily credit cap>`

## Subtitles, silence removal, lipsync
- `<your tools and commands>`
