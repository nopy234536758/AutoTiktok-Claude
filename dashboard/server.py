#!/usr/bin/env python3
"""Jarvis dashboard (Money / To-do / In progress / Review / Create): Python standard library only.

Environment variables (see env.example):
  HOST (127.0.0.1), PORT (8765), TOKEN (write token sent as X-Token; empty = writes refused),
  DATA_DIR (./data next to this file), CHANNELS / VOICES / MUSIC (Create tab lists, empty by default),
  ALIASES, CURRENCY (EUR), FUSEAU (time zone, UTC), MEDIA_DIR, MEDIA_VUES_DIR, MEDIA_REVUE_DIR, RETRAIT_HEURES.
Identifiers and API field names are French (revenus = revenue, encours = in progress, revue = review, ...).
"""
import csv
import hashlib
import hmac
import json
import math
import os
import re
import shutil
import tempfile
import threading
import time
import unicodedata
from datetime import datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, "static")
DATA = os.path.abspath(os.environ.get("DATA_DIR") or os.path.join(BASE, "data"))
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8765"))
TOKEN = os.environ.get("TOKEN", "")

F_REVENUS = os.path.join(DATA, "revenus.csv")
F_ENCOURS = os.path.join(DATA, "encours.json")
F_TODO = os.path.join(DATA, "todo.json")
F_REVIEWS = os.path.join(DATA, "reviews.json")
F_VIDEOS = os.path.join(DATA, "videos.json")
F_REVUES = os.path.join(DATA, "revues.json")
F_COMMANDES = os.path.join(DATA, "commandes.json")
F_SCRIPTS = os.path.join(DATA, "scripts.json")
def liste_env(nom):
    """Liste séparée par des virgules dans une variable d'environnement (vide par défaut)."""
    return [x.strip() for x in os.environ.get(nom, "").split(",") if x.strip()]


# Comptes / chaînes, voix et musiques proposés dans l'onglet « Créer » (configurables, rien en dur).
CMD_CHAINES = tuple(liste_env("CHANNELS"))
CMD_VOIX = liste_env("VOICES")
CMD_MUSIQUES = liste_env("MUSIC")
DEVISE = os.environ.get("CURRENCY", "EUR")[:8]   # symbole ou code affiché après les montants
CMD_TEXTES = {"reference": 500, "sujet": 300, "voix": 40, "musique": 80, "musique_autre": 300, "duree": 20,
              "modele": 10, "effort": 10, "style": 300, "clips": 3000, "heure": 5, "note": 1000}
MEDIA = os.path.abspath(os.environ.get("MEDIA_DIR") or os.path.join(BASE, "media"))
# Vidéos livrées : limites (surchargeables pour les tests)
MAX_VIDEO_BYTES = int(os.environ.get("MAX_VIDEO_BYTES", str(300 * 1024 * 1024)))
MAX_VIDEOS = int(os.environ.get("MAX_VIDEOS", "40"))
MIN_FREE_BYTES = int(os.environ.get("MIN_FREE_BYTES", str(3 * 1024 ** 3)))
MEDIA_VUES = os.path.abspath(os.environ.get("MEDIA_VUES_DIR") or os.path.join(BASE, "media_vues"))
MEDIA_REVUE = os.path.abspath(os.environ.get("MEDIA_REVUE_DIR") or os.path.join(BASE, "media_revue"))
AUDIO = os.path.join(DATA, "avis_audio")
ARCHIVE = os.path.join(DATA, "archive")
MAX_AUDIO_BYTES = 15 * 1024 * 1024
AUDIO_EXT = {"m4a", "mp4", "webm", "ogg", "wav"}
AUDIO_TYPES = {"audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/m4a": "m4a", "audio/aac": "m4a", "audio/webm": "webm",
               "audio/ogg": "ogg", "audio/wav": "wav", "audio/x-wav": "wav", "audio/wave": "wav", "video/mp4": "mp4",
               "video/webm": "webm"}
FUSEAU = os.environ.get("FUSEAU", "UTC")
# Une vidéo terminée (avis ou passage en terminée par Jarvis) quitte le site RETRAIT_HEURES plus tard.
RETRAIT_HEURES = float(os.environ.get("RETRAIT_HEURES", "24"))
RETRAIT_INTERVALLE = float(os.environ.get("RETRAIT_INTERVALLE", "600"))   # vérification toutes les 10 min
HORLOGE_FICHIER = os.environ.get("HORLOGE_FICHIER", "")                    # tests seulement : heure simulée

# Seuls ces fichiers de static/ sont servis (pas de listage, pas de chemin libre).
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/apple.css": ("apple.css", "text/css; charset=utf-8"),
    "/plus.css": ("plus.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/revue.js": ("revue.js", "text/javascript; charset=utf-8"),
    "/scripts.js": ("scripts.js", "text/javascript; charset=utf-8"),
    "/maker.js": ("maker.js", "text/javascript; charset=utf-8"),
    "/revue.css": ("revue.css", "text/css; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json; charset=utf-8"),
    # icônes (écran d'accueil iOS / Android) : cache long
    "/apple-touch-icon.png": ("icons/apple-touch-icon.png", "image/png"),
    "/apple-touch-icon-precomposed.png": ("icons/apple-touch-icon.png", "image/png"),
    "/icons/apple-touch-icon.png": ("icons/apple-touch-icon.png", "image/png"),
    "/icons/icon-192.png": ("icons/icon-192.png", "image/png"),
    "/icons/icon-512.png": ("icons/icon-512.png", "image/png"),
    "/icons/icon-1024.png": ("icons/icon-1024.png", "image/png"),
    "/favicon.ico": ("icons/icon-192.png", "image/png"),
}
NOM_VIDEO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,118}\.mp4")

MAX_BODY = 256 * 1024
MAX_TEXTE = 500
MAX_EVENTS = 1000
STATUTS = {"à faire", "en cours", "fait", "bloqué", "attend user"}
ENCOURS_CHAMPS = ("video", "compte", "tache", "statut", "agent", "lien", "mis_a_jour", "livraison")

LOCK = threading.Lock()
CTRL = re.compile(r"[\x00-\x1f\x7f  ]")


def maintenant():
    return instant().isoformat(timespec="seconds")


