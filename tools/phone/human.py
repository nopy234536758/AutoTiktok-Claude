#!/usr/bin/env python3
"""human.py — drive an iPhone (WebDriverAgent) and an Android phone (adb) AT HUMAN SPEED.

USAGE
  python3 tools/phone/human.py --phone android|iphone <command> [args]

  open-tiktok            wakes/unlocks, home screen (Home button/gesture), looks for the TikTok
                         ICON (next pages if needed) and taps it.
  scroll N               scrolls N videos of the "For You" feed: watches 2-25 s (sometimes the
                         whole video), hesitations (swipe started then released), rarely goes back one video.
  profile                taps the Profile tab.
  switch-account HANDLE  long press on the profile name, taps the HANDLE row, checks @HANDLE.
  close                  Android: app switcher + card swiped up, then KEYCODE_SLEEP.
                         iPhone: Home button then lock (switcher not possible, see limits).
  type "text"            types the text key by key on the on-screen keyboard (keyboard already open).
  tap X Y | long-press X Y | swipe X1 Y1 X2 Y2
                         single humanised gestures (Android: pixels 720×1560;
                         iPhone: POINTS 375×667 = screenshot pixels ÷ 2).

  Example: human.py --phone android open-tiktok && human.py --phone android profile && human.py --phone android close

RULES APPLIED
  - Random delays of 0.3-2 s between gestures, taps offset by ±6 px (±3 pt on iPhone), presses of 60-150 ms.
  - Curved swipes (Bézier) at variable speed, several waypoints.
  - Never: am start / monkey, WDA launch/activate/terminate, clipboard, `input text`.
  - Before starting: waits until no other agent is using the phone (pgrep wda.py|adb + lock).
  - Captcha spotted (Android, uiautomator) → immediate stop, exit code 3: tell the user.

KNOWN LIMITS
  - Android: SELinux forbids writing to /dev/input → gestures injected with `input motionevent`
    ("virtual" source, but with real spaced-out, curved DOWN/MOVE/UP). Home/Recents = navigation
    gestures (swipe from the bottom); falls back to KEYCODE_HOME/APP_SWITCH if the gesture fails.
  - Android: `uiautomator dump` often fails while a video is playing → falls back to coordinates.
  - Android type: Gboard must expose its keys to uiautomator (untested); ä/ö/ü/ß by long press
    then slide to the variant; emojis not handled (use the emoji picker by hand).
  - Android: the Launcher ignores motionevents to close a Recents card → `input swipe`
    (straight, random duration/endpoints); same for the feed if the 1st curved swipe is not taken
    (automatic check on the caption strip, on the 1st swipe of `scroll`).
  - iPhone close: double Home press impossible (WDA ~0.5 s per press, serialised) → Home + lock,
    TikTok stays in the background. No captcha detection on iPhone: look at the screenshots.
  - iPhone: element lookups only work on SpringBoard (otherwise WDA freezes inside TikTok) →
    inside TikTok everything is done by coordinates. iPhone switch-account: NOT tested, looks for the
    HANDLE by temporarily switching app detection (may freeze); otherwise, screenshot + `tap X Y`.
  - iPhone type: /wda/keys character by character (WDA refuses if the keyboard is not shown).
"""
import argparse, fcntl, math, os, random, re, subprocess, sys, time
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(STUDIO, "tools"))
from settings import setting, secret  # noqa: E402
# Android unlock script (pattern or PIN), kept outside the repo in SECRETS_DIR.
UNLOCK_SCRIPT = secret("android_unlock.sh")
ANDROID_SERIAL = setting("ANDROID_SERIAL")  # adb serial number (adb devices)
TIKTOK_PKG = ("com.zhiliaoapp.musically", "com.ss.android.ugc.trill")
# Captcha words as shown by the phone's UI (several UI languages on purpose)
CAPTCHA_WORDS = ("captcha", "puzzle", "schieberegler", "slider", "verify", "überprüf",
                 "bestätige, dass", "vérifi", "drag the")


class Captcha(Exception):
    pass


