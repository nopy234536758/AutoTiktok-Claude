#!/usr/bin/env python3
"""humain.py — piloter un iPhone (WebDriverAgent) et un Android (adb) À VITESSE HUMAINE.

USAGE
  python3 outils/tel/humain.py --tel android|iphone <commande> [args]

  ouvrir-tiktok          réveille/déverrouille, écran d'accueil (bouton/geste Home), cherche
                         l'ICÔNE TikTok (pages suivantes si besoin) et la touche.
  scroll N               fait défiler N vidéos du « Pour toi » : visionnage 2-25 s (parfois en
                         entier), hésitations (swipe amorcé puis relâché), rarement retour d'une vidéo.
  profil                 touche l'onglet Profil.
  changer-compte HANDLE  appui long sur le nom du profil, touche la ligne HANDLE, vérifie @HANDLE.
  fermer                 Android : sélecteur d'applis + carte glissée vers le haut, puis KEYCODE_SLEEP.
                         iPhone : bouton Home puis verrouillage (sélecteur impossible, voir limites).
  taper "texte"          tape le texte touche par touche sur le clavier à l'écran (clavier déjà ouvert).
  tap X Y | appui-long X Y | glisser X1 Y1 X2 Y2
                         gestes unitaires humanisés (Android : pixels 720×1560 ;
                         iPhone : POINTS 375×667 = pixels de capture ÷ 2).

  Exemple : humain.py --tel android ouvrir-tiktok && humain.py --tel android profil && humain.py --tel android fermer

RÈGLES APPLIQUÉES
  - Délais aléatoires 0,3-2 s entre gestes, tap décalé de ±6 px (±3 pt sur iPhone), appui 60-150 ms.
  - Swipes courbes (Bézier) à vitesse variable, plusieurs points de passage.
  - Jamais : am start / monkey, WDA launch/activate/terminate, presse-papiers, `input text`.
  - Avant de commencer : attend qu'aucun autre agent n'utilise le téléphone (pgrep wda.py|adb + verrou).
  - Captcha repéré (Android, uiautomator) → arrêt immédiat, code de sortie 3 : prévenir l'utilisateur.

LIMITES CONNUES
  - Android : SELinux interdit d'écrire dans /dev/input → gestes injectés par `input motionevent`
    (source « virtuelle », mais avec vrais DOWN/MOVE/UP espacés et courbes). Home/Récents = gestes
    de navigation (balayage depuis le bas) ; repli sur KEYCODE_HOME/APP_SWITCH si le geste échoue.
  - Android : `uiautomator dump` échoue souvent pendant qu'une vidéo joue → repli sur des coordonnées.
  - Android taper : Gboard doit exposer ses touches à uiautomator (non testé) ; ä/ö/ü/ß par appui long
    puis glissé vers la variante ; emojis non gérés (passer par le sélecteur d'emojis à la main).
  - Android : le Launcher ignore les motionevent pour fermer une carte des Récents → `input swipe`
    (droit, durée/extrémités aléatoires) ; idem pour le feed si le 1er swipe courbe n'est pas pris
    (contrôle automatique sur la bande légende, au 1er swipe de `scroll`).
  - iPhone fermer : double appui Home impossible (WDA ~0,5 s par appui, sérialisé) → Home + verrou,
    TikTok reste en arrière-plan. Pas de détection de captcha sur iPhone : regarder les captures.
  - iPhone : les recherches d'éléments ne marchent que sur SpringBoard (sinon WDA fige dans TikTok) →
    dans TikTok tout se fait aux coordonnées. changer-compte iPhone : NON testé, cherche le HANDLE en
    basculant temporairement la détection d'appli (peut figer) ; à défaut, capture + `tap X Y`.
  - iPhone taper : /wda/keys caractère par caractère (WDA refuse si le clavier n'est pas affiché).
"""
import argparse, fcntl, json, math, os, random, re, subprocess, sys, time
import urllib.request
import xml.etree.ElementTree as ET

