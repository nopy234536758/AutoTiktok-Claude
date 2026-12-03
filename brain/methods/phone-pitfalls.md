# Phone control: technical pitfalls (adb and WebDriverAgent)

> Field notes from driving an Android phone over adb and an iPhone over WebDriverAgent every day.
> Brief for phone sub-agents: `prompts/phones.md`.

## Every mission
- **Mute the phone first.** Videos play out loud during stats checks; set the media volume to 0 before
  anything else (Android: `adb shell input keyevent 25` repeated until `dumpsys audio` shows the
  stream muted; iPhone: volume-down button through WDA or silent mode). Never turn it back up.
- **Screen off at the end** (Android `KEYCODE_SLEEP`, iPhone `wda.py lock`) and check it took.
- **One agent per phone, locks per device.** A "phone busy" check must look only at the processes of
  that phone: a global check (any `adb` or any `wda.py`) makes an iPhone job block the Android phone.
- **Read-only missions touch nothing playable.** During a stats check never tap the centre of a
  playing video or the action icons on the right (like, save, comment, share): stray taps have liked,
  saved and even voted in an interactive poll from the account itself, and a poll vote cannot be
  undone. Navigate with the back arrow, the profile grid and the analytics buttons only.
- **Low-end phones lag.** A laggy tap can land on the wrong element (another account in a switcher,
  "Post" instead of "Next"). Close heavy background apps before a mission, wait after each tap,
  and check every important step on a screenshot.
- **Screenshots are the truth.** Decide from a fresh screenshot, not from what the last command was
  supposed to do. Read coordinates on the screenshot; on iPhone they are in points (pixels ÷ scale).

## Android (adb)
- **Lock state can lie.** `isKeyguardShowing=false` has been wrong once. Check both
  `dumpsys window policy | grep showing` and the actual screen content before saying "unlocked".
- **Pattern unlock: read the grid every time.** The lock pattern view moves (it shifts after a wrong
  try, for example): read its bounds (uiautomator) before drawing, never hard-code them.
- **`adb shell input text` cannot type accents, umlauts or emojis**, and it is not keyboard typing
  anyway. Type through the on-screen keyboard.
- **The keyboard is invisible to uiautomator** on some keyboards (e.g. Gboard): locate keys from a
  screenshot instead of a UI dump.
- **Short taps under lag.** When the phone is slow, a tap sent as a down/up pair with a delay can be
  read as a long press. Use short taps (`input tap`) and coordinates read on a screenshot.
- **Work with the screen dark** if the user prefers: `scrcpy --turn-screen-off` keeps Android awake so
  adb input still works while the physical screen stays black (scrcpy must be installed by the user).
- **"App isn't responding"**: tap "Wait" once; if it keeps freezing, close the app from the app
  switcher and start the mission again from the beginning.

## iPhone (WebDriverAgent)
- **WDA freezes when some apps are in front.** Create the session without waiting for idle and pin
  active-app detection to SpringBoard (`tools/iphone/wda.py` does it). Element lookups then work only
  on the home screen; inside apps, work by coordinates.
- **Screenshots through pymobiledevice3** (`wda.py shot`) stay fast when the app lags; WDA's own
  `/screenshot` can hang.
- **WDA dies on reboot, unplug or when the user takes the phone**: relaunch `tools/iphone/start_wda.sh`
  with the phone unlocked. With a free Apple ID the runner's certificate lasts 7 days: re-sign weekly.
- **Remote unlock with a passcode can fail** (keypad taps not registered when Touch ID is set up);
  test it before relying on it, and if the user uses the phone themselves, agree on when it is free.
- **Do not `pkill -f` a pattern that also matches your own shell.** `bash -c '… pkill -f "dvt xcuitest" …'`
  kills the `bash -c` itself, because its command line contains the pattern. Kill by PID instead.

## Sending files to the phones
- LocalSend from a Flatpak can only write to the Downloads folder: a "drop" folder for incoming files
  must live under `~/Downloads`.
- For a published file, keep a "published" folder on the phone so the same video is never picked twice.