# ---------------------------------------------------------------- shared helpers
def pause(a=0.3, b=2.0):
    time.sleep(random.uniform(a, b))


def log(*m):
    print("[human]", *m, flush=True)


def bezier(p0, p1, curvature=0.08, n=None):
    """Points of a curved path p0→p1; "variable speed" spacing (slow-fast-slow)."""
    (x0, y0), (x1, y1) = p0, p1
    L = math.hypot(x1 - x0, y1 - y0) or 1
    # control point offset perpendicularly
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    nx, ny = -(y1 - y0) / L, (x1 - x0) / L
    d = L * random.uniform(-curvature, curvature)
    cx, cy = mx + nx * d, my + ny * d
    n = n or random.randint(8, 13)
    pts = []
    for i in range(n + 1):
        t = i / n
        # speeds up then slows down a little, without ever stopping (a flick keeps some speed)
        u = 0.5 - 0.5 * math.cos(math.pi * t) if random.random() < 0.5 else t ** 1.6
        u = 0.7 * u + 0.3 * t
        x = (1 - u) ** 2 * x0 + 2 * (1 - u) * u * cx + u ** 2 * x1
        y = (1 - u) ** 2 * y0 + 2 * (1 - u) * u * cy + u ** 2 * y1
        pts.append((x + random.uniform(-1.5, 1.5), y + random.uniform(-1.5, 1.5)))
    return pts


def other_agents(phone):
    """Other processes driving THIS phone (excluding the adb server and ourselves).
    Filtered per device: an iPhone job (wda.py) must not block the Android phone, and vice versa."""
    pattern = r"wda\.py" if phone == "iphone" else r"(^|[ /])adb( |$)"
    r = subprocess.run(["pgrep", "-fa", pattern], capture_output=True, text=True)
    me = {os.getpid(), os.getppid()}
    lines = []
    for l in r.stdout.splitlines():
        pid, _, cmd = l.partition(" ")
        if int(pid) in me or "fork-server" in cmd or "pgrep" in cmd or "human.py" in cmd:
            continue
        lines.append(l)
    return lines


def wait_until_free(phone, max_s=600):
    lock = open(f"/tmp/human-{phone}.lock", "w")
    t0 = time.time()
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not other_agents(phone):
                return lock
            fcntl.flock(lock, fcntl.LOCK_UN)
        except BlockingIOError:
            pass
        if time.time() - t0 > max_s:
            sys.exit(f"phone {phone} busy for {max_s} s, giving up")
        log("phone busy, waiting…")
        time.sleep(5)


def watch_time():
    r = random.random()
    if r < 0.12:
        return random.uniform(30, 60), "full"
    if r < 0.55:
        return random.uniform(2, 8), "short"
    return random.uniform(8, 25), "medium"