ICI = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(os.path.dirname(ICI))
sys.path.insert(0, os.path.join(STUDIO, "outils"))
from reglages import reglage, secret  # noqa: E402
# Script de déverrouillage Android (schéma ou code), rangé hors du dépôt dans SECRETS_DIR.
SCHEMA = secret("android_deverrouillage.sh")
SERIE_ANDROID = reglage("ANDROID_SERIAL")  # numéro de série adb (adb devices)
TIKTOK_PKG = ("com.zhiliaoapp.musically", "com.ss.android.ugc.trill")
MOTS_CAPTCHA = ("captcha", "puzzle", "schieberegler", "slider", "verify", "überprüf",
                "bestätige, dass", "vérifi", "drag the")


class Captcha(Exception):
    pass


# ---------------------------------------------------------------- outils communs
def pause(a=0.3, b=2.0):
    time.sleep(random.uniform(a, b))


def log(*m):
    print("[humain]", *m, flush=True)


def bezier(p0, p1, courbure=0.08, n=None):
    """Points d'un tracé courbe p0→p1 ; espacement « vitesse variable » (lent-rapide-lent)."""
    (x0, y0), (x1, y1) = p0, p1
    L = math.hypot(x1 - x0, y1 - y0) or 1
    # point de contrôle décalé perpendiculairement
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    nx, ny = -(y1 - y0) / L, (x1 - x0) / L
    d = L * random.uniform(-courbure, courbure)
    cx, cy = mx + nx * d, my + ny * d
    n = n or random.randint(8, 13)
    pts = []
    for i in range(n + 1):
        t = i / n
        # accélère puis ralentit un peu, sans jamais s'arrêter (un flick garde de la vitesse)
        u = 0.5 - 0.5 * math.cos(math.pi * t) if random.random() < 0.5 else t ** 1.6
        u = 0.7 * u + 0.3 * t
        x = (1 - u) ** 2 * x0 + 2 * (1 - u) * u * cx + u ** 2 * x1
        y = (1 - u) ** 2 * y0 + 2 * (1 - u) * u * cy + u ** 2 * y1
        pts.append((x + random.uniform(-1.5, 1.5), y + random.uniform(-1.5, 1.5)))
    return pts


def autres_agents():
    """Autres process qui pilotent un téléphone (hors serveur adb et nous-mêmes)."""
    r = subprocess.run(["pgrep", "-fa", r"wda\.py|adb"], capture_output=True, text=True)
    moi = {os.getpid(), os.getppid()}
    lignes = []
    for l in r.stdout.splitlines():
        pid, _, cmd = l.partition(" ")
        if int(pid) in moi or "fork-server" in cmd or "pgrep" in cmd or "humain.py" in cmd:
            continue
        lignes.append(l)
    return lignes


def attendre_libre(tel, max_s=600):
    verrou = open(f"/tmp/humain-{tel}.lock", "w")
    t0 = time.time()
    while True:
        try:
            fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not autres_agents():
                return verrou
            fcntl.flock(verrou, fcntl.LOCK_UN)
        except BlockingIOError:
            pass
        if time.time() - t0 > max_s:
            sys.exit(f"téléphone {tel} occupé depuis {max_s} s, abandon")
        log("téléphone occupé, j'attends…")
        time.sleep(5)


def duree_visionnage():
    r = random.random()
    if r < 0.12:
        return random.uniform(30, 60), "en entier"
    if r < 0.55:
        return random.uniform(2, 8), "court"
    return random.uniform(8, 25), "moyen"