def ecrit_atomique(chemin, obj):
    d = os.path.dirname(chemin)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, chemin)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def lit_json(chemin, defaut):
    try:
        with open(chemin, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return defaut


def lit_revenus():
    rows = []
    if not os.path.exists(F_REVENUS):   # première utilisation : aucun revenu
        return rows
    with open(F_REVENUS, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            try:
                eur = float(r.get("eur") or 0)
            except ValueError:
                eur = 0.0
            try:
                orig = float(r.get("montant_origine") or 0)
            except ValueError:
                orig = 0.0
            rows.append({
                "date": (r.get("date") or "").strip(),
                "chaine": (r.get("chaine") or "").strip(),
                "eur": eur,
                "montant_origine": orig,
                "devise": (r.get("devise") or "").strip(),
                "precision": (r.get("precision") or "").strip(),
            })
    return rows


REVENUS_COLS = ("date", "chaine", "eur", "montant_origine", "devise", "precision")
MAX_CHAINE = 40


def nombre(v, champ, i):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError("ligne %d : %s doit être un nombre fini" % (i, champ))
    if abs(v) > 1e9:
        raise ValueError("ligne %d : %s hors limites" % (i, champ))
    return float(v)


def valide_revenus(corps):
    rows = corps.get("rows") if isinstance(corps, dict) and "rows" in corps else corps
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list) or not rows or len(rows) > 5000:
        raise ValueError("ligne ou tableau de lignes attendu (5000 max)")
    out = []
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            raise ValueError("ligne %d : objet attendu" % i)
        d = r.get("date")
        if not isinstance(d, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            raise ValueError("ligne %d : date AAAA-MM-JJ attendue" % i)
        try:
            datetime.strptime(d, "%Y-%m-%d")
        except ValueError:
            raise ValueError("ligne %d : date inexistante" % i)
        c = r.get("chaine")
        if not isinstance(c, str) or CTRL.search(c) or not c.strip() or len(c.strip()) > MAX_CHAINE or "," in c or '"' in c:
            raise ValueError("ligne %d : chaine invalide (1 à %d caractères, sans virgule ni guillemet)" % (i, MAX_CHAINE))
        eur = nombre(r.get("eur"), "eur", i)
        orig = nombre(r["montant_origine"], "montant_origine", i) if r.get("montant_origine") is not None else eur
        dev = r.get("devise") or "EUR"
        if not isinstance(dev, str) or not re.fullmatch(r"[A-Za-z]{3}", dev):
            raise ValueError("ligne %d : devise = 3 lettres (EUR, USD…)" % i)
        pr = r.get("precision") or "exact"
        if not isinstance(pr, str) or CTRL.search(pr) or len(pr) > 40 or "," in pr or '"' in pr:
            raise ValueError("ligne %d : precision invalide (40 caractères max, sans virgule)" % i)
        out.append({"date": d, "chaine": c.strip(), "eur": eur, "montant_origine": orig,
                    "devise": dev.upper(), "precision": pr.strip()})
    return out


def num_csv(v):
    s = ("%.4f" % v).rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def ecrit_revenus(rows):
    ordre = {}
    for r in rows:
        ordre.setdefault(r["chaine"], len(ordre))
    rows = sorted(rows, key=lambda r: (r["date"], ordre[r["chaine"]]))
    d = os.path.dirname(F_REVENUS)
    if os.path.exists(F_REVENUS):
        shutil.copy2(F_REVENUS, F_REVENUS + ".bak")
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(REVENUS_COLS)
            for r in rows:
                w.writerow([r["date"], r["chaine"], num_csv(r["eur"]), num_csv(r["montant_origine"]), r["devise"], r["precision"]])
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, F_REVENUS)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------- avis (reviews)
REVIEW_STATUTS = ("nouveau", "lu", "traite")
CTRL_SAUF_LIGNE = re.compile(r"[\x00-\x09\x0b-\x1f\x7f\u2028\u2029]")


def texte_multiligne(t, champ, maxi, vide_ok=False):
    if t is None and vide_ok:
        return ""
    if not isinstance(t, str):
        raise ValueError("%s : texte attendu" % champ)
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = CTRL_SAUF_LIGNE.sub(" ", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    if not t and not vide_ok:
        raise ValueError("%s vide" % champ)
    if len(t) > maxi:
        raise ValueError("%s trop long (%d caractères max)" % (champ, maxi))
    return t


def nom_de_video(v):
    if not isinstance(v, str):
        raise ValueError("video : texte attendu")
    v = re.sub(r"\s+", " ", CTRL.sub(" ", v)).strip()
    if not v or len(v) > 120:
        raise ValueError("video : 1 à 120 caractères")
    return v


def lit_store(chemin):
    d = lit_json(chemin, None)
    if not isinstance(d, dict):
        d = {}
    for k, v in (("seq", 0), ("ev", 0), ("items", []), ("events", [])):
        d.setdefault(k, v)
    return d


# ---------- vidéos livrées
def lit_videos():
    d = lit_json(F_VIDEOS, None)
    items = d.get("items", []) if isinstance(d, dict) else []
    # on ne garde que les fichiers réellement présents
    return [it for it in items if isinstance(it, dict) and NOM_VIDEO.fullmatch(str(it.get("nom", "")))
            and os.path.isfile(os.path.join(MEDIA, it["nom"]))]


def deplace_dans_vues(nom, jour):
    """Déplace media/<nom> vers media_vues/<jour>/ (jamais de suppression). Renvoie le chemin d'arrivée."""
    src = os.path.join(MEDIA, nom)
    dest_dir = os.path.join(MEDIA_VUES, jour)
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, nom)
    base, ext = os.path.splitext(nom)
    k = 2
    while os.path.exists(dest):
        dest = os.path.join(dest_dir, "%s_%d%s" % (base, k, ext))
        k += 1
    shutil.move(src, dest)
    return dest


def instant():
    """Heure actuelle (fuseau local). HORLOGE_FICHIER (tests seulement) : un fichier contenant une date ISO simulée."""
    if HORLOGE_FICHIER:
        try:
            with open(HORLOGE_FICHIER, encoding="utf-8") as f:
                t = datetime.fromisoformat(f.read().strip())
            return t if t.tzinfo else t.astimezone()
        except (OSError, ValueError):
            pass
    return datetime.now().astimezone()


def aujourdhui():
    try:
        from zoneinfo import ZoneInfo
        return instant().astimezone(ZoneInfo(FUSEAU)).strftime("%Y-%m-%d")
    except Exception:
        return instant().strftime("%Y-%m-%d")


def retrait_le(it):
    """Date ISO à laquelle une vidéo terminée quittera le site (ou '')."""
    try:
        return (datetime.fromisoformat(it["termine_le"]) + timedelta(hours=RETRAIT_HEURES)).isoformat(timespec="seconds")
    except (KeyError, TypeError, ValueError):
        return ""


def marque_terminee(items, video, quand):
    """Passe en « terminée » toutes les versions d'une vidéo (si ce n'est pas déjà fait). Renvoie True si changé."""
    change = False
    for it in items:
        if it.get("video") == video and not it.get("termine_le"):
            it["termine_le"] = quand
            change = True
    return change


def carte_retouches(titre, quoi):
    """Retours envoyés : la vidéo ou le script redevient une carte « En cours ». Sous LOCK."""
    nom = ("%s — retouches%s" % (titre, "" if quoi == "video" else " du script"))[:300]
    enc = lit_encours()
    rows = [r for r in enc.get("rows", []) if r.get("video") != nom]
    quand = maintenant()
    etapes = ("Lire tes retours", "Retouches", "Nouvelle version dans Revue")
    for i, t in enumerate(etapes):
        rows.append({"video": nom, "compte": titre.split(" — ")[0][:60], "ordre": i + 1, "tache": t,
                     "statut": "à faire", "agent": "", "lien": "", "mis_a_jour": quand, "livraison": ""})
    ecrit_atomique(F_ENCOURS, {"exemple": False, "mis_a_jour": quand, "rows": rows})


def videos_finies_encours(rows):
    """Vidéos du dataset encours dont toutes les étapes sont faites, ou dont l'étape Publication est faite."""
    par = {}
    for r in rows:
        par.setdefault(r.get("video", ""), []).append(r)
    finies = set()
    for v, ts in par.items():
        faits = [str(t.get("statut", "")).strip().lower() == "fait" for t in ts]
        pub = any("publi" in str(t.get("tache", "")).lower() and f for t, f in zip(ts, faits))
        if v and ts and (all(faits) or pub):
            finies.add(v)
    return finies


def archive_cartes(video, quand):
    """Sort les étapes d'une vidéo du dataset encours et les range dans data/archive/. Sous LOCK."""
    enc = lit_encours()
    garde = [r for r in enc.get("rows", []) if r.get("video") != video]
    sortie = [r for r in enc.get("rows", []) if r.get("video") == video]
    if not sortie:
        return
    os.makedirs(ARCHIVE, exist_ok=True)
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", video)[:60].strip("_") or "video"
    cible = os.path.join(ARCHIVE, "encours_%s_%s.json" % (quand[:10], slug))
    k = 2
    while os.path.exists(cible):
        cible = os.path.join(ARCHIVE, "encours_%s_%s_%d.json" % (quand[:10], slug, k))
        k += 1
    ecrit_atomique(cible, {"video": video, "archive_le": quand, "rows": sortie})
    ecrit_atomique(F_ENCOURS, {"exemple": enc.get("exemple", False), "mis_a_jour": quand, "rows": garde})


def verifie_retraits():
    """Marque terminées les vidéos dont les étapes encours sont finies, puis retire du site (déplace, jamais rm)
    celles terminées depuis plus de RETRAIT_HEURES, et archive leurs cartes. Renvoie le nombre de fichiers déplacés."""
    with LOCK:
        t = instant()
        q = t.isoformat(timespec="seconds")
        items = lit_videos()
        change = False
        enc = lit_encours()
        if not enc.get("exemple"):
            for v in videos_finies_encours(enc.get("rows", [])):
                change |= marque_terminee(items, v, q)
        reste, partis = [], []
        for it in items:
            r = retrait_le(it)
            if r and datetime.fromisoformat(r) <= t:
                deplace_dans_vues(it["nom"], aujourdhui())
                partis.append(it)
            else:
                reste.append(it)
        if partis or change:
            ecrit_atomique(F_VIDEOS, {"items": reste})
        for v in sorted({it["video"] for it in partis} - {it["video"] for it in reste}):
            archive_cartes(v, q)
        return len(partis)


# ---------- appariement avis ↔ carte « en cours » (tolérant, mais jamais au hasard)
# ALIASES="nomlong=court,autre=court2" : mots tenus pour égaux lors de l'appariement (optionnel).
ALIAS = {k.strip().lower(): v.strip().lower() for k, _, v in
         (p.partition("=") for p in os.environ.get("ALIASES", "").split(",")) if k.strip() and v.strip()}
MOTS_VIDES = {"de", "la", "le", "les", "du", "des", "et", "l", "d", "a", "au", "aux", "un", "une", "en", "sur",
              "the", "of", "vs", "video", "videos", "mp4"}


def normalise(s):
    """minuscules, sans accents ni ponctuation, espaces multiples réduits."""
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s)).strip()


def cle(s):
    return " ".join(ALIAS.get(w, w) for w in normalise(s).split())


def souche(chemin):
    """renders/x/channel_2000-01-01_1_v3_tg.mp4 → channel_2000-01-01_1 (sans version ni suffixe d'export)."""
    b = re.sub(r"\.[A-Za-z0-9]{2,4}$", "", os.path.basename(str(chemin or ""))).lower()
    prec = None
    while prec != b:
        prec = b
        b = re.sub(r"[_-](tg|lite\d*m?|\d+m|hq|final|planche)$", "", b)
        b = re.sub(r"[_-]v\d+[a-z]?$", "", b)
    return b


def unigrammes(s):
    return {ALIAS.get(w, w) for w in normalise(s).split()
            if w not in MOTS_VIDES and not re.fullmatch(r"v\d+[a-z]?|\d{3,}", w)}


def mots(s):
    toks = [ALIAS.get(w, w) for w in normalise(s).split()
            if w not in MOTS_VIDES and not re.fullmatch(r"v\d+[a-z]?|\d{3,}", w)]
    out = set(toks)
    out.update(a + b for a, b in zip(toks, toks[1:]))  # « mon compte » ↔ « moncompte »
    return out


def choisit_carte(rows, noms, fichiers):
    """Nom de la carte encours qui correspond, ou None si rien ou ambigu."""
    cartes = list(dict.fromkeys(r.get("video", "") for r in rows if r.get("video")))
    cles = {cle(n) for n in noms if n}
    hits = [c for c in cartes if cle(c) in cles]
    if hits:
        return hits[0] if len(hits) == 1 else None
    souches = {souche(f) for f in list(fichiers) + list(noms) if f} - {""}  # un nom peut être un nom de fichier
    if souches:
        hits = [c for c in cartes if souches & {souche(r.get("lien")) for r in rows if r.get("video") == c and r.get("lien")}]
        if hits:
            return hits[0] if len(hits) == 1 else None
    # mots-clés : les mots de l'un doivent tous se retrouver dans l'autre (« Volcan » ⊂ « Volcan Islande »),
    # sinon « Volcan Japon » irait sur la carte « Volcan Islande ». Meilleur score unique, sinon rien.
    scores = {}
    for n in noms:
        if not n:
            continue
        un_n, tous_n = unigrammes(n), mots(n)
        for c in cartes:
            un_c, tous_c = unigrammes(c), mots(c)
            commun = tous_n & tous_c
            if (un_n <= tous_c or un_c <= tous_n) and any(not w.isdigit() for w in commun):
                scores[c] = max(scores.get(c, 0), len(commun))
    best = sorted(scores.items(), key=lambda kv: -kv[1])
    if best and (len(best) == 1 or best[0][1] > best[1][1]):
        return best[0][0]
    return None


def etape_avis_faite(carte, quand):
    """Passe l'étape « avis » de la carte à « fait » (agent Moi). Idempotent. Sous LOCK. Renvoie le nom de l'étape."""
    enc = lit_encours()
    rows = enc.get("rows", [])
    etapes = sorted((r for r in rows if r.get("video") == carte), key=lambda r: int(r.get("ordre") or 0))
    cible = next((r for r in etapes if "avis" in normalise(r.get("tache")).split()), None)
    if not cible:
        return ""
    if str(cible.get("statut", "")).strip().lower() != "fait":
        cible.update(statut="fait", agent="Moi", mis_a_jour=quand)
        enc["rows"] = rows
        enc["mis_a_jour"] = quand
        ecrit_atomique(F_ENCOURS, enc)
    return cible.get("tache", "")