# ---------------------------------------------------------------- Android (adb)
# Coordinates measured on a 720×1560 screen (gesture navigation): adapt them to your model.
class Android:
    W, H = 720, 1560
    J = 6  # jitter px

    def sh(self, cmd, timeout=60, check=False):
        r = subprocess.run(["adb", *(["-s", ANDROID_SERIAL] if ANDROID_SERIAL else []), "shell", cmd], capture_output=True,
                           text=True, timeout=timeout)
        if check and r.returncode:
            raise RuntimeError(r.stderr or r.stdout)
        return r.stdout

    # --- basic gestures (input motionevent: spaced DOWN/MOVE/UP, each call ≈ 30 ms)
    def _trace(self, pts, hold_start=0.0, hold_end=0.0):
        ev = [f"input motionevent DOWN {int(pts[0][0])} {int(pts[0][1])}"]
        if hold_start:
            ev.append(f"sleep {hold_start:.2f}")
        for x, y in pts[1:]:
            ev.append(f"input motionevent MOVE {int(x)} {int(y)}")
        if hold_end:
            ev.append(f"sleep {hold_end:.2f}")
        ev.append(f"input motionevent UP {int(pts[-1][0])} {int(pts[-1][1])}")
        self.sh("; ".join(ev))

    def jit(self, x, y):
        return (min(self.W - 2, max(1, x + random.randint(-self.J, self.J))),
                min(self.H - 2, max(1, y + random.randint(-self.J, self.J))))

    def tap(self, x, y):
        x, y = self.jit(x, y)
        pts = [(x, y)]
        if random.random() < 0.4:  # slight finger slip
            pts.append((x + random.choice((-1, 1)), y + random.choice((-1, 1))))
        self._trace(pts, hold_start=random.uniform(0.03, 0.11))

    def long_press(self, x, y, duration=None):
        x, y = self.jit(x, y)
        self._trace([(x, y), (x + 1, y + 1)], hold_start=duration or random.uniform(0.8, 1.2))

    def swipe(self, x1, y1, x2, y2, curvature=0.08, n=None, end=0.0):
        self._trace(bezier(self.jit(x1, y1), self.jit(x2, y2), curvature, n), hold_end=end)

    def key(self, code):
        self.sh(f"input keyevent {code}")

    # --- state
    def screen_on(self):
        return "mWakefulness=Awake" in self.sh("dumpsys power | grep mWakefulness=")

    def locked(self):
        return "showing=true" in self.sh("dumpsys window policy | grep -E 'showing='").replace(" ", "")

    def focus(self):
        m = re.search(r"topResumedActivity=ActivityRecord\{\S+ \S+ (\S+)",
                      self.sh("dumpsys activity activities | grep topResumedActivity"))
        return m.group(1) if m else ""

    def tiktok_in_recents(self):
        r = self.sh("dumpsys activity recents | grep -E 'Recent #'")
        return any(p in r for p in TIKTOK_PKG)

    def strip(self):
        """Caption/handle strip at the bottom of the screen (changes from one video to the next)."""
        from PIL import Image
        import io
        png = subprocess.run(["adb", *(["-s", ANDROID_SERIAL] if ANDROID_SERIAL else []), "exec-out", "screencap", "-p"],
                             capture_output=True, timeout=20).stdout
        return Image.open(io.BytesIO(png)).convert("L").crop((0, 1270, 600, 1400)).resize((150, 32))

    def dump(self, timeout=20):
        try:
            out = subprocess.run(["adb", *(["-s", ANDROID_SERIAL] if ANDROID_SERIAL else []), "exec-out", "uiautomator", "dump", "/dev/tty"],
                                 capture_output=True, text=True, timeout=timeout).stdout
        except subprocess.TimeoutExpired:
            return []
        i, j = out.find("<?xml"), out.rfind("</hierarchy>")
        if i < 0 or j < 0:
            return []
        nodes = []
        for n in ET.fromstring(out[i:j + 12]).iter("node"):
            b = re.findall(r"\d+", n.get("bounds", ""))
            if len(b) != 4:
                continue
            x1, y1, x2, y2 = map(int, b)
            nodes.append({"text": n.get("text", ""), "desc": n.get("content-desc", ""),
                          "id": n.get("resource-id", ""), "pkg": n.get("package", ""),
                          "b": (x1, y1, x2, y2), "c": ((x1 + x2) // 2, (y1 + y2) // 2)})
        return nodes

    @staticmethod
    def find(nodes, *names, exact=True, pkg=None):
        for n in nodes:
            if pkg and not n["pkg"].startswith(pkg):
                continue
            for field in (n["text"], n["desc"]):
                c = field.strip().lower()
                for name in names:
                    if (c == name.lower()) if exact else (name.lower() in c):
                        x1, y1, x2, y2 = n["b"]
                        if x2 - x1 > 4 and y2 - y1 > 4:
                            return n
        return None

    def check_captcha(self, nodes=None):
        nodes = self.dump(12) if nodes is None else nodes
        txt = " ".join((n["text"] + " " + n["desc"]).lower() for n in nodes)
        if any(m in txt for m in CAPTCHA_WORDS):
            raise Captcha("captcha on screen")

    # --- system navigation (gesture navigation)
    # "Clear all" button of the Recents screen, in several UI languages
    RECENTS = ("Clear all", "Alle löschen", "Alles löschen", "Tout effacer")

    def home(self):
        """Home gesture (quick swipe from the bottom). Too slow = Recents → try again."""
        for attempt in range(3):
            x = 360 + random.randint(-50, 50)
            self.swipe(x, 1556, x + random.randint(-20, 20), random.randint(1000, 1150), curvature=0.03,
                       n=random.randint(3, 4))
            pause(0.8, 1.3)
            n = self.dump()
            if "launcher" in self.focus().lower() and n and not self.find(n, *self.RECENTS):
                return n
            log("Home gesture: not on the home screen yet, trying again")
        self.key("KEYCODE_HOME"); pause(0.8, 1.2)
        return self.dump()

    def recents(self):
        x = 360 + random.randint(-40, 40)
        pts = bezier(self.jit(x, 1556), self.jit(x + random.randint(-15, 15), random.randint(950, 1080)), 0.03, 7)
        self._trace(pts, hold_end=random.uniform(0.45, 0.7))
        pause(0.9, 1.4)

    def wake(self):
        if not self.screen_on():
            self.key("KEYCODE_WAKEUP"); pause(0.6, 1.2)
        if self.locked():
            self.swipe(360, 1300, 360, 400, n=8); pause(0.6, 1.1)
            subprocess.run(["bash", UNLOCK_SCRIPT], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
            pause(1.0, 1.6)
            if self.locked():
                sys.exit("Android still locked (unlock failed)")
        # possible "isn't responding" dialog (several UI languages)
        n = self.dump()
        b = self.find(n, "Warten", "Wait", "Attendre")
        if b and self.find(n, "reagiert nicht", "isn't responding", "ne répond pas", exact=False):
            log("ANR dialog → Wait"); self.tap(*b["c"]); pause()

    # --- commands
    def open_tiktok(self):
        self.wake()
        n = self.home(); pause()
        for page in range(8):
            if page:
                n = self.dump()
            ic = self.find(n, "TikTok", pkg="com.android.launcher3") or self.find(n, "TikTok")
            if ic and not self.find(n, *self.RECENTS):
                pause(0.3, 1.0); self.tap(*ic["c"]); pause(2.5, 4.0)
                f = self.focus()
                if any(p in f for p in TIKTOK_PKG):
                    log("TikTok opened from its icon"); return
                sys.exit(f"icon tapped but focus = {f}")
            if page == 4:  # nothing to the right: back to the home page, then to the left
                n = self.home(); pause(); continue
            log(f"no TikTok icon on this page, {'next' if page < 4 else 'previous'} page")
            y = random.randint(700, 1000)
            a, b = random.randint(580, 650), random.randint(70, 160)
            if page > 4:
                a, b = b, a
            self.swipe(a, y, b, y + random.randint(-30, 30), 0.05)
            pause(0.8, 1.6)
        sys.exit("TikTok icon not found on the home pages")

    def profile(self):
        n = self.dump(12)
        t = self.find(n, "Profil", "Profile") if n else None
        x, y = t["c"] if t and t["c"][1] > 1300 else (648, 1490)
        pause(0.3, 1.0); self.tap(x, y); pause(1.5, 2.5)

    swipe_mode = None  # None = to check, "curved" (motionevent) or "straight" (input swipe)

    def _straight_swipe(self, x1, y1, x2, y2, d=None):
        x1, y1 = self.jit(x1, y1); x2, y2 = self.jit(x2, y2)
        self.sh(f"input swipe {x1} {y1} {x2} {y2} {d or random.randint(180, 340)}")

    def scroll_one(self):
        x = random.randint(300, 460)
        y1, x2, y2 = random.randint(1100, 1250), x + random.randint(-60, 60), random.randint(330, 520)
        if self.swipe_mode == "straight":
            return self._straight_swipe(x, y1, x2, y2)
        before = self.strip() if self.swipe_mode is None else None
        self.swipe(x, y1, x2, y2, curvature=random.uniform(0.04, 0.12))
        if before is not None:
            from PIL import ImageChops, ImageStat
            time.sleep(1.2)
            diff = ImageStat.Stat(ImageChops.difference(before, self.strip())).mean[0]
            self.swipe_mode = "curved" if diff > 6 else "straight"
            log(f"curved swipe {'accepted' if diff > 6 else 'ignored → falling back to input swipe'} (diff {diff:.1f})")
            if self.swipe_mode == "straight":
                self._straight_swipe(x, y1, x2, y2)

    def hesitate(self):
        if self.swipe_mode == "straight":  # slow, short swipe: the video snaps back
            x, y0 = random.randint(300, 460), random.randint(1100, 1220)
            return self._straight_swipe(x, y0, x + random.randint(-20, 20), y0 - random.randint(250, 400),
                                        random.randint(700, 1100))
        x, y0 = random.randint(300, 460), random.randint(1100, 1220)
        top = y0 - random.randint(280, 480)
        pts = bezier((x, y0), (x + random.randint(-30, 30), top), 0.06, random.randint(6, 9))
        back = bezier(pts[-1], (x + random.randint(-20, 20), y0 - random.randint(20, 120)), 0.04, random.randint(4, 6))
        self._trace(pts + back[1:])

    def previous_video(self):
        x = random.randint(300, 460)
        if self.swipe_mode == "straight":
            return self._straight_swipe(x, random.randint(420, 560), x + random.randint(-50, 50), random.randint(1150, 1300))
        self.swipe(x, random.randint(420, 560), x + random.randint(-50, 50), random.randint(1150, 1300), 0.08)

    def switch_account(self, handle):
        handle = handle.lstrip("@")
        self.profile()
        n = self.dump()
        # display name at the top left, just above the "@handle" line
        at = next((d for d in n if d["text"].startswith("@") and d["b"][1] < 700), None)
        name = None
        if at:
            above = [d for d in n if d["text"] and not d["text"].startswith("@")
                     and d["b"][3] <= at["b"][1] + 6 and d["b"][3] > at["b"][1] - 160]
            name = max(above, key=lambda d: d["b"][3], default=None)
        x, y = name["c"] if name else ((at["c"][0], at["b"][1] - 40) if at else (230, 365))
        pause(); self.long_press(x, y); pause(1.2, 2.0)
        n = self.dump()
        row = self.find(n, handle, exact=False)
        if not row:
            sys.exit(f"row {handle} not found in the account switcher")
        pause(); self.tap(*row["c"]); pause(3.0, 5.0)
        n = self.dump()
        if self.find(n, "@" + handle, exact=True) or self.find(n, "@" + handle, exact=False):
            log(f"active account: @{handle} (checked)")
        else:
            sys.exit(f"@{handle} not seen on the profile after switching")

    def close(self):
        self.recents()
        for attempt in range(2):
            # card of the current app, in the centre. The Launcher ignores motionevents for this gesture
            # (tested) → straight `input swipe` with random endpoints and duration.
            x1, y1 = self.jit(360 + random.randint(-30, 30), random.randint(760, 900))
            x2, y2 = self.jit(x1 + random.randint(-40, 40), random.randint(90, 220))
            self.sh(f"input swipe {x1} {y1} {x2} {y2} {random.randint(160, 280)}")
            pause(0.8, 1.5)
            if not self.tiktok_in_recents():
                log("TikTok closed (app switcher)"); break
            log("TikTok still in Recents, trying again")
        self.home(); pause(0.5, 1.2)
        self.key("KEYCODE_SLEEP")
        log("screen off")

    def type(self, text):
        LONG = {"ä": "a", "ö": "o", "ü": "u", "ß": "s", "Ä": "a", "Ö": "o", "Ü": "u"}

        def keymap():
            n = [x for x in self.dump() if x["pkg"].startswith("com.google.android.inputmethod")]
            m = {}
            for x in n:
                for v in (x["desc"], x["text"]):
                    if len(v) == 1:
                        m.setdefault(v.lower(), x["c"])
            return n, m

        def key_pos(n, *names):
            t = self.find(n, *names)
            return t["c"] if t else None

        nodes, m = keymap()
        if not m:
            sys.exit("Gboard keyboard not visible or keys not exposed to uiautomator")
        # key labels in several keyboard languages
        space = key_pos(nodes, "Leertaste", "Leerzeichen", "Space", "Espace")
        shift = key_pos(nodes, "Umschalttaste", "Umschalt", "Shift", "Maj")
        sym = key_pos(nodes, "?123", "Symbole", "Symbols", "Symboles")
        for ch in text:
            pause(0.08, 0.35)
            if random.random() < 0.06:
                pause(0.5, 1.4)
            base = LONG.get(ch)
            if ch == " " and space:
                self.tap(*space); continue
            if ch.isupper() and shift:
                self.tap(*shift); pause(0.08, 0.25)
            if base:
                bx, by = self.jit(*m[base])
                self.sh(f"input motionevent DOWN {bx} {by}"); time.sleep(random.uniform(0.6, 0.9))
                v = self.find(self.dump(), ch) or self.find(self.dump(), ch.lower())
                if not v:
                    self.sh(f"input motionevent MOVE {bx} {by - 400}; input motionevent UP {bx} {by - 400}")
                    sys.exit(f"variant {ch} not found (long press on {base})")
                vx, vy = v["c"]
                self.sh(f"input motionevent MOVE {(bx + vx) // 2} {(by + vy) // 2}; "
                        f"input motionevent MOVE {vx} {vy}; sleep 0.08; input motionevent UP {vx} {vy}")
                continue
            if ch.lower() in m:
                self.tap(*m[ch.lower()]); continue
            if sym:  # digits / punctuation: symbols page then back
                self.tap(*sym); pause(0.2, 0.5)
                n2, m2 = keymap()
                if ch in m2:
                    self.tap(*m2[ch]); pause(0.15, 0.4)
                    abc = key_pos(n2, "ABC", "Buchstaben", "Letters")
                    if abc:
                        self.tap(*abc)
                    continue
            sys.exit(f"character not handled: {ch!r}")
        log("text typed")

    def screen_off(self):
        self.key("KEYCODE_SLEEP")


# ---------------------------------------------------------------- iPhone (WDA)
class IPhone:
    W, H = 375, 667
    J = 3  # points (= 6 screenshot px)
    B = "http://127.0.0.1:8100"

    def __init__(self):
        sys.path.insert(0, os.path.join(STUDIO, "tools", "iphone"))
        import wda  # existing client (session without waiting for idle)
        self.wda = wda
        self.s = None

    def req(self, m, path, body=None, timeout=40):
        return self.wda.req(m, path, body, timeout)

    def sid(self):
        self.s = self.s or self.wda.session()
        return self.s

    def jit(self, x, y):
        return (min(self.W - 1, max(1, x + random.uniform(-self.J, self.J))),
                min(self.H - 1, max(1, y + random.uniform(-self.J, self.J))))

    def _trace(self, pts, hold_start=0.0, duration=0.3, hold_end=0.0):
        a = [{"type": "pointerMove", "duration": 0, "x": round(pts[0][0], 1), "y": round(pts[0][1], 1)},
             {"type": "pointerDown"}]
        if hold_start:
            a.append({"type": "pause", "duration": int(hold_start * 1000)})
        seg = max(1, len(pts) - 1)
        for x, y in pts[1:]:
            a.append({"type": "pointerMove", "duration": int(duration * 1000 / seg * random.uniform(0.7, 1.3)),
                      "x": round(x, 1), "y": round(y, 1)})
        if hold_end:
            a.append({"type": "pause", "duration": int(hold_end * 1000)})
        a.append({"type": "pointerUp"})
        self.req("POST", f"/session/{self.sid()}/actions",
                 {"actions": [{"type": "pointer", "id": "finger", "parameters": {"pointerType": "touch"},
                               "actions": a}]}, timeout=60)

    def tap(self, x, y):
        x, y = self.jit(x, y)
        self._trace([(x, y)], hold_start=random.uniform(0.06, 0.14))

    def long_press(self, x, y, duration=None):
        x, y = self.jit(x, y)
        self._trace([(x, y), (x + 0.5, y + 0.5)], hold_start=duration or random.uniform(0.8, 1.2), duration=0.05)

    def swipe(self, x1, y1, x2, y2, curvature=0.08, n=None, duration=None):
        pts = bezier(self.jit(x1, y1), self.jit(x2, y2), curvature, n)
        self._trace(pts, duration=duration or random.uniform(0.18, 0.32))

    def home(self):
        self.req("POST", f"/session/{self.sid()}/wda/pressButton", {"name": "home"})

    def locked(self):
        return self.req("GET", "/wda/locked")["value"]

    def wake(self):
        if self.locked():
            self.req("POST", "/wda/unlock"); pause(0.8, 1.4)
        else:  # screen may be off without the lock: one Home press turns it back on
            self.home(); pause(0.6, 1.0)

    def screenshot(self, path):
        self.wda.main(["shot", path])

    def icon(self, label):
        try:
            r = self.req("POST", f"/session/{self.sid()}/elements",
                         {"using": "predicate string", "value": f"label == '{label}' AND type == 'XCUIElementTypeIcon'"},
                         timeout=30)["value"]
        except Exception:
            return None
        for e in r:
            eid = e.get("ELEMENT") or list(e.values())[0]
            rect = self.req("GET", f"/session/{self.sid()}/element/{eid}/rect")["value"]
            return rect
        return None

    def open_tiktok(self):
        self.wake()
        self.home(); pause(0.8, 1.5)
        for page in range(5):
            r = self.icon("TikTok")
            if r and 0 <= r["x"] + r["width"] / 2 <= self.W:
                cx, cy = r["x"] + r["width"] / 2, r["y"] + r["height"] / 2 - 4
                pause(0.3, 1.0); self.tap(cx, cy); pause(2.5, 4.0)
                app = self.req("GET", "/wda/activeAppInfo")["value"].get("bundleId", "")
                log(f"TikTok icon tapped (app in front: {app or '?'})"); return
            # icon on another page: swipe towards it (or to the left by default)
            right = not r or r["x"] > self.W
            log(f"TikTok icon not on this page, {'next' if right else 'previous'} page")
            y = random.uniform(300, 450)
            if right:
                self.swipe(random.uniform(300, 340), y, random.uniform(40, 90), y + random.uniform(-15, 15), 0.05)
            else:
                self.swipe(random.uniform(40, 80), y, random.uniform(290, 340), y + random.uniform(-15, 15), 0.05)
            pause(0.8, 1.6)
        sys.exit("TikTok icon not found")

    def profile(self):
        pause(0.3, 1.0); self.tap(337, 640); pause(1.5, 2.5)

    def scroll_one(self):
        x = random.uniform(150, 230)
        self.swipe(x, random.uniform(420, 480), x + random.uniform(-30, 30), random.uniform(110, 160),
                   curvature=random.uniform(0.04, 0.12))

    def hesitate(self):
        x, y0 = random.uniform(150, 230), random.uniform(430, 480)
        pts = bezier((x, y0), (x + random.uniform(-15, 15), y0 - random.uniform(110, 170)), 0.06, 7)
        back = bezier(pts[-1], (x + random.uniform(-10, 10), y0 - random.uniform(5, 40)), 0.04, 5)
        self._trace(pts + back[1:], duration=random.uniform(0.7, 1.1))

    def previous_video(self):
        x = random.uniform(150, 230)
        self.swipe(x, random.uniform(160, 220), x + random.uniform(-25, 25), random.uniform(480, 540), 0.08)

    def switch_account(self, handle):
        handle = handle.lstrip("@")
        self.profile()
        pause(); self.long_press(random.uniform(45, 110), 90); pause(1.2, 2.0)  # name at the top left
        # NOT TESTED: finding the row inside TikTok requires switching app detection (may freeze WDA)
        s = self.sid()
        base = {"defaultActiveApplication": "com.apple.springboard", "activeAppDetectionPoint": "0,0"}
        try:
            self.req("POST", f"/session/{s}/appium/settings",
                     {"settings": {"activeAppDetectionPoint": "187,333"}}, timeout=20)
            r = self.req("POST", f"/session/{s}/elements",
                         {"using": "predicate string", "value": f"label CONTAINS[c] '{handle}'"}, timeout=25)["value"]
            rect = None
            for e in r:
                eid = e.get("ELEMENT") or list(e.values())[0]
                rr = self.req("GET", f"/session/{s}/element/{eid}/rect", timeout=20)["value"]
                if rr["y"] > 200:
                    rect = rr; break
        except Exception as e:
            rect = None
            log(f"lookup inside TikTok not possible ({e.__class__.__name__})")
        finally:
            try:
                self.req("POST", f"/session/{s}/appium/settings", {"settings": base}, timeout=20)
            except Exception:
                pass
        if not rect:
            out = "/tmp/human_iphone_accounts.png"; self.screenshot(out)
            sys.exit(f"row {handle} not found: screenshot {out}, tap the row with `tap X Y` (points = px/2)")
        pause(); self.tap(rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2); pause(3.0, 5.0)
        out = "/tmp/human_iphone_profile.png"; self.screenshot(out)
        log(f"account tapped; check @{handle} on the screenshot {out}")

    def close(self):
        # The app switcher (double Home) is impossible through WDA: each Home press takes ~0.5 s
        # and WDA serialises them (tested) → back to the home screen (TikTok stays in the background,
        # like for most people) then lock. Never /wda/apps/terminate.
        self.home(); pause(0.6, 1.4)
        self.screen_off()

    def screen_off(self):
        self.req("POST", "/wda/lock")
        log("iPhone locked")

    def type(self, text):
        s = self.sid()
        for i, ch in enumerate(text):
            try:
                self.req("POST", f"/session/{s}/wda/keys", {"value": [ch], "frequency": 30}, timeout=30)
            except Exception as e:
                sys.exit(f"WDA refuses typing at character {i} ({e}): keyboard not shown?")
            time.sleep(random.uniform(0.1, 0.4) + (random.uniform(0.4, 1.2) if random.random() < 0.06 else 0))
        log("text typed")

    def check_captcha(self, nodes=None):
        pass  # no element reading inside TikTok on iPhone (WDA freezes)


# ---------------------------------------------------------------- shared scroll
def scroll(phone, n):
    for i in range(n):
        d, kind = watch_time()
        log(f"video {i + 1}/{n}: {d:.0f} s ({kind})")
        time.sleep(d)
        if random.random() < 0.07:
            log("hesitation"); phone.hesitate(); pause(0.6, 2.0)
        phone.scroll_one(); pause(0.3, 1.0)
        if random.random() < 0.02 and i:
            log("back one video"); pause(0.5, 1.5); phone.previous_video()
            time.sleep(random.uniform(3, 10)); phone.scroll_one(); pause(0.3, 1.0)
        if isinstance(phone, Android) and random.random() < 0.15:
            phone.check_captcha()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--phone", choices=("iphone", "android"), required=True)
    p.add_argument("cmd")
    p.add_argument("args", nargs="*")
    a = p.parse_args()
    lock = wait_until_free(a.phone)
    phone = Android() if a.phone == "android" else IPhone()
    try:
        c, x = a.cmd, a.args
        if c == "open-tiktok":
            phone.open_tiktok()
        elif c == "scroll":
            scroll(phone, int(x[0]))
        elif c == "profile":
            phone.profile()
        elif c == "switch-account":
            phone.switch_account(x[0])
        elif c == "close":
            phone.close()
        elif c == "type":
            phone.type(" ".join(x))
        elif c == "tap":
            phone.tap(float(x[0]), float(x[1]))
        elif c == "long-press":
            phone.long_press(float(x[0]), float(x[1]))
        elif c == "swipe":
            phone.swipe(*map(float, x[:4]))
        else:
            p.error(f"unknown command: {c}")
    except Captcha as e:
        log(f"STOP: {e} — do not solve anything, tell the user")
        sys.exit(3)
    finally:
        lock.close()


if __name__ == "__main__":
    main()