# ---------------------------------------------------------------- Android (adb)
# Coordonnées relevées sur un écran 720×1560 (navigation par gestes) : adapte-les à ton modèle.
class Android:
    W, H = 720, 1560
    J = 6  # jitter px

    def sh(self, cmd, timeout=60, check=False):
        r = subprocess.run(["adb", *(["-s", SERIE_ANDROID] if SERIE_ANDROID else []), "shell", cmd], capture_output=True,
                           text=True, timeout=timeout)
        if check and r.returncode:
            raise RuntimeError(r.stderr or r.stdout)
        return r.stdout

    # --- gestes de base (input motionevent : DOWN/MOVE/UP espacés, chaque appel ≈ 30 ms)
    def _trace(self, pts, maintien_debut=0.0, maintien_fin=0.0):
        ev = [f"input motionevent DOWN {int(pts[0][0])} {int(pts[0][1])}"]
        if maintien_debut:
            ev.append(f"sleep {maintien_debut:.2f}")
        for x, y in pts[1:]:
            ev.append(f"input motionevent MOVE {int(x)} {int(y)}")
        if maintien_fin:
            ev.append(f"sleep {maintien_fin:.2f}")
        ev.append(f"input motionevent UP {int(pts[-1][0])} {int(pts[-1][1])}")
        self.sh("; ".join(ev))

    def jit(self, x, y):
        return (min(self.W - 2, max(1, x + random.randint(-self.J, self.J))),
                min(self.H - 2, max(1, y + random.randint(-self.J, self.J))))

    def tap(self, x, y):
        x, y = self.jit(x, y)
        pts = [(x, y)]
        if random.random() < 0.4:  # léger glissement du doigt
            pts.append((x + random.choice((-1, 1)), y + random.choice((-1, 1))))
        self._trace(pts, maintien_debut=random.uniform(0.03, 0.11))

    def appui_long(self, x, y, duree=None):
        x, y = self.jit(x, y)
        self._trace([(x, y), (x + 1, y + 1)], maintien_debut=duree or random.uniform(0.8, 1.2))

    def glisser(self, x1, y1, x2, y2, courbure=0.08, n=None, fin=0.0):
        self._trace(bezier(self.jit(x1, y1), self.jit(x2, y2), courbure, n), maintien_fin=fin)

    def key(self, code):
        self.sh(f"input keyevent {code}")

    # --- état
    def ecran_allume(self):
        return "mWakefulness=Awake" in self.sh("dumpsys power | grep mWakefulness=")

    def verrouille(self):
        return "showing=true" in self.sh("dumpsys window policy | grep -E 'showing='").replace(" ", "")

    def focus(self):
        m = re.search(r"topResumedActivity=ActivityRecord\{\S+ \S+ (\S+)",
                      self.sh("dumpsys activity activities | grep topResumedActivity"))
        return m.group(1) if m else ""

    def tiktok_en_recents(self):
        r = self.sh("dumpsys activity recents | grep -E 'Recent #'")
        return any(p in r for p in TIKTOK_PKG)

    def bande(self):
        """Bande légende/pseudo du bas de l'écran (change d'une vidéo à l'autre)."""
        from PIL import Image
        import io
        png = subprocess.run(["adb", *(["-s", SERIE_ANDROID] if SERIE_ANDROID else []), "exec-out", "screencap", "-p"],
                             capture_output=True, timeout=20).stdout
        return Image.open(io.BytesIO(png)).convert("L").crop((0, 1270, 600, 1400)).resize((150, 32))

    def dump(self, timeout=20):
        try:
            out = subprocess.run(["adb", *(["-s", SERIE_ANDROID] if SERIE_ANDROID else []), "exec-out", "uiautomator", "dump", "/dev/tty"],
                                 capture_output=True, text=True, timeout=timeout).stdout
        except subprocess.TimeoutExpired:
            return []
        i, j = out.find("<?xml"), out.rfind("</hierarchy>")
        if i < 0 or j < 0:
            return []
        noeuds = []
        for n in ET.fromstring(out[i:j + 12]).iter("node"):
            b = re.findall(r"\d+", n.get("bounds", ""))
            if len(b) != 4:
                continue
            x1, y1, x2, y2 = map(int, b)
            noeuds.append({"text": n.get("text", ""), "desc": n.get("content-desc", ""),
                           "id": n.get("resource-id", ""), "pkg": n.get("package", ""),
                           "b": (x1, y1, x2, y2), "c": ((x1 + x2) // 2, (y1 + y2) // 2)})
        return noeuds

    @staticmethod
    def cherche(noeuds, *noms, exact=True, pkg=None):
        for n in noeuds:
            if pkg and not n["pkg"].startswith(pkg):
                continue
            for champ in (n["text"], n["desc"]):
                c = champ.strip().lower()
                for nom in noms:
                    if (c == nom.lower()) if exact else (nom.lower() in c):
                        x1, y1, x2, y2 = n["b"]
                        if x2 - x1 > 4 and y2 - y1 > 4:
                            return n
        return None

    def verifier_captcha(self, noeuds=None):
        noeuds = self.dump(12) if noeuds is None else noeuds
        txt = " ".join((n["text"] + " " + n["desc"]).lower() for n in noeuds)
        if any(m in txt for m in MOTS_CAPTCHA):
            raise Captcha("captcha à l'écran")

    # --- navigation système (navigation par gestes)
    RECENTS = ("Clear all", "Alle löschen", "Alles löschen", "Tout effacer")

    def accueil(self):
        """Geste Home (balayage rapide depuis le bas). Trop lent = Récents → on recommence."""
        for essai in range(3):
            x = 360 + random.randint(-50, 50)
            self.glisser(x, 1556, x + random.randint(-20, 20), random.randint(1000, 1150), courbure=0.03,
                         n=random.randint(3, 4))
            pause(0.8, 1.3)
            n = self.dump()
            if "launcher" in self.focus().lower() and n and not self.cherche(n, *self.RECENTS):
                return n
            log("geste Home : pas encore l'accueil, je recommence")
        self.key("KEYCODE_HOME"); pause(0.8, 1.2)
        return self.dump()

    def recents(self):
        x = 360 + random.randint(-40, 40)
        pts = bezier(self.jit(x, 1556), self.jit(x + random.randint(-15, 15), random.randint(950, 1080)), 0.03, 7)
        self._trace(pts, maintien_fin=random.uniform(0.45, 0.7))
        pause(0.9, 1.4)

    def reveiller(self):
        if not self.ecran_allume():
            self.key("KEYCODE_WAKEUP"); pause(0.6, 1.2)
        if self.verrouille():
            self.glisser(360, 1300, 360, 400, n=8); pause(0.6, 1.1)
            subprocess.run(["bash", SCHEMA], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
            pause(1.0, 1.6)
            if self.verrouille():
                sys.exit("Android toujours verrouillé (schéma raté)")
        # dialogue « ne répond pas » éventuel
        n = self.dump()
        b = self.cherche(n, "Warten", "Wait", "Attendre")
        if b and self.cherche(n, "reagiert nicht", "isn't responding", "ne répond pas", exact=False):
            log("dialogue ANR → Warten"); self.tap(*b["c"]); pause()

    # --- commandes
    def ouvrir_tiktok(self):
        self.reveiller()
        n = self.accueil(); pause()
        for page in range(8):
            if page:
                n = self.dump()
            ic = self.cherche(n, "TikTok", pkg="com.android.launcher3") or self.cherche(n, "TikTok")
            if ic and not self.cherche(n, *self.RECENTS):
                pause(0.3, 1.0); self.tap(*ic["c"]); pause(2.5, 4.0)
                f = self.focus()
                if any(p in f for p in TIKTOK_PKG):
                    log("TikTok ouvert par l'icône"); return
                sys.exit(f"icône touchée mais focus = {f}")
            if page == 4:  # rien vers la droite : retour à la page d'accueil puis vers la gauche
                n = self.accueil(); pause(); continue
            log(f"pas d'icône TikTok sur cette page, page {'suivante' if page < 4 else 'précédente'}")
            y = random.randint(700, 1000)
            a, b = random.randint(580, 650), random.randint(70, 160)
            if page > 4:
                a, b = b, a
            self.glisser(a, y, b, y + random.randint(-30, 30), 0.05)
            pause(0.8, 1.6)
        sys.exit("icône TikTok introuvable sur les pages d'accueil")

    def profil(self):
        n = self.dump(12)
        t = self.cherche(n, "Profil", "Profile") if n else None
        x, y = t["c"] if t and t["c"][1] > 1300 else (648, 1490)
        pause(0.3, 1.0); self.tap(x, y); pause(1.5, 2.5)

    mode_swipe = None  # None = à vérifier, "courbe" (motionevent) ou "droit" (input swipe)

    def _swipe_droit(self, x1, y1, x2, y2, d=None):
        x1, y1 = self.jit(x1, y1); x2, y2 = self.jit(x2, y2)
        self.sh(f"input swipe {x1} {y1} {x2} {y2} {d or random.randint(180, 340)}")

    def scroll_un(self):
        x = random.randint(300, 460)
        y1, x2, y2 = random.randint(1100, 1250), x + random.randint(-60, 60), random.randint(330, 520)
        if self.mode_swipe == "droit":
            return self._swipe_droit(x, y1, x2, y2)
        avant = self.bande() if self.mode_swipe is None else None
        self.glisser(x, y1, x2, y2, courbure=random.uniform(0.04, 0.12))
        if avant is not None:
            from PIL import ImageChops, ImageStat
            time.sleep(1.2)
            diff = ImageStat.Stat(ImageChops.difference(avant, self.bande())).mean[0]
            self.mode_swipe = "courbe" if diff > 6 else "droit"
            log(f"swipe courbe {'accepté' if diff > 6 else 'ignoré → repli input swipe'} (écart {diff:.1f})")
            if self.mode_swipe == "droit":
                self._swipe_droit(x, y1, x2, y2)

    def hesiter(self):
        if self.mode_swipe == "droit":  # swipe lent et court : la vidéo revient en place
            x, y0 = random.randint(300, 460), random.randint(1100, 1220)
            return self._swipe_droit(x, y0, x + random.randint(-20, 20), y0 - random.randint(250, 400),
                                     random.randint(700, 1100))
        x, y0 = random.randint(300, 460), random.randint(1100, 1220)
        haut = y0 - random.randint(280, 480)
        pts = bezier((x, y0), (x + random.randint(-30, 30), haut), 0.06, random.randint(6, 9))
        retour = bezier(pts[-1], (x + random.randint(-20, 20), y0 - random.randint(20, 120)), 0.04, random.randint(4, 6))
        self._trace(pts + retour[1:])

    def retour_video(self):
        x = random.randint(300, 460)
        if self.mode_swipe == "droit":
            return self._swipe_droit(x, random.randint(420, 560), x + random.randint(-50, 50), random.randint(1150, 1300))
        self.glisser(x, random.randint(420, 560), x + random.randint(-50, 50), random.randint(1150, 1300), 0.08)

    def changer_compte(self, handle):
        handle = handle.lstrip("@")
        self.profil()
        n = self.dump()
        # nom affiché en haut à gauche, juste au-dessus de la ligne « @pseudo »
        arob = next((d for d in n if d["text"].startswith("@") and d["b"][1] < 700), None)
        nom = None
        if arob:
            dessus = [d for d in n if d["text"] and not d["text"].startswith("@")
                      and d["b"][3] <= arob["b"][1] + 6 and d["b"][3] > arob["b"][1] - 160]
            nom = max(dessus, key=lambda d: d["b"][3], default=None)
        x, y = nom["c"] if nom else ((arob["c"][0], arob["b"][1] - 40) if arob else (230, 365))
        pause(); self.appui_long(x, y); pause(1.2, 2.0)
        n = self.dump()
        ligne = self.cherche(n, handle, exact=False)
        if not ligne:
            sys.exit(f"ligne {handle} introuvable dans le sélecteur de comptes")
        pause(); self.tap(*ligne["c"]); pause(3.0, 5.0)
        n = self.dump()
        if self.cherche(n, "@" + handle, exact=True) or self.cherche(n, "@" + handle, exact=False):
            log(f"compte actif : @{handle} (vérifié)")
        else:
            sys.exit(f"@{handle} non vu sur le profil après changement")

    def fermer(self):
        self.recents()
        for essai in range(2):
            # carte de l'appli courante, au centre. Le Launcher ignore les motionevent pour ce geste
            # (testé) → `input swipe` (droit) avec extrémités et durée aléatoires.
            x1, y1 = self.jit(360 + random.randint(-30, 30), random.randint(760, 900))
            x2, y2 = self.jit(x1 + random.randint(-40, 40), random.randint(90, 220))
            self.sh(f"input swipe {x1} {y1} {x2} {y2} {random.randint(160, 280)}")
            pause(0.8, 1.5)
            if not self.tiktok_en_recents():
                log("TikTok fermé (sélecteur d'applis)"); break
            log("TikTok encore dans les récents, nouvel essai")
        self.accueil(); pause(0.5, 1.2)
        self.key("KEYCODE_SLEEP")
        log("écran éteint")

    def taper(self, texte):
        LONG = {"ä": "a", "ö": "o", "ü": "u", "ß": "s", "Ä": "a", "Ö": "o", "Ü": "u"}

        def carte():
            n = [x for x in self.dump() if x["pkg"].startswith("com.google.android.inputmethod")]
            m = {}
            for x in n:
                for v in (x["desc"], x["text"]):
                    if len(v) == 1:
                        m.setdefault(v.lower(), x["c"])
            return n, m

        def touche(n, *noms):
            t = self.cherche(n, *noms)
            return t["c"] if t else None

        noeuds, m = carte()
        if not m:
            sys.exit("clavier Gboard non visible ou touches non exposées à uiautomator")
        espace = touche(noeuds, "Leertaste", "Leerzeichen", "Space", "Espace")
        shift = touche(noeuds, "Umschalttaste", "Umschalt", "Shift", "Maj")
        sym = touche(noeuds, "?123", "Symbole", "Symbols", "Symboles")
        for ch in texte:
            pause(0.08, 0.35)
            if random.random() < 0.06:
                pause(0.5, 1.4)
            base = LONG.get(ch)
            if ch == " " and espace:
                self.tap(*espace); continue
            if ch.isupper() and shift:
                self.tap(*shift); pause(0.08, 0.25)
            if base:
                bx, by = self.jit(*m[base])
                self.sh(f"input motionevent DOWN {bx} {by}"); time.sleep(random.uniform(0.6, 0.9))
                v = self.cherche(self.dump(), ch) or self.cherche(self.dump(), ch.lower())
                if not v:
                    self.sh(f"input motionevent MOVE {bx} {by - 400}; input motionevent UP {bx} {by - 400}")
                    sys.exit(f"variante {ch} introuvable (appui long sur {base})")
                vx, vy = v["c"]
                self.sh(f"input motionevent MOVE {(bx + vx) // 2} {(by + vy) // 2}; "
                        f"input motionevent MOVE {vx} {vy}; sleep 0.08; input motionevent UP {vx} {vy}")
                continue
            if ch.lower() in m:
                self.tap(*m[ch.lower()]); continue
            if sym:  # chiffres / ponctuation : page symboles puis retour
                self.tap(*sym); pause(0.2, 0.5)
                n2, m2 = carte()
                if ch in m2:
                    self.tap(*m2[ch]); pause(0.15, 0.4)
                    abc = touche(n2, "ABC", "Buchstaben", "Letters")
                    if abc:
                        self.tap(*abc)
                    continue
            sys.exit(f"caractère non géré : {ch!r}")
        log("texte tapé")

    def eteindre(self):
        self.key("KEYCODE_SLEEP")


# ---------------------------------------------------------------- iPhone (WDA)
class IPhone:
    W, H = 375, 667
    J = 3  # points (= 6 px de capture)
    B = "http://127.0.0.1:8100"

    def __init__(self):
        sys.path.insert(0, os.path.join(STUDIO, "outils", "iphone"))
        import wda  # client existant (session sans attente d'inactivité)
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

    def _trace(self, pts, maintien_debut=0.0, duree=0.3, maintien_fin=0.0):
        a = [{"type": "pointerMove", "duration": 0, "x": round(pts[0][0], 1), "y": round(pts[0][1], 1)},
             {"type": "pointerDown"}]
        if maintien_debut:
            a.append({"type": "pause", "duration": int(maintien_debut * 1000)})
        seg = max(1, len(pts) - 1)
        for x, y in pts[1:]:
            a.append({"type": "pointerMove", "duration": int(duree * 1000 / seg * random.uniform(0.7, 1.3)),
                      "x": round(x, 1), "y": round(y, 1)})
        if maintien_fin:
            a.append({"type": "pause", "duration": int(maintien_fin * 1000)})
        a.append({"type": "pointerUp"})
        self.req("POST", f"/session/{self.sid()}/actions",
                 {"actions": [{"type": "pointer", "id": "doigt", "parameters": {"pointerType": "touch"},
                               "actions": a}]}, timeout=60)

    def tap(self, x, y):
        x, y = self.jit(x, y)
        self._trace([(x, y)], maintien_debut=random.uniform(0.06, 0.14))

    def appui_long(self, x, y, duree=None):
        x, y = self.jit(x, y)
        self._trace([(x, y), (x + 0.5, y + 0.5)], maintien_debut=duree or random.uniform(0.8, 1.2), duree=0.05)

    def glisser(self, x1, y1, x2, y2, courbure=0.08, n=None, duree=None):
        pts = bezier(self.jit(x1, y1), self.jit(x2, y2), courbure, n)
        self._trace(pts, duree=duree or random.uniform(0.18, 0.32))

    def accueil(self):
        self.req("POST", f"/session/{self.sid()}/wda/pressButton", {"name": "home"})

    def verrouille(self):
        return self.req("GET", "/wda/locked")["value"]

    def reveiller(self):
        if self.verrouille():
            self.req("POST", "/wda/unlock"); pause(0.8, 1.4)
        else:  # écran peut-être éteint sans verrou : un appui Home le rallume
            self.accueil(); pause(0.6, 1.0)

    def capture(self, chemin):
        self.wda.main(["shot", chemin])

    def icone(self, label):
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

    def ouvrir_tiktok(self):
        self.reveiller()
        self.accueil(); pause(0.8, 1.5)
        for page in range(5):
            r = self.icone("TikTok")
            if r and 0 <= r["x"] + r["width"] / 2 <= self.W:
                cx, cy = r["x"] + r["width"] / 2, r["y"] + r["height"] / 2 - 4
                pause(0.3, 1.0); self.tap(cx, cy); pause(2.5, 4.0)
                app = self.req("GET", "/wda/activeAppInfo")["value"].get("bundleId", "")
                log(f"icône TikTok touchée (appli au premier plan : {app or '?'})"); return
            # icône sur une autre page : glisser vers elle (ou vers la gauche par défaut)
            droite = not r or r["x"] > self.W
            log(f"icône TikTok pas sur cette page, page {'suivante' if droite else 'précédente'}")
            y = random.uniform(300, 450)
            if droite:
                self.glisser(random.uniform(300, 340), y, random.uniform(40, 90), y + random.uniform(-15, 15), 0.05)
            else:
                self.glisser(random.uniform(40, 80), y, random.uniform(290, 340), y + random.uniform(-15, 15), 0.05)
            pause(0.8, 1.6)
        sys.exit("icône TikTok introuvable")

    def profil(self):
        pause(0.3, 1.0); self.tap(337, 640); pause(1.5, 2.5)

    def scroll_un(self):
        x = random.uniform(150, 230)
        self.glisser(x, random.uniform(420, 480), x + random.uniform(-30, 30), random.uniform(110, 160),
                     courbure=random.uniform(0.04, 0.12))

    def hesiter(self):
        x, y0 = random.uniform(150, 230), random.uniform(430, 480)
        pts = bezier((x, y0), (x + random.uniform(-15, 15), y0 - random.uniform(110, 170)), 0.06, 7)
        retour = bezier(pts[-1], (x + random.uniform(-10, 10), y0 - random.uniform(5, 40)), 0.04, 5)
        self._trace(pts + retour[1:], duree=random.uniform(0.7, 1.1))

    def retour_video(self):
        x = random.uniform(150, 230)
        self.glisser(x, random.uniform(160, 220), x + random.uniform(-25, 25), random.uniform(480, 540), 0.08)

    def changer_compte(self, handle):
        handle = handle.lstrip("@")
        self.profil()
        pause(); self.appui_long(random.uniform(45, 110), 90); pause(1.2, 2.0)  # nom en haut à gauche
        # NON TESTÉ : chercher la ligne dans TikTok demande de basculer la détection d'appli (peut figer WDA)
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
            log(f"recherche dans TikTok impossible ({e.__class__.__name__})")
        finally:
            try:
                self.req("POST", f"/session/{s}/appium/settings", {"settings": base}, timeout=20)
            except Exception:
                pass
        if not rect:
            out = "/tmp/humain_iphone_comptes.png"; self.capture(out)
            sys.exit(f"ligne {handle} non trouvée : capture {out}, toucher la ligne avec `tap X Y` (points = px/2)")
        pause(); self.tap(rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2); pause(3.0, 5.0)
        out = "/tmp/humain_iphone_profil.png"; self.capture(out)
        log(f"compte touché ; vérifier @{handle} sur la capture {out}")

    def fermer(self):
        # Le sélecteur d'applis (double Home) est impossible via WDA : chaque appui Home prend ~0,5 s
        # et WDA les sérialise (testé) → retour à l'accueil (TikTok reste en arrière-plan,
        # comme chez la plupart des gens) puis verrouillage. Jamais /wda/apps/terminate.
        self.accueil(); pause(0.6, 1.4)
        self.eteindre()

    def eteindre(self):
        self.req("POST", "/wda/lock")
        log("iPhone verrouillé")

    def taper(self, texte):
        s = self.sid()
        for i, ch in enumerate(texte):
            try:
                self.req("POST", f"/session/{s}/wda/keys", {"value": [ch], "frequency": 30}, timeout=30)
            except Exception as e:
                sys.exit(f"WDA refuse la frappe au caractère {i} ({e}) : clavier non affiché ?")
            time.sleep(random.uniform(0.1, 0.4) + (random.uniform(0.4, 1.2) if random.random() < 0.06 else 0))
        log("texte tapé")

    def verifier_captcha(self, noeuds=None):
        pass  # pas de lecture d'éléments dans TikTok sur iPhone (WDA fige)


# ---------------------------------------------------------------- scroll commun
def scroll(tel, n):
    for i in range(n):
        d, genre = duree_visionnage()
        log(f"vidéo {i + 1}/{n} : {d:.0f} s ({genre})")
        time.sleep(d)
        if random.random() < 0.07:
            log("hésitation"); tel.hesiter(); pause(0.6, 2.0)
        tel.scroll_un(); pause(0.3, 1.0)
        if random.random() < 0.02 and i:
            log("retour d'une vidéo"); pause(0.5, 1.5); tel.retour_video()
            time.sleep(random.uniform(3, 10)); tel.scroll_un(); pause(0.3, 1.0)
        if isinstance(tel, Android) and random.random() < 0.15:
            tel.verifier_captcha()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tel", choices=("iphone", "android"), required=True)
    p.add_argument("cmd")
    p.add_argument("args", nargs="*")
    a = p.parse_args()
    verrou = attendre_libre(a.tel)
    tel = Android() if a.tel == "android" else IPhone()
    try:
        c, x = a.cmd, a.args
        if c == "ouvrir-tiktok":
            tel.ouvrir_tiktok()
        elif c == "scroll":
            scroll(tel, int(x[0]))
        elif c == "profil":
            tel.profil()
        elif c == "changer-compte":
            tel.changer_compte(x[0])
        elif c == "fermer":
            tel.fermer()
        elif c == "taper":
            tel.taper(" ".join(x))
        elif c == "tap":
            tel.tap(float(x[0]), float(x[1]))
        elif c == "appui-long":
            tel.appui_long(float(x[0]), float(x[1]))
        elif c == "glisser":
            tel.glisser(*map(float, x[:4]))
        else:
            p.error(f"commande inconnue : {c}")
    except Captcha as e:
        log(f"STOP : {e} — ne rien résoudre, prévenir l'utilisateur")
        sys.exit(3)
    finally:
        verrou.close()


if __name__ == "__main__":
    main()