FICHIERS_VERSION = (("revenus", F_REVENUS), ("encours", F_ENCOURS), ("todo", F_TODO),
                    ("videos", F_VIDEOS), ("reviews", F_REVIEWS), ("revues", F_REVUES),
                    ("scripts", F_SCRIPTS))


def version_donnees():
    """Empreinte légère de chaque jeu de données (mtime, taille, inode : change à chaque écriture atomique)."""
    parts = {}
    for k, f in FICHIERS_VERSION:
        try:
            s = os.stat(f)
            parts[k] = "%x-%x-%x" % (s.st_mtime_ns, s.st_size, s.st_ino)
        except OSError:
            parts[k] = "0"
    try:  # un fichier vidéo ajouté ou déplacé change aussi la liste
        parts["videos"] += "-%x" % os.stat(MEDIA).st_mtime_ns
    except OSError:
        pass
    v = hashlib.sha1("|".join(parts[k] for k, _ in FICHIERS_VERSION).encode()).hexdigest()[:16]
    return {"v": v, "parts": {k: hashlib.sha1(p.encode()).hexdigest()[:12] for k, p in parts.items()}}


def boucle_retraits():
    while True:
        time.sleep(RETRAIT_INTERVALLE)
        try:
            verifie_retraits()
        except Exception as e:  # ne jamais tuer le thread
            print("retrait des vidéos : erreur %r" % e, flush=True)


def lit_encours():
    d = lit_json(F_ENCOURS, {"exemple": False, "mis_a_jour": "", "rows": []})
    if isinstance(d, list):
        d = {"exemple": False, "mis_a_jour": "", "rows": d}
    return d


def valide_encours(corps):
    rows = corps.get("rows") if isinstance(corps, dict) else corps
    if not isinstance(rows, list) or len(rows) > 1000:
        raise ValueError("tableau attendu (1000 lignes max)")
    out = []
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            raise ValueError("ligne %d : objet attendu" % i)
        ligne = {}
        for k in ENCOURS_CHAMPS:
            v = r.get(k, "")
            if v is None:
                v = ""
            if not isinstance(v, (str, int, float)):
                raise ValueError("ligne %d : %s invalide" % (i, k))
            v = CTRL.sub(" ", str(v)).strip()
            if len(v) > 300:
                raise ValueError("ligne %d : %s trop long" % (i, k))
            ligne[k] = v
        if ligne["statut"].lower() not in STATUTS:
            raise ValueError("ligne %d : statut inconnu" % i)
        try:
            ligne["ordre"] = int(r.get("ordre") or i + 1)
        except (TypeError, ValueError):
            raise ValueError("ligne %d : ordre invalide" % i)
        out.append(ligne)
    return out


TODO_STATUTS = ("a_faire", "en_cours", "termine")
MAX_NOTE = 300


def normalise_item(it):
    """Migration douce : ancien format {fait, fait_le} → {statut, termine_le, mis_a_jour, note}.
    `fait` et `fait_le` restent présents (dérivés) pour la compatibilité."""
    statut = it.get("statut")
    if statut not in TODO_STATUTS:
        statut = "termine" if it.get("fait") in (True, "true") else "a_faire"
    it["statut"] = statut
    termine_le = it.get("termine_le") or (it.get("fait_le") if statut == "termine" else "") or ""
    it["termine_le"] = termine_le if statut == "termine" else ""
    it["fait"] = statut == "termine"
    it["fait_le"] = it["termine_le"]
    it.setdefault("note", "")
    it["pour"] = "user" if it.get("pour") == "user" else "jarvis"   # user = sa liste, il coche lui-même
    it.setdefault("commence_le", "")
    it["mis_a_jour"] = it.get("mis_a_jour") or it["termine_le"] or it.get("cree", "")
    return it


def change_statut(it, statut, quand):
    if statut == it["statut"]:
        return
    it["statut"] = statut
    if statut == "termine":
        it["termine_le"] = quand
    else:
        it["termine_le"] = ""
    if statut == "en_cours":
        it["commence_le"] = quand
    it["fait"] = statut == "termine"
    it["fait_le"] = it["termine_le"]


def lit_todo():
    d = lit_json(F_TODO, None)
    if not isinstance(d, dict):
        d = {}
    d.setdefault("seq", 0)
    d.setdefault("ev", 0)
    d.setdefault("items", [])
    d.setdefault("events", [])
    d["items"] = [normalise_item(it) for it in d["items"] if isinstance(it, dict)]
    return d


def nettoie_note(t):
    if t is None:
        return ""
    if not isinstance(t, str):
        raise ValueError("note : texte attendu")
    t = re.sub(r"\s+", " ", CTRL.sub(" ", t)).strip()
    if len(t) > MAX_NOTE:
        raise ValueError("note trop longue (%d caractères max)" % MAX_NOTE)
    return t


def lit_statut(v):
    if v not in TODO_STATUTS:
        raise ValueError("statut attendu : a_faire, en_cours ou termine")
    return v


def nettoie_texte(t):
    if not isinstance(t, str):
        raise ValueError("texte manquant")
    t = re.sub(r"\s+", " ", CTRL.sub(" ", t)).strip()
    if not t:
        raise ValueError("texte vide")
    if len(t) > MAX_TEXTE:
        raise ValueError("texte trop long (%d caractères max)" % MAX_TEXTE)
    return t


# ---------- revue vidéo (post-it horodatés posés par l'utilisateur sur la vidéo)
REVUE_STATUTS = ("a_revoir", "envoyee", "archivee")
MAX_NOTES = 300
MAX_NOTE_REVUE = 500
FORMES = ("rect", "ellipse", "trait", "dessin")   # post-it sans « forme » = un point (ancien format, toujours valide)
MAX_PTS = 300                           # points d'un trait au pinceau
COULEURS = ("jaune", "rouge", "bleu", "noir", "blanc")   # crayons du mode Dessin
MAX_TRAITS, MAX_PTS_DESSIN = 100, 3000


def lit_revues():
    d = lit_json(F_REVUES, None)
    if not isinstance(d, dict):
        d = {}
    for k, v in (("seq", 0), ("nseq", 0), ("ev", 0), ("items", []), ("events", [])):
        d.setdefault(k, v)
    return d


def revue_par_id(d, i):
    return next((r for r in d["items"] if r.get("id") == i), None)


