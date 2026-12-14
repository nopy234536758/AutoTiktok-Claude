# Tools
<!-- Jarvis: complete this file when the user shows you a tool (path, command, example). -->

## human.py — drive the phones at human speed
- Path: `tools/phone/human.py`. Manual at the top of the file.
- `python3 tools/phone/human.py --phone android|iphone open-tiktok | scroll N | profile | switch-account HANDLE | close | type "text" | tap X Y | long-press X Y | swipe X1 Y1 X2 Y2`
- Limits: on iPhone, `close` = Home + lock (double Home is not possible through WDA); on Android
  gestures go through `input motionevent`. Captcha (Android, via uiautomator) → stop, exit code 3.
- Put it in every phone-agent brief (see `prompts/phones.md`) instead of raw wda.py / adb input.

## iPhone — WebDriverAgent
- `tools/iphone/start_wda.sh` (start), `tools/iphone/wda.py` (tap, swipe, home, lock, shot),
  `tools/iphone/unlock.py` (passcode from `SECRETS_DIR/iphone_code.txt`).

## LocalSend — send a file to a phone on the LAN
- `python3 tools/localsend_send.py <file> [ip] [--name <part of the device name>]`

## Before delivering a video
- `python3 tools/delivery_check.py out.mp4 [--min-duration 60] [--fps 60]`: duration, size, bitrate,
  H.264 level, loudness, true peak, silent tail, and a safe-zone sheet (`out_zones.jpg`) to look at.
  Writes `out.mp4.check.txt` with the md5 (recognise the right file when publishing).

## Voice-over clean-up
- `python3 tools/voice_derush.py voice.mp3 voice_clean.wav [--speed 1.1]`: silences > 0.3 s brought
  back to 0.3 s, optional speed-up without pitch change, loudnorm -16 LUFS. Never touches the input.

## Voice-over
- `<your TTS tool, voice IDs and daily credit cap>`

## Subtitles, silence removal, lipsync
- `<your tools and commands>`