def nombre_borne(v, champ, mini, maxi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not (mini <= v <= maxi):
        raise ValueError("%s : nombre entre %g et %g attendu" % (champ, mini, maxi))
    return round(float(v), 3)


def cadre_points(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {"x": min(xs), "y": min(ys), "w": round(max(xs) - min(xs), 3), "h": round(max(ys) - min(ys), 3)}


def valide_forme(corps):
    """Zone d'un post-it : x,y = coin haut gauche, w,h = taille (0..1). trait : pts [[x,y],…], cadre calculé ici."""
    forme = corps.get("forme")
    if forme not in FORMES:
        raise ValueError("forme attendue : " + ", ".join(FORMES))
    if forme == "dessin":   # croquis : plusieurs traits en couleur, sur l'image ou sur fond blanc
        traits, fond = corps.get("traits"), corps.get("fond", "image")
        if fond not in ("image", "blanc"):
            raise ValueError("fond : image ou blanc")
        if not isinstance(traits, list) or not (1 <= len(traits) <= MAX_TRAITS):
            raise ValueError("traits : de 1 à %d traits attendus" % MAX_TRAITS)
        out, total = [], 0
        for tr in traits:
            pts = tr.get("pts") if isinstance(tr, dict) else None
            if not isinstance(pts, list) or not (1 <= len(pts) <= MAX_PTS) or not all(isinstance(p, list) and len(p) == 2 for p in pts):
                raise ValueError("trait : de 1 à %d points [x,y] attendus" % MAX_PTS)
            if tr.get("c") not in COULEURS:
                raise ValueError("couleur attendue : " + ", ".join(COULEURS))
            total += len(pts)
            if total > MAX_PTS_DESSIN:
                raise ValueError("dessin trop long (%d points max)" % MAX_PTS_DESSIN)
            out.append({"c": tr["c"], "pts": [[nombre_borne(p[0], "x", 0, 1), nombre_borne(p[1], "y", 0, 1)] for p in pts]})
        return dict(cadre_points([p for tr in out for p in tr["pts"]]), forme=forme, fond=fond, traits=out)
    if forme == "trait":
        pts = corps.get("pts")
        if not isinstance(pts, list) or not (2 <= len(pts) <= MAX_PTS) or not all(isinstance(p, list) and len(p) == 2 for p in pts):
            raise ValueError("pts : de 2 à %d points [x,y] attendus" % MAX_PTS)
        pts = [[nombre_borne(p[0], "x", 0, 1), nombre_borne(p[1], "y", 0, 1)] for p in pts]
        return dict(cadre_points(pts), forme=forme, pts=pts)
    z = {k: nombre_borne(corps.get(k), k, 0, 1) for k in ("x", "y")}
    z.update({k: nombre_borne(corps.get(k), k, 0.001, 1) for k in ("w", "h")})
    if z["x"] + z["w"] > 1.001 or z["y"] + z["h"] > 1.001:
        raise ValueError("la zone dépasse de l'image")
    z["forme"] = forme
    return z


def valide_note(corps, partiel=False):
    """{t (s), x, y (0..1, position relative sur la vidéo), texte} + zone facultative (valide_forme).
    partiel = PATCH (champs facultatifs ; la zone elle-même ne se modifie pas)."""
    if not isinstance(corps, dict):
        raise ValueError("objet JSON attendu")
    out = {}
    zone = any(k in corps for k in ("forme", "w", "h", "pts", "traits", "fond"))
    if zone and partiel:
        raise ValueError("zone non modifiable : supprime le post-it et repose-le")
    if zone:
        out.update(valide_forme(corps))
    if "t" in corps or not partiel:
        out["t"] = nombre_borne(corps.get("t"), "t", 0, 36000)
    for k in ("x", "y"):
        if not zone and (k in corps or not partiel):
            out[k] = nombre_borne(corps.get(k), k, 0, 1)
    if "texte" in corps or not partiel:
        out["texte"] = texte_multiligne(corps.get("texte"), "texte", MAX_NOTE_REVUE)
    if partiel and not out:
        raise ValueError("t, x, y ou texte attendu")
    return out


def revue_publique(r):
    """Copie servie par l'API : notes triées par temps, compteurs."""
    r = dict(r)
    notes = sorted(r.get("notes", []), key=lambda n: (n.get("t", 0), n.get("id", 0)))
    r["notes"] = notes
    r["nb_notes"] = sum(1 for n in notes if not n.get("supprime_le"))
    return r


def revue_modifiee(r, quand):
    r["mis_a_jour"] = quand
    if r.get("statut") == "envoyee":
        r["modifie_apres_envoi"] = True


# ---------- revue de scripts (post-it collés par l'utilisateur sur un passage surligné)
MAX_PARAGRAPHES = 200
MAX_PARAGRAPHE = 3000
LANGUES = ("de", "fr")


def lit_scripts():
    d = lit_store(F_SCRIPTS)
    d.setdefault("nseq", 0)
    return d


def valide_script(corps):
    """{titre, paragraphes:[{fr} ou {de, fr}]} : toutes en allemand + français, ou toutes en français seul."""
    if not isinstance(corps, dict):
        raise ValueError("objet JSON attendu")
    try:
        titre = nom_de_video(corps.get("titre"))
    except ValueError as e:
        raise ValueError(str(e).replace("video", "titre"))
    paras = corps.get("paragraphes")
    if not isinstance(paras, list) or not (1 <= len(paras) <= MAX_PARAGRAPHES):
        raise ValueError("paragraphes : de 1 à %d attendus" % MAX_PARAGRAPHES)
    out = []
    for i, p in enumerate(paras, 1):
        if not isinstance(p, dict) or not set(p) <= set(LANGUES):
            raise ValueError("paragraphe %d : {\"de\", \"fr\"} ou {\"fr\"} attendu" % i)
        out.append({k: texte_multiligne(p.get(k), "paragraphe %d (%s)" % (i, k), MAX_PARAGRAPHE)
                    for k in LANGUES if k == "fr" or k in p})
    if len({"de" in p for p in out}) > 1:
        raise ValueError("« de » doit être présent dans tous les paragraphes ou dans aucun")
    return titre, out


def entier_borne(v, champ, mini, maxi):
    if isinstance(v, bool) or not isinstance(v, int) or not (mini <= v <= maxi):
        raise ValueError("%s : entier entre %d et %d attendu" % (champ, mini, maxi))
    return v


def valide_passage(corps, paragraphes):
    """{p (0..), langue, debut, fin, texte}. debut/fin comptent des caractères (points de code) ;
    la citation est toujours recopiée depuis le script enregistré."""
    if not isinstance(corps, dict):
        raise ValueError("objet JSON attendu")
    p = entier_borne(corps.get("p"), "p", 0, len(paragraphes) - 1)
    langue = corps.get("langue")
    if langue not in LANGUES or langue not in paragraphes[p]:
        raise ValueError("langue absente de ce paragraphe")
    source = paragraphes[p][langue]
    debut = entier_borne(corps.get("debut"), "debut", 0, len(source) - 1)
    fin = entier_borne(corps.get("fin"), "fin", debut + 1, len(source))
    return {"p": p, "langue": langue, "debut": debut, "fin": fin, "citation": source[debut:fin],
            "texte": texte_multiligne(corps.get("texte"), "texte", MAX_NOTE_REVUE)}


def script_public(r):
    r = dict(r)
    r["nb_notes"] = sum(1 for n in r.get("notes", []) if not n.get("supprime_le"))
    return r


def valide_choix(corps):
    """Retouche demandée : modèle et effort ("" = au choix de Jarvis)."""
    choix = {}
    for k, ok in (("modele", ("", "haiku", "sonnet", "opus", "fable")), ("effort", ("", "low", "medium", "high", "xhigh", "max"))):
        v = corps.get(k, "")
        if v not in ok:
            raise ValueError("%s inconnu" % k)
        choix[k] = v
    return choix


def marque_envoyee(d, r, choix, cle):
    """Passe une revue (vidéo ou script) en « envoyée » et ajoute l'événement. Sous LOCK."""
    t = maintenant()
    for k, v in choix.items():   # qui fait la retouche
        r[k] = v
    r["statut"] = "envoyee"
    r["envoye_le"] = t
    r["envois"] = int(r.get("envois", 0)) + 1
    r["modifie_apres_envoi"] = False
    r["mis_a_jour"] = t
    d["ev"] += 1
    e = {"n": d["ev"], cle: r["id"], "titre": r["titre"], "envoi": r["envois"],
         "nb_notes": sum(1 for n in r["notes"] if not n.get("supprime_le")), "cree": t}
    if "fichier" in r:
        e["fichier"] = r["fichier"]
    d["events"].append(e)
    d["events"] = d["events"][-MAX_EVENTS:]


class Handler(BaseHTTPRequestHandler):
    server_version = "jarvis-dashboard"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # journal court (journald)
        if os.environ.get("QUIET") != "1":
            super().log_message(fmt, *args)

    # ---------- réponses ----------
    def _entetes(self, code, ctype, longueur, cache="no-store"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(longueur))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; media-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        )
        self.end_headers()

    def json(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._entetes(code, "application/json; charset=utf-8", len(b))
        if self.command != "HEAD":
            self.wfile.write(b)

    def erreur(self, code, msg):
        self.json(code, {"erreur": msg})

    def corps_json(self):
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype != "application/json":
            raise ValueError("Content-Type application/json requis")
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > MAX_BODY:
            raise ValueError("corps trop gros")
        brut = self.rfile.read(n) if n else b""
        try:
            return json.loads(brut.decode("utf-8") or "null")
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ValueError("JSON invalide")

    def jeton_ok(self):
        jeton = self.headers.get("X-Token") or ""
        return bool(TOKEN) and hmac.compare_digest(jeton.encode("utf-8"), TOKEN.encode("utf-8"))

    def meme_origine(self):
        """CORS fermé : une écriture venant d'une autre origine (navigateur) est refusée."""
        origine = self.headers.get("Origin")
        if not origine:
            return True
        hote = urlsplit(origine).netloc
        return hote == (self.headers.get("Host") or "")

    def choix_retouche(self):
        """Corps facultatif {modele, effort} de « Envoyer mes retours »."""
        if not int(self.headers.get("Content-Length") or 0):
            return {}
        return valide_choix(self.corps_json() or {})

    # ---------- routes ----------
    def do_OPTIONS(self):
        self.erreur(HTTPStatus.METHOD_NOT_ALLOWED, "méthode non autorisée")

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        url = urlsplit(self.path)
        p = url.path
        try:
            if p in STATIC_FILES:
                return self.statique(*STATIC_FILES[p])
            if p == "/config.js":   # réglages d'affichage pour la page (pas de secret)
                b = ("window.DASH_CONFIG = %s;\n" % json.dumps({"currency": DEVISE, "timezone": FUSEAU})).encode("utf-8")
                self._entetes(200, "text/javascript; charset=utf-8", len(b), "no-store")
                if self.command != "HEAD":
                    self.wfile.write(b)
                return None
            if p == "/api/revenus":
                return self.json(200, {"rows": lit_revenus()})
            if p == "/api/encours":
                return self.json(200, lit_encours())
            if p == "/api/config":
                return self.json(200, {"channels": list(CMD_CHAINES), "voices": CMD_VOIX, "music": CMD_MUSIQUES, "currency": DEVISE})
            if p == "/api/commandes":
                return self.json(200, {"items": (lit_json(F_COMMANDES, None) or {}).get("items", [])})
            if p == "/api/todo":
                with LOCK:
                    d = lit_todo()
                return self.json(200, {"items": d["items"]})
            if p == "/api/todo/events":
                q = parse_qs(url.query)
                try:
                    depuis = int((q.get("since") or ["0"])[0])
                except ValueError:
                    return self.erreur(400, "since doit être un entier")
                with LOCK:
                    d = lit_todo()
                evs = [e for e in d["events"] if e["n"] > depuis]
                return self.json(200, {"last": d["ev"], "events": evs})
            if p == "/api/reviews":
                with LOCK:
                    d = lit_store(F_REVIEWS)
                return self.json(200, {"items": d["items"]})
            if p == "/api/reviews/events":
                q = parse_qs(url.query)
                try:
                    depuis = int((q.get("since") or ["0"])[0])
                except ValueError:
                    return self.erreur(400, "since doit être un entier")
                with LOCK:
                    d = lit_store(F_REVIEWS)
                return self.json(200, {"last": d["ev"], "events": [e for e in d["events"] if e["n"] > depuis]})
            if p == "/api/videos":
                with LOCK:
                    items = lit_videos()
                for it in items:
                    it["retrait_le"] = retrait_le(it)
                ordre = [it for _, it in sorted(enumerate(items), key=lambda p: (p[1].get("date", ""), p[0]), reverse=True)]
                return self.json(200, {"items": ordre,
                                       "retrait_heures": RETRAIT_HEURES, "maintenant": maintenant()})
            if p.startswith("/media/"):
                return self.media(p[len("/media/"):], parse_qs(url.query))
            if p.startswith("/media-revue/"):
                return self.media(p[len("/media-revue/"):], parse_qs(url.query), MEDIA_REVUE)
            if p == "/api/revues":
                with LOCK:
                    d = lit_revues()
                return self.json(200, {"items": [revue_publique(r) for r in d["items"]], "maintenant": maintenant()})
            if p == "/api/revues/events":
                q = parse_qs(url.query)
                try:
                    depuis = int((q.get("since") or ["0"])[0])
                except ValueError:
                    return self.erreur(400, "since doit être un entier")
                with LOCK:
                    d = lit_revues()
                return self.json(200, {"last": d["ev"], "events": [e for e in d["events"] if e["n"] > depuis]})
            mr = re.fullmatch(r"/api/revues/(\d{1,9})", p)
            if mr:
                with LOCK:
                    r = revue_par_id(lit_revues(), int(mr.group(1)))
                return self.json(200, revue_publique(r)) if r else self.erreur(404, "introuvable")
            if p == "/api/scripts":
                with LOCK:
                    d = lit_scripts()
                return self.json(200, {"items": [script_public(r) for r in d["items"]]})
            if p == "/api/scripts/events":
                q = parse_qs(url.query)
                try:
                    depuis = int((q.get("since") or ["0"])[0])
                except ValueError:
                    return self.erreur(400, "since doit être un entier")
                with LOCK:
                    d = lit_scripts()
                return self.json(200, {"last": d["ev"], "events": [e for e in d["events"] if e["n"] > depuis]})
            ms = re.fullmatch(r"/api/scripts/(\d{1,9})", p)
            if ms:
                with LOCK:
                    r = revue_par_id(lit_scripts(), int(ms.group(1)))
                return self.json(200, script_public(r)) if r else self.erreur(404, "introuvable")
            if p == "/api/version":
                return self.json(200, version_donnees())
            if p == "/api/sante":
                return self.json(200, {"ok": True})
            return self.erreur(404, "introuvable")
        except FileNotFoundError:
            return self.erreur(500, "fichier de données absent")

    def statique(self, nom, ctype):
        chemin = os.path.realpath(os.path.join(STATIC, nom))
        if not chemin.startswith(os.path.realpath(STATIC) + os.sep) or not os.path.isfile(chemin):
            return self.erreur(404, "introuvable")
        with open(chemin, "rb") as f:
            b = f.read()
        self._entetes(200, ctype, len(b), "public, max-age=604800" if ctype == "image/png" else "no-store")
        if self.command != "HEAD":
            self.wfile.write(b)

    def media(self, nom, q, dossier=None):
        """Sert une vidéo de media/ (ou media_revue/) avec prise en charge de Range (lecture et avance rapide sur iOS)."""
        if not NOM_VIDEO.fullmatch(nom):
            return self.erreur(404, "introuvable")
        racine = os.path.realpath(dossier or MEDIA)
        chemin = os.path.realpath(os.path.join(racine, nom))
        if os.path.dirname(chemin) != racine or not os.path.isfile(chemin):
            return self.erreur(404, "introuvable")
        taille = os.path.getsize(chemin)
        debut, fin, code = 0, taille - 1, 200
        rng = self.headers.get("Range")
        if rng:
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())
            if not m or (m.group(1) == "" and m.group(2) == ""):
                return self._416(taille)
            if m.group(1) == "":
                n = int(m.group(2))
                debut, fin = max(0, taille - n), taille - 1
            else:
                debut = int(m.group(1))
                fin = min(int(m.group(2)), taille - 1) if m.group(2) else taille - 1
            if debut >= taille or debut > fin:
                return self._416(taille)
            code = 206
        longueur = fin - debut + 1
        self.send_response(code)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(longueur))
        self.send_header("Accept-Ranges", "bytes")
        if code == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (debut, fin, taille))
        if (q.get("dl") or [""])[0] == "1":
            self.send_header("Content-Disposition", 'attachment; filename="%s"' % nom)
        self.send_header("Cache-Control", "private, max-age=3600")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(chemin, "rb") as f:
            f.seek(debut)
            reste = longueur
            try:
                while reste > 0:
                    bloc = f.read(min(1024 * 1024, reste))
                    if not bloc:
                        break
                    self.wfile.write(bloc)
                    reste -= len(bloc)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

    def _416(self, taille):
        self.send_response(416)
        self.send_header("Content-Range", "bytes */%d" % taille)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def post_video(self, q):
        """Reçoit les octets bruts d'un MP4 en flux vers media/<nom>.part puis renomme. Jeton obligatoire."""
        self.close_connection = True  # le corps peut rester non lu en cas de refus
        if not self.jeton_ok():
            return self.erreur(403, "jeton absent ou invalide")
        brut = (q.get("nom") or [""])[0]
        if not brut.lower().endswith(".mp4"):
            return self.erreur(400, "seuls les fichiers .mp4 sont acceptés")
        nom = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(brut))
        nom = nom[:-4].lstrip("._-")[:110] + ".mp4"
        if not NOM_VIDEO.fullmatch(nom):
            return self.erreur(400, "nom de fichier invalide")
        try:
            video = nom_de_video((q.get("video") or [""])[0])
        except ValueError as e:
            return self.erreur(400, str(e))
        version = (q.get("version") or [""])[0].strip()
        if version and not re.fullmatch(r"[A-Za-z0-9._-]{1,12}", version):
            return self.erreur(400, "version : 1 à 12 caractères (v1, v2…)")
        duree = None
        if q.get("duree"):
            try:
                duree = float(q["duree"][0])
                if not (0 < duree < 36000):
                    raise ValueError
            except ValueError:
                return self.erreur(400, "duree : secondes (nombre positif)")
        try:
            n = int(self.headers.get("Content-Length") or -1)
        except ValueError:
            n = -1
        if n <= 0:
            return self.erreur(411, "Content-Length obligatoire")
        if n > MAX_VIDEO_BYTES:
            return self.erreur(413, "vidéo trop lourde (%d Mo max)" % (MAX_VIDEO_BYTES // (1024 * 1024)))
        os.makedirs(MEDIA, exist_ok=True)
        with LOCK:
            items = lit_videos()
            existe = any(it["nom"] == nom for it in items)
            if not existe and len(items) >= MAX_VIDEOS:
                return self.erreur(507, "%d vidéos déjà stockées : supprime-en avant d'en envoyer une autre "
                                        "(todo_cli video-del <nom>)" % MAX_VIDEOS)
            libre = shutil.disk_usage(MEDIA).free
            if libre - n < MIN_FREE_BYTES:
                return self.erreur(507, "espace disque insuffisant (%.1f Go libres, il faut garder %.1f Go)"
                                   % (libre / 1024 ** 3, MIN_FREE_BYTES / 1024 ** 3))
        part = os.path.join(MEDIA, ".%s.%d.part" % (nom, threading.get_ident()))
        recu, tete = 0, b""
        try:
            with open(part, "wb") as f:
                while recu < n:
                    bloc = self.rfile.read(min(1024 * 1024, n - recu))
                    if not bloc:
                        break
                    if len(tete) < 12:
                        tete += bloc[:12 - len(tete)]
                    f.write(bloc)
                    recu += len(bloc)
                f.flush()
                os.fsync(f.fileno())
            if recu != n:
                raise ValueError("envoi incomplet (%d/%d octets)" % (recu, n))
            if tete[4:8] != b"ftyp":
                raise ValueError("ce fichier n'est pas un MP4 (en-tête ftyp absent)")
            with LOCK:
                os.replace(part, os.path.join(MEDIA, nom))
                items = [it for it in lit_videos() if it["nom"] != nom]
                it = {"nom": nom, "video": video, "version": version, "taille": n, "date": maintenant()}
                if duree:
                    it["duree"] = round(duree, 1)
                items.append(it)
                ecrit_atomique(F_VIDEOS, {"items": items})
        except ValueError as e:
            return self.erreur(400, str(e))
        finally:
            if os.path.exists(part):
                os.unlink(part)
        return self.json(201, it)

    def post_review(self):
        if not self.meme_origine():
            return self.erreur(403, "origine refusée")
        try:
            corps = self.corps_json()
            if not isinstance(corps, dict):
                raise ValueError("objet JSON attendu")
            texte = texte_multiligne(corps.get("texte"), "texte", 2000)
            nom = corps.get("nom") or ""
            if nom and (not isinstance(nom, str) or not NOM_VIDEO.fullmatch(nom)):
                raise ValueError("nom de fichier vidéo invalide")
            video = nom_de_video(corps.get("video")) if corps.get("video") is not None or not nom else None
        except ValueError as e:
            return self.erreur(400, str(e))
        with LOCK:
            it = self._nouvel_avis(video, texte, nom, "")
        if isinstance(it, str):
            return self.erreur(404, it)
        return self.json(201, it)

    def _nouvel_avis(self, video, texte, nom, audio):
        """Crée l'avis ; si `nom` désigne une vidéo livrée, elle passe « terminée » (retirée RETRAIT_HEURES plus tard). Sous LOCK."""
        version = ""
        t = maintenant()
        items = lit_videos()
        vue = None
        if nom:
            vue = next((it for it in items if it["nom"] == nom), None)
            if not vue:
                return "cette vidéo n'est plus sur le site"
            video = video or vue["video"]
            version = vue.get("version", "")
        # carte « en cours » correspondante : son étape « avis » passe à « fait » (rien si introuvable ou ambigu)
        rows = lit_encours().get("rows", [])
        carte = choisit_carte(rows, [video, vue["video"] if vue else ""], [nom])
        etape = etape_avis_faite(carte, t) if carte else ""
        # vidéo livrée → « terminée » (retirée RETRAIT_HEURES plus tard), toutes ses versions
        change = marque_terminee(items, vue["video"], t) if vue else False
        if carte:
            for x in {x["video"] for x in items if x.get("video")}:
                if choisit_carte(rows, [x], [y["nom"] for y in items if y.get("video") == x]) == carte:
                    change |= marque_terminee(items, x, t)
        if change:
            ecrit_atomique(F_VIDEOS, {"items": items})
        d = lit_store(F_REVIEWS)
        d["seq"] += 1
        d["ev"] += 1
        it = {"id": d["seq"], "video": video, "version": version, "fichier": nom, "texte": texte, "audio": audio,
              "texte_transcrit": "", "cree": t, "statut": "nouveau", "reponse": "", "mis_a_jour": t,
              "carte": carte or "", "etape": etape}
        d["items"].append(it)
        texte_ev = ("(vocal) " + os.path.join(AUDIO, audio)) if audio else texte
        d["events"].append({"n": d["ev"], "id": it["id"], "video": video, "version": version, "texte": texte_ev, "cree": t})
        d["events"] = d["events"][-MAX_EVENTS:]
        ecrit_atomique(F_REVIEWS, d)
        return it

    def post_review_audio(self, q):
        """Avis vocal : corps = audio brut (≤ 15 Mo), sans jeton, même origine."""
        self.close_connection = True
        if not self.meme_origine():
            return self.erreur(403, "origine refusée")
        nom = (q.get("nom") or [""])[0]
        try:
            if nom and not NOM_VIDEO.fullmatch(nom):
                raise ValueError("nom de fichier vidéo invalide")
            video = nom_de_video((q.get("video") or [""])[0]) if (q.get("video") or [""])[0] or not nom else None
        except ValueError as e:
            return self.erreur(400, str(e))
        ext = (q.get("ext") or [""])[0].lower().lstrip(".")
        if not ext:
            ext = AUDIO_TYPES.get((self.headers.get("Content-Type") or "").split(";")[0].strip().lower(), "")
        if ext not in AUDIO_EXT:
            return self.erreur(400, "format audio refusé (m4a, mp4, webm, ogg ou wav)")
        try:
            n = int(self.headers.get("Content-Length") or -1)
        except ValueError:
            n = -1
        if n <= 0:
            return self.erreur(411, "Content-Length obligatoire")
        if n > MAX_AUDIO_BYTES:
            return self.erreur(413, "vocal trop lourd (15 Mo max)")
        os.makedirs(AUDIO, exist_ok=True)
        fichier = "avis_%s_%s.%s" % (datetime.now().strftime("%Y-%m-%d_%H%M%S"), os.urandom(3).hex(), ext)
        part = os.path.join(AUDIO, "." + fichier + ".part")
        recu = 0
        try:
            with open(part, "wb") as f:
                while recu < n:
                    bloc = self.rfile.read(min(256 * 1024, n - recu))
                    if not bloc:
                        break
                    f.write(bloc)
                    recu += len(bloc)
            if recu != n:
                return self.erreur(400, "envoi incomplet")
            with LOCK:
                os.replace(part, os.path.join(AUDIO, fichier))
                it = self._nouvel_avis(video, "(vocal)", nom, fichier)
        finally:
            if os.path.exists(part):
                os.unlink(part)
        if isinstance(it, str):
            return self.erreur(404, it)
        return self.json(201, it)

    def post_revue_video(self, q):
        """POST /api/revues?nom=x.mp4&titre=…&duree=… : MP4 brut en flux → media_revue/, crée une revue. Jeton."""
        self.close_connection = True
        if not self.jeton_ok():
            return self.erreur(403, "jeton absent ou invalide")
        brut = (q.get("nom") or [""])[0]
        if not brut.lower().endswith(".mp4"):
            return self.erreur(400, "seuls les fichiers .mp4 sont acceptés")
        nom = re.sub(r"[^A-Za-z0-9._-]", "_", os.path.basename(brut))
        nom = nom[:-4].lstrip("._-")[:110] + ".mp4"
        if not NOM_VIDEO.fullmatch(nom):
            return self.erreur(400, "nom de fichier invalide")
        try:
            titre = nom_de_video((q.get("titre") or [""])[0])
        except ValueError as e:
            return self.erreur(400, str(e).replace("video", "titre"))
        duree = None
        if q.get("duree"):
            try:
                duree = float(q["duree"][0])
                if not (0 < duree < 36000):
                    raise ValueError
            except ValueError:
                return self.erreur(400, "duree : secondes (nombre positif)")
        try:
            n = int(self.headers.get("Content-Length") or -1)
        except ValueError:
            n = -1
        if n <= 0:
            return self.erreur(411, "Content-Length obligatoire")
        if n > MAX_VIDEO_BYTES:
            return self.erreur(413, "vidéo trop lourde (%d Mo max)" % (MAX_VIDEO_BYTES // (1024 * 1024)))
        os.makedirs(MEDIA_REVUE, exist_ok=True)
        with LOCK:
            d = lit_revues()
            if any(r.get("fichier") == nom and r.get("statut") != "archivee" for r in d["items"]):
                return self.erreur(409, "une revue utilise déjà ce fichier : renomme-le (ex. _v3)")
            if os.path.exists(os.path.join(MEDIA_REVUE, nom)):
                return self.erreur(409, "fichier déjà présent sur le serveur : renomme-le")
            libre = shutil.disk_usage(MEDIA_REVUE).free
            if libre - n < MIN_FREE_BYTES:
                return self.erreur(507, "espace disque insuffisant (%.1f Go libres, il faut garder %.1f Go)"
                                   % (libre / 1024 ** 3, MIN_FREE_BYTES / 1024 ** 3))
        part = os.path.join(MEDIA_REVUE, ".%s.%d.part" % (nom, threading.get_ident()))
        recu, tete = 0, b""
        try:
            with open(part, "wb") as f:
                while recu < n:
                    bloc = self.rfile.read(min(1024 * 1024, n - recu))
                    if not bloc:
                        break
                    if len(tete) < 12:
                        tete += bloc[:12 - len(tete)]
                    f.write(bloc)
                    recu += len(bloc)
                f.flush()
                os.fsync(f.fileno())
            if recu != n:
                raise ValueError("envoi incomplet (%d/%d octets)" % (recu, n))
            if tete[4:8] != b"ftyp":
                raise ValueError("ce fichier n'est pas un MP4 (en-tête ftyp absent)")
            with LOCK:
                os.replace(part, os.path.join(MEDIA_REVUE, nom))
                d = lit_revues()
                d["seq"] += 1
                t = maintenant()
                r = {"id": d["seq"], "titre": titre, "fichier": nom, "taille": n, "cree": t, "mis_a_jour": t,
                     "statut": "a_revoir", "envoye_le": "", "envois": 0, "modifie_apres_envoi": False, "notes": []}
                if duree:
                    r["duree"] = round(duree, 1)
                d["items"].append(r)
                ecrit_atomique(F_REVUES, d)
        except ValueError as e:
            return self.erreur(400, str(e))
        finally:
            if os.path.exists(part):
                os.unlink(part)
        return self.json(201, revue_publique(r))

    def post_revue_note(self, i):
        """POST /api/revues/<id>/notes {t,x,y,texte} : post-it de l'utilisateur (page, même origine, sans jeton)."""
        if not self.meme_origine():
            return self.erreur(403, "origine refusée")
        try:
            note = valide_note(self.corps_json())
        except ValueError as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_revues()
            r = revue_par_id(d, i)
            if not r:
                return self.erreur(404, "introuvable")
            if len(r["notes"]) >= MAX_NOTES:
                return self.erreur(400, "trop de post-it sur cette vidéo (%d max)" % MAX_NOTES)
            d["nseq"] += 1
            t = maintenant()
            note.update({"id": d["nseq"], "cree": t, "mis_a_jour": t, "supprime_le": ""})
            r["notes"].append(note)
            revue_modifiee(r, t)
            ecrit_atomique(F_REVUES, d)
        return self.json(201, note)

    def patch_revue_note(self, i, ni):
        if not self.meme_origine():
            return self.erreur(403, "origine refusée")
        try:
            ch = valide_note(self.corps_json(), partiel=True)
        except ValueError as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_revues()
            r = revue_par_id(d, i)
            note = next((n for n in (r or {}).get("notes", []) if n.get("id") == ni), None)
            if not note or note.get("supprime_le"):
                return self.erreur(404, "introuvable")
            if note.get("forme") and ("x" in ch or "y" in ch):
                return self.erreur(400, "zone non modifiable : supprime le post-it et repose-le")
            t = maintenant()
            note.update(ch)
            note["mis_a_jour"] = t
            revue_modifiee(r, t)
            ecrit_atomique(F_REVUES, d)
        return self.json(200, note)

    def delete_revue_note(self, i, ni):
        """Suppression douce : la note reste dans revues.json avec supprime_le."""
        if not self.meme_origine():
            return self.erreur(403, "origine refusée")
        with LOCK:
            d = lit_revues()
            r = revue_par_id(d, i)
            note = next((n for n in (r or {}).get("notes", []) if n.get("id") == ni), None)
            if not note or note.get("supprime_le"):
                return self.erreur(404, "introuvable")
            t = maintenant()
            note["supprime_le"] = t
            note["mis_a_jour"] = t
            revue_modifiee(r, t)
            ecrit_atomique(F_REVUES, d)
        return self.json(200, {"ok": True, "id": ni, "supprime_le": t})

    def post_revue_envoyer(self, i):
        """« Envoyer mes retours » : statut envoyee + événement (lu par revue_cli envoyees)."""
        if not self.meme_origine():
            return self.erreur(403, "origine refusée")
        try:
            choix = self.choix_retouche()
        except (ValueError, AttributeError) as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_revues()
            r = revue_par_id(d, i)
            if not r:
                return self.erreur(404, "introuvable")
            marque_envoyee(d, r, choix, "revue")
            ecrit_atomique(F_REVUES, d)
            carte_retouches(r["titre"], "video")
        return self.json(200, revue_publique(r))

    def post_commande(self):
        """Onglet « Créer » : range la commande et ajoute une ligne (avec événement) à la to-do de Jarvis."""
        if not self.meme_origine():
            return self.erreur(403, "origine refusée")
        try:
            c = self.corps_json()
            if not isinstance(c, dict):
                raise ValueError("objet JSON attendu")
            ch = c.get("chaine")
            if not isinstance(ch, str) or not ch.strip() or len(ch) > 60 or (CMD_CHAINES and ch not in CMD_CHAINES):
                raise ValueError("choisis une chaîne")
            c["chaine"] = ch.strip()
            if c.get("type") not in ("kakashi", "original"):
                raise ValueError("kakashi ou script original ?")
            cmd = {"chaine": c["chaine"], "type": c["type"], "valider_script": bool(c.get("valider_script"))}
            for k, n in CMD_TEXTES.items():
                v = c.get(k, "")
                if not isinstance(v, str) or len(v) > n:
                    raise ValueError("%s invalide ou trop long" % k)
                cmd[k] = v.strip()
            if cmd["type"] == "kakashi" and not cmd["reference"].startswith(("http://", "https://")):
                raise ValueError("colle le lien de la vidéo de référence")
        except ValueError as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_json(F_COMMANDES, None) or {"seq": 0, "items": []}
            d["seq"] += 1
            t = maintenant()
            cmd.update(id=d["seq"], statut="nouvelle", cree=t)
            d["items"] = (d["items"] + [cmd])[-200:]
            ecrit_atomique(F_COMMANDES, d)
            td = lit_todo()
            td["seq"] += 1
            td["ev"] += 1
            texte = ("Vidéo demandée #%d : %s, %s" % (cmd["id"], cmd["chaine"], cmd["type"]))[:MAX_TEXTE]
            item = normalise_item({"id": td["seq"], "texte": texte, "statut": "a_faire", "note": "todo_cli commandes %d" % cmd["id"], "cree": t, "mis_a_jour": t})
            td["items"].append(item)
            td["events"] = (td["events"] + [{"n": td["ev"], "id": item["id"], "texte": texte, "cree": t}])[-MAX_EVENTS:]
            ecrit_atomique(F_TODO, td)
        return self.json(201, cmd)

    def patch_commande(self, i):
        if not self.jeton_ok():
            return self.erreur(403, "jeton absent ou invalide")
        try:
            statut = (self.corps_json() or {}).get("statut")
            if statut not in ("nouvelle", "en_cours", "livree", "annulee"):
                raise ValueError("statut attendu : nouvelle, en_cours, livree ou annulee")
        except (ValueError, AttributeError) as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_json(F_COMMANDES, None) or {"seq": 0, "items": []}
            for c in d["items"]:
                if c["id"] == i:
                    c["statut"] = statut
                    ecrit_atomique(F_COMMANDES, d)
                    return self.json(200, c)
        return self.erreur(404, "introuvable")

    def post_revue_finale(self, i):
        """« Version finale à poster » : marque la vidéo, ajoute la ligne à ta liste, prévient Jarvis. {finale: false} annule."""
        if not self.meme_origine():
            return self.erreur(403, "origine refusée")
        try:
            corps = self.corps_json() or {}
            finale = corps.get("finale", True) is not False
        except (ValueError, AttributeError) as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_revues()
            r = revue_par_id(d, i)
            if not r:
                return self.erreur(404, "introuvable")
            if finale != bool(r.get("finale_le")):
                t = maintenant()
                td = lit_todo()
                if finale:
                    r["finale_le"] = t
                    for pour, texte in (("user", "Poster : %s" % r["titre"]),
                                        ("jarvis", "Version finale validée : %s (préparer titre et description)" % r["titre"])):
                        td["seq"] += 1
                        texte = texte[:MAX_TEXTE]
                        item = normalise_item({"id": td["seq"], "texte": texte, "pour": pour, "statut": "a_faire",
                                               "note": "revue %d" % i, "cree": t, "mis_a_jour": t})
                        td["items"].append(item)
                        if pour == "jarvis":
                            td["ev"] += 1
                            td["events"] = (td["events"] + [{"n": td["ev"], "id": item["id"], "texte": texte, "cree": t}])[-MAX_EVENTS:]
                else:
                    r.pop("finale_le")
                    td["items"] = [x for x in td["items"] if not (x.get("note") == "revue %d" % i and x.get("statut") == "a_faire")]
                ecrit_atomique(F_TODO, td)
                ecrit_atomique(F_REVUES, d)
        return self.json(200, revue_publique(r))

    def patch_revue(self, i):
        """Jarvis (jeton) : {statut: a_revoir|envoyee|archivee, titre?}. Archivée = cachée de la page, rien d'effacé."""
        if not self.jeton_ok():
            return self.erreur(403, "jeton absent ou invalide")
        try:
            corps = self.corps_json()
            if not isinstance(corps, dict):
                raise ValueError("objet JSON attendu")
            statut = corps.get("statut")
            if statut is not None and statut not in REVUE_STATUTS:
                raise ValueError("statut attendu : a_revoir, envoyee ou archivee")
            titre = nom_de_video(corps["titre"]) if "titre" in corps else None
            if statut is None and titre is None:
                raise ValueError("statut ou titre attendu")
        except ValueError as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_revues()
            r = revue_par_id(d, i)
            if not r:
                return self.erreur(404, "introuvable")
            if statut is not None:
                r["statut"] = statut
            if titre is not None:
                r["titre"] = titre
            r["mis_a_jour"] = maintenant()
            ecrit_atomique(F_REVUES, d)
        return self.json(200, revue_publique(r))

    def do_PUT(self):
        chemin = urlsplit(self.path).path
        if chemin != "/api/encours":
            return self.erreur(405, "méthode non autorisée")
        if not self.jeton_ok():
            return self.erreur(403, "jeton absent ou invalide")
        try:
            rows = valide_encours(self.corps_json())
        except ValueError as e:
            return self.erreur(400, str(e))
        with LOCK:
            ecrit_atomique(F_ENCOURS, {"exemple": False, "mis_a_jour": maintenant(), "rows": rows})
            items = lit_videos()
            if any([marque_terminee(items, v, maintenant()) for v in videos_finies_encours(rows)]):
                ecrit_atomique(F_VIDEOS, {"items": items})
        return self.json(200, {"ok": True, "lignes": len(rows)})

    def post_revenus(self):
        """Ajoute ou remplace des lignes (clé date + chaine). Réservé à Jarvis (jeton)."""
        if not self.jeton_ok():
            return self.erreur(403, "jeton absent ou invalide")
        try:
            nouv = valide_revenus(self.corps_json())
        except ValueError as e:
            return self.erreur(400, str(e))
        with LOCK:
            try:
                rows = lit_revenus()
            except FileNotFoundError:
                rows = []
            idx = {(r["date"], r["chaine"]): i for i, r in enumerate(rows)}
            ajout = rempl = 0
            for r in nouv:
                k = (r["date"], r["chaine"])
                if k in idx:
                    rows[idx[k]] = r
                    rempl += 1
                else:
                    idx[k] = len(rows)
                    rows.append(r)
                    ajout += 1
            ecrit_revenus(rows)
        return self.json(200, {"ok": True, "ajoutees": ajout, "remplacees": rempl, "total": len(rows)})

    # ---------- scripts à revoir
    def post_script(self):
        """Jarvis (jeton) : {titre, paragraphes}."""
        if not self.jeton_ok():
            self.close_connection = True
            return self.erreur(403, "jeton absent ou invalide")
        try:
            titre, paragraphes = valide_script(self.corps_json())
        except ValueError as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_scripts()
            d["seq"] += 1
            t = maintenant()
            r = {"id": d["seq"], "titre": titre, "paragraphes": paragraphes, "cree": t, "mis_a_jour": t,
                 "statut": "a_revoir", "envoye_le": "", "envois": 0, "modifie_apres_envoi": False, "notes": []}
            d["items"].append(r)
            ecrit_atomique(F_SCRIPTS, d)
        return self.json(201, script_public(r))

    def post_script_note(self, i):
        if not self.meme_origine():
            return self.erreur(403, "origine refusée")
        try:
            corps = self.corps_json()
        except ValueError as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_scripts()
            r = revue_par_id(d, i)
            if not r:
                return self.erreur(404, "introuvable")
            if len(r["notes"]) >= MAX_NOTES:
                return self.erreur(400, "trop de post-it sur ce script (%d max)" % MAX_NOTES)
            try:
                note = valide_passage(corps, r["paragraphes"])
            except ValueError as e:
                return self.erreur(400, str(e))
            d["nseq"] += 1
            t = maintenant()
            note.update({"id": d["nseq"], "cree": t, "mis_a_jour": t, "supprime_le": ""})
            r["notes"].append(note)
            revue_modifiee(r, t)
            ecrit_atomique(F_SCRIPTS, d)
        return self.json(201, note)

    def change_script_note(self, i, ni, supprime):
        """PATCH {texte} (le passage ne se déplace pas) ou DELETE (suppression douce)."""
        if not self.meme_origine():
            return self.erreur(403, "origine refusée")
        texte = None
        if not supprime:
            try:
                corps = self.corps_json()
                if not isinstance(corps, dict) or set(corps) != {"texte"}:
                    raise ValueError("{texte} attendu : le passage ne se déplace pas")
                texte = texte_multiligne(corps["texte"], "texte", MAX_NOTE_REVUE)
            except ValueError as e:
                return self.erreur(400, str(e))
        with LOCK:
            d = lit_scripts()
            r = revue_par_id(d, i)
            note = next((n for n in (r or {}).get("notes", []) if n.get("id") == ni), None)
            if not note or note.get("supprime_le"):
                return self.erreur(404, "introuvable")
            t = maintenant()
            if supprime:
                note["supprime_le"] = t
            else:
                note["texte"] = texte
            note["mis_a_jour"] = t
            revue_modifiee(r, t)
            ecrit_atomique(F_SCRIPTS, d)
        return self.json(200, {"ok": True, "id": ni, "supprime_le": t} if supprime else note)

    def post_script_final(self, i):
        """« Marquer comme script final » : le script est validé, Jarvis peut lancer la voix. {final: false} annule."""
        if not self.meme_origine():
            return self.erreur(403, "origine refusée")
        try:
            final = (self.corps_json() or {}).get("final", True) is not False
        except (ValueError, AttributeError) as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_scripts()
            r = revue_par_id(d, i)
            if not r:
                return self.erreur(404, "introuvable")
            if final != bool(r.get("final_le")):
                t = maintenant()
                td = lit_todo()
                note = "script %d" % i
                if final:
                    r["final_le"] = t
                    td["seq"] += 1
                    td["ev"] += 1
                    texte = ("Script final validé : %s (lancer la voix)" % r["titre"])[:MAX_TEXTE]
                    item = normalise_item({"id": td["seq"], "texte": texte, "statut": "a_faire", "note": note, "cree": t, "mis_a_jour": t})
                    td["items"].append(item)
                    td["events"] = (td["events"] + [{"n": td["ev"], "id": item["id"], "texte": texte, "cree": t}])[-MAX_EVENTS:]
                else:
                    r.pop("final_le")
                    td["items"] = [x for x in td["items"] if not (x.get("note") == note and x.get("statut") == "a_faire")]
                ecrit_atomique(F_TODO, td)
                ecrit_atomique(F_SCRIPTS, d)
        return self.json(200, script_public(r))

    def post_script_envoyer(self, i):
        if not self.meme_origine():
            return self.erreur(403, "origine refusée")
        try:
            choix = self.choix_retouche()
        except (ValueError, AttributeError) as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_scripts()
            r = revue_par_id(d, i)
            if not r:
                return self.erreur(404, "introuvable")
            marque_envoyee(d, r, choix, "script")
            ecrit_atomique(F_SCRIPTS, d)
            carte_retouches(r["titre"], "script")
        return self.json(200, script_public(r))

    def patch_script(self, i):
        """Jarvis (jeton) : {statut}. Archivé = caché de la page, rien d'effacé."""
        if not self.jeton_ok():
            return self.erreur(403, "jeton absent ou invalide")
        try:
            corps = self.corps_json()
            if not isinstance(corps, dict) or corps.get("statut") not in REVUE_STATUTS:
                raise ValueError("statut attendu : a_revoir, envoyee ou archivee")
        except ValueError as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_scripts()
            r = revue_par_id(d, i)
            if not r:
                return self.erreur(404, "introuvable")
            r["statut"] = corps["statut"]
            r["mis_a_jour"] = maintenant()
            ecrit_atomique(F_SCRIPTS, d)
        return self.json(200, script_public(r))

    def do_POST(self):
        url = urlsplit(self.path)
        if url.path == "/api/revenus":
            return self.post_revenus()
        if url.path == "/api/reviews":
            return self.post_review()
        if url.path == "/api/reviews/audio":
            return self.post_review_audio(parse_qs(url.query))
        if url.path == "/api/videos":
            return self.post_video(parse_qs(url.query))
        if url.path == "/api/revues":
            return self.post_revue_video(parse_qs(url.query))
        m = re.fullmatch(r"/api/revues/(\d{1,9})/(notes|envoyer|finale)", url.path)
        if m:
            if m.group(2) == "finale":
                return self.post_revue_finale(int(m.group(1)))
            if m.group(2) == "notes":
                return self.post_revue_note(int(m.group(1)))
            return self.post_revue_envoyer(int(m.group(1)))
        if url.path == "/api/scripts":
            return self.post_script()
        m = re.fullmatch(r"/api/scripts/(\d{1,9})/(notes|envoyer|final)", url.path)
        if m:
            if m.group(2) == "final":
                return self.post_script_final(int(m.group(1)))
            if m.group(2) == "notes":
                return self.post_script_note(int(m.group(1)))
            return self.post_script_envoyer(int(m.group(1)))
        if urlsplit(self.path).path == "/api/commandes":
            return self.post_commande()
        if urlsplit(self.path).path != "/api/todo":
            return self.erreur(405, "méthode non autorisée")
        if not self.meme_origine():
            return self.erreur(403, "origine refusée")
        try:
            corps = self.corps_json()
            if not isinstance(corps, dict):
                raise ValueError("objet JSON attendu")
            texte = nettoie_texte(corps.get("texte"))
            statut = lit_statut(corps.get("statut") or "a_faire")
            note = nettoie_note(corps.get("note"))
        except ValueError as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_todo()
            d["seq"] += 1
            d["ev"] += 1
            t = maintenant()
            item = normalise_item({"id": d["seq"], "texte": texte, "statut": "a_faire", "note": note,
                                   "cree": t, "mis_a_jour": t,
                                   "pour": corps.get("pour")})
            change_statut(item, statut, t)
            d["items"].append(item)
            if item["pour"] == "jarvis":   # ta liste ne signale rien à Jarvis
                d["events"].append({"n": d["ev"], "id": item["id"], "texte": texte, "cree": item["cree"]})
            d["events"] = d["events"][-MAX_EVENTS:]
            ecrit_atomique(F_TODO, d)
        return self.json(201, item)

    def _item(self):
        m = re.fullmatch(r"/api/todo/(\d{1,9})", urlsplit(self.path).path)
        return int(m.group(1)) if m else None

    def patch_review(self, i):
        if not self.jeton_ok():
            return self.erreur(403, "jeton absent ou invalide")
        try:
            corps = self.corps_json()
            if not isinstance(corps, dict):
                raise ValueError("objet JSON attendu")
            statut = corps.get("statut")
            if statut is not None and statut not in REVIEW_STATUTS:
                raise ValueError("statut attendu : nouveau, lu ou traite")
            reponse = texte_multiligne(corps["reponse"], "reponse", 500, vide_ok=True) if "reponse" in corps else None
            transcrit = (texte_multiligne(corps["texte_transcrit"], "texte_transcrit", 2000, vide_ok=True)
                         if "texte_transcrit" in corps else None)
            if statut is None and reponse is None and transcrit is None:
                raise ValueError("statut, reponse ou texte_transcrit attendu")
        except ValueError as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_store(F_REVIEWS)
            for it in d["items"]:
                if it["id"] == i:
                    if statut is not None:
                        it["statut"] = statut
                    if reponse is not None:
                        it["reponse"] = reponse
                    if transcrit is not None:
                        it["texte_transcrit"] = transcrit
                    it["mis_a_jour"] = maintenant()
                    ecrit_atomique(F_REVIEWS, d)
                    return self.json(200, it)
        return self.erreur(404, "introuvable")

    def patch_video(self, nom):
        """{termine: true|false} : Jarvis passe une vidéo (toutes ses versions) en terminée, ou annule. Jeton."""
        if not self.jeton_ok():
            return self.erreur(403, "jeton absent ou invalide")
        try:
            corps = self.corps_json()
            if not isinstance(corps, dict) or not isinstance(corps.get("termine"), bool):
                raise ValueError("{termine: true|false} attendu")
        except ValueError as e:
            return self.erreur(400, str(e))
        with LOCK:
            items = lit_videos()
            vue = next((it for it in items if it["nom"] == nom), None)
            if not vue:
                return self.erreur(404, "introuvable")
            if corps["termine"]:
                marque_terminee(items, vue["video"], maintenant())
            else:
                for it in items:
                    if it["video"] == vue["video"]:
                        it.pop("termine_le", None)
            ecrit_atomique(F_VIDEOS, {"items": items})
            vue = dict(vue, retrait_le=retrait_le(vue))
        return self.json(200, vue)

    def do_PATCH(self):
        p = urlsplit(self.path).path
        m = re.fullmatch(r"/api/scripts/(\d{1,9})/notes/(\d{1,9})", p)
        if m:
            return self.change_script_note(int(m.group(1)), int(m.group(2)), False)
        m = re.fullmatch(r"/api/scripts/(\d{1,9})", p)
        if m:
            return self.patch_script(int(m.group(1)))
        m = re.fullmatch(r"/api/commandes/(\d{1,9})", p)
        if m:
            return self.patch_commande(int(m.group(1)))
        m = re.fullmatch(r"/api/revues/(\d{1,9})/notes/(\d{1,9})", p)
        if m:
            return self.patch_revue_note(int(m.group(1)), int(m.group(2)))
        m = re.fullmatch(r"/api/revues/(\d{1,9})", p)
        if m:
            return self.patch_revue(int(m.group(1)))
        mv = re.fullmatch(r"/api/videos/([A-Za-z0-9._-]{1,124})", urlsplit(self.path).path)
        if mv:
            return self.patch_video(mv.group(1))
        m = re.fullmatch(r"/api/reviews/(\d{1,9})", urlsplit(self.path).path)
        if m:
            return self.patch_review(int(m.group(1)))
        i = self._item()
        if i is None:
            return self.erreur(405, "méthode non autorisée")
        # Changer un statut ou une note est réservé à Jarvis (jeton), sauf : l'utilisateur coche/décoche SA liste depuis la page.
        jarvis = self.jeton_ok()
        if not jarvis and not self.meme_origine():
            return self.erreur(403, "origine refusée")
        try:
            corps = self.corps_json()
        except ValueError as e:
            return self.erreur(400, str(e))
        # {statut}, {note} ou les deux ; {fait: bool} reste accepté (ancien format).
        # Un PATCH ne crée jamais d'événement : /api/todo/events ne signale que les ajouts.
        try:
            if not isinstance(corps, dict):
                raise ValueError("objet JSON attendu")
            statut = None
            if "statut" in corps:
                statut = lit_statut(corps["statut"])
            elif "fait" in corps:
                if not isinstance(corps["fait"], bool):
                    raise ValueError("fait (booléen) attendu")
                statut = "termine" if corps["fait"] else "a_faire"
            note = nettoie_note(corps["note"]) if "note" in corps else None
            if statut is None and note is None:
                raise ValueError("statut ou note attendu")
        except ValueError as e:
            return self.erreur(400, str(e))
        with LOCK:
            d = lit_todo()
            for it in d["items"]:
                if it["id"] == i:
                    if not jarvis and (it["pour"] != "user" or note is not None or statut == "en_cours"):
                        return self.erreur(403, "jeton absent ou invalide")
                    t = maintenant()
                    if statut is not None:
                        change_statut(it, statut, t)
                    if note is not None:
                        it["note"] = note
                    it["mis_a_jour"] = t
                    ecrit_atomique(F_TODO, d)
                    return self.json(200, it)
        return self.erreur(404, "introuvable")

    def do_DELETE(self):
        p = urlsplit(self.path).path
        m = re.fullmatch(r"/api/revues/(\d{1,9})/notes/(\d{1,9})", p)
        if m:
            return self.delete_revue_note(int(m.group(1)), int(m.group(2)))
        m = re.fullmatch(r"/api/scripts/(\d{1,9})/notes/(\d{1,9})", p)
        if m:
            return self.change_script_note(int(m.group(1)), int(m.group(2)), True)
        m = re.fullmatch(r"/api/reviews/(\d{1,9})", p)
        if m:
            if not self.meme_origine():
                return self.erreur(403, "origine refusée")
            with LOCK:
                d = lit_store(F_REVIEWS)
                reste = [it for it in d["items"] if it["id"] != int(m.group(1))]
                if len(reste) == len(d["items"]):
                    return self.erreur(404, "introuvable")
                d["items"] = reste
                ecrit_atomique(F_REVIEWS, d)
            return self.json(200, {"ok": True})
        if p.startswith("/api/videos/"):
            if not self.jeton_ok():
                return self.erreur(403, "jeton absent ou invalide")
            nom = p[len("/api/videos/"):]
            if not NOM_VIDEO.fullmatch(nom):
                return self.erreur(404, "introuvable")
            with LOCK:
                items = lit_videos()
                if not any(it["nom"] == nom for it in items):
                    return self.erreur(404, "introuvable")
                deplace_dans_vues(nom, aujourdhui())  # retirée du site, conservée sur le disque
                ecrit_atomique(F_VIDEOS, {"items": [it for it in items if it["nom"] != nom]})
            return self.json(200, {"ok": True})
        i = self._item()
        if i is None:
            return self.erreur(405, "méthode non autorisée")
        if not self.meme_origine():
            return self.erreur(403, "origine refusée")
        with LOCK:
            d = lit_todo()
            reste = [it for it in d["items"] if it["id"] != i]
            if len(reste) == len(d["items"]):
                return self.erreur(404, "introuvable")
            d["items"] = reste
            ecrit_atomique(F_TODO, d)
        return self.json(200, {"ok": True})


def main():
    os.makedirs(DATA, exist_ok=True)
    os.makedirs(MEDIA, exist_ok=True)
    os.makedirs(MEDIA_REVUE, exist_ok=True)
    verifie_retraits()  # rattrape les retraits dus pendant l'arrêt
    threading.Thread(target=boucle_retraits, daemon=True, name="retraits").start()
    if os.path.exists(F_TODO):  # migration de l'ancien format (fait → statut), écrite une fois
        with LOCK:
            ecrit_atomique(F_TODO, lit_todo())
    srv =ThreadingHTTPServer((HOST, PORT), Handler)
    srv.daemon_threads = True
    print("Tableau de bord sur http://%s:%d (données : %s)" % (HOST, PORT, DATA), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
