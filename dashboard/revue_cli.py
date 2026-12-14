#!/usr/bin/env python3
"""Review tab of the dashboard: client for Jarvis and its agents.

  revue_cli add file.mp4 "Title"             upload the video (streamed with curl) and create a review (token)
  revue_cli list                             reviews: id, status, number of sticky notes, title
  revue_cli notes <id>|all [--tout] [--json] all sticky notes: video, time, shape, x/y (w/h), text, sent state
                                             (--tout = include deleted notes, marked SUPPRIMÉ)
  revue_cli dessins <id>|all [--dossier D] [--seul]
                                             each sketch as a PNG (video frame + strokes; sketch on a white
                                             background: the sketch + the frame it replaces; --seul = strokes only,
                                             no ffmpeg). Default D: ~/.cache/jarvis-dessins
  revue_cli envoyees [--etat FILE] [--since N] [--json]
                                             reviews sent since the last call (cursor in FILE,
                                             default ~/.cache/jarvis-revue-envois.curseur), with all their
                                             notes; prints nothing when there is nothing new (for a loop)
  revue_cli statut <id> a_revoir|envoyee|archivee   (token) archivee = hidden from the page, nothing deleted

Scripts ("envoyees" also lists scripts sent back, cursor in FILE.scripts):
  revue_cli script-add FILE.json "Title"     (token) FILE: [{"de": "...", "fr": "..."}, …] or [{"fr": "..."}, …]
                                             (language keys: de = original, fr = translation; or fr only)
  revue_cli scripts                          scripts: id, status, number of notes, languages, title
  revue_cli script-notes <id>|all [--tout] [--json]   notes: paragraph no., language, highlighted passage, text,
                                             model and effort requested
  revue_cli script-statut <id> a_revoir|envoyee|archivee   (token)

URL: DASH_URL (default http://127.0.0.1:8765); token: DASH_TOKEN (add, statut, script-add, script-statut).
x and y = position relative to the frame (0 = left/top, 1 = right/bottom). For a zone (rectangle, ellipse, brush
stroke), x/y = top-left corner of its bounding box and w/h = its size (0..1). --json also gives a stroke's points (pts).
Exit code 0 = OK, 1 = error (message on stderr).
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import urllib.parse
import zlib

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from todo_cli import URL, TOKEN, appel  # noqa: E402  (même API, même jeton)

LIB = {"a_revoir": "à revoir", "envoyee": "envoyée", "archivee": "archivée"}
CURSEUR = os.path.expanduser("~/.cache/jarvis-revue-envois.curseur")


def tc(t):
    t = max(0.0, float(t or 0))
    m = int(t // 60)
    return "%d:%04.1f" % (m, t - 60 * m)


def etat_envoi(r):
    if r.get("finale_le"):
        return "VERSION FINALE à poster (%s)" % r["finale_le"][:16].replace("T", " ")
    if r.get("statut") == "envoyee":
        s = "envoyée le %s" % r.get("envoye_le", "")[:16].replace("T", " ")
        return s + (" (modifiée depuis)" if r.get("modifie_apres_envoi") else "")
    return LIB.get(r.get("statut"), r.get("statut", "?")) + " (pas encore envoyée)"


FORMES = {"rect": "rectangle", "ellipse": "ellipse", "trait": "pinceau", "dessin": "dessin"}
DOSSIER = os.path.expanduser("~/.cache/jarvis-dessins")
LARG, HAUT = 720, 1280   # même cadre 9:16 que la page : les positions 0..1 tombent au même endroit
RVB = {"jaune": (255, 204, 0), "rouge": (255, 59, 48), "bleu": (0, 122, 255), "noir": (29, 29, 31), "blanc": (255, 255, 255)}


def lieu(n):
    s = "%-9s x=%.2f y=%.2f" % (FORMES.get(n.get("forme"), n.get("forme") or "point"), n["x"], n["y"])
    return s + (" w=%.2f h=%.2f" % (n["w"], n["h"]) if n.get("forme") else "")


def affiche_revue(r, tout=False):
    print("# [%d] %s  —  %s  —  %s" % (r["id"], r["titre"], r.get("fichier", ""), etat_envoi(r)))
    if r.get("modele") or r.get("effort"):
        print("   >> retouche demandée : modèle %s, effort %s" % (r.get("modele") or "au choix", r.get("effort") or "normal"))
    notes = [n for n in r.get("notes", []) if tout or not n.get("supprime_le")]
    if not notes:
        print("   (aucun post-it)")
    for n in notes:
        sup = "  SUPPRIMÉ le %s" % n["supprime_le"][:16].replace("T", " ") if n.get("supprime_le") else ""
        print("   %s  %s  #%d  %s%s" % (tc(n["t"]), lieu(n), n["id"], " ".join(n["texte"].split()), sup))
        if n.get("forme") == "dessin":
            print("            croquis%s → revue_cli dessins %d" % (" sur fond blanc" if n.get("fond") == "blanc" else "", r["id"]))


def plat(r, tout=False):
    """Une ligne JSON par post-it (pour un script)."""
    return [{"revue": r["id"], "titre": r["titre"], "fichier": r.get("fichier", ""), "statut": r.get("statut"),
             "envoye_le": r.get("envoye_le", ""), "modifie_apres_envoi": r.get("modifie_apres_envoi", False),
             "note": n["id"], "t": n["t"], "x": n["x"], "y": n["y"], "texte": n["texte"],
             "cree": n.get("cree", ""), "supprime_le": n.get("supprime_le", ""),
             **{k: n[k] for k in ("forme", "w", "h", "pts", "fond", "traits") if k in n}}
            for n in r.get("notes", []) if tout or not n.get("supprime_le")]


def notes_script(r, tout=False):
    """Post-its d'un script dans l'ordre de lecture, paragraphe compté à partir de 1."""
    notes = [n for n in r.get("notes", []) if tout or not n.get("supprime_le")]
    return sorted(notes, key=lambda n: (n["p"], n["langue"], n["debut"], n["id"]))


def affiche_script(r, tout=False):
    print("# script [%d] %s  —  %s" % (r["id"], r["titre"], etat_envoi(r)))
    if r.get("modele") or r.get("effort"):
        print("   >> retouche demandée : modèle %s, effort %s" % (r.get("modele") or "au choix", r.get("effort") or "normal"))
    notes = notes_script(r, tout)
    if not notes:
        print("   (aucun post-it)")
    for n in notes:
        sup = "  SUPPRIMÉ le %s" % n["supprime_le"][:16].replace("T", " ") if n.get("supprime_le") else ""
        print("   §%d %s  #%d  « %s »%s" % (n["p"] + 1, n["langue"].upper(), n["id"], " ".join(n["citation"].split()), sup))
        print("      → %s" % " ".join(n["texte"].split()))


def plat_script(r, tout=False):
    return [{"script": r["id"], "titre": r["titre"], "statut": r.get("statut"), "envoye_le": r.get("envoye_le", ""),
             "modifie_apres_envoi": r.get("modifie_apres_envoi", False), "modele": r.get("modele", ""),
             "effort": r.get("effort", ""), "note": n["id"], "paragraphe": n["p"] + 1, "langue": n["langue"],
             "citation": n["citation"], "debut": n["debut"], "fin": n["fin"], "texte": n["texte"],
             "supprime_le": n.get("supprime_le", "")} for n in notes_script(r, tout)]


def ajoute_script(fichier, titre):
    try:
        with open(fichier, encoding="utf-8") as f:
            paragraphes = json.load(f)
    except (OSError, ValueError) as e:
        sys.exit("fichier JSON illisible : %s (%s)" % (fichier, e))
    r = appel("POST", "/api/scripts", {"titre": titre, "paragraphes": paragraphes}, jeton=True)
    print("Script %d créé : %s/#script-%d (%d paragraphes)" % (r["id"], URL, r["id"], len(r["paragraphes"])))
    return 0


def scripts_envoyes(etat, since, tout):
    """Scripts renvoyés depuis le dernier appel : (scripts, nouveau curseur)."""
    if since is None:
        try:
            with open(etat) as f:
                since = int(f.read().strip() or 0)
        except (FileNotFoundError, ValueError):
            since = 0
    try:
        ev = appel("GET", "/api/scripts/events?since=%d" % int(since))
    except SystemExit as e:
        if str(e).startswith("Erreur 404"):   # serveur pas encore à jour : les vidéos marchent comme avant
            return [], None
        raise
    if not ev["events"]:
        return [], ev["last"]
    items = {r["id"]: r for r in appel("GET", "/api/scripts")["items"]}
    vus = dict.fromkeys(e["script"] for e in ev["events"] if e["script"] in items)
    return [items[i] for i in vus], ev["last"]


def ecrit_curseur(etat, n):
    os.makedirs(os.path.dirname(os.path.abspath(etat)), exist_ok=True)
    with open(etat, "w") as f:
        f.write(str(n))


def ecrit_png(chemin, rvb):
    lignes = b"".join(b"\0" + bytes(rvb[y * LARG * 3:(y + 1) * LARG * 3]) for y in range(HAUT))
    bloc = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    with open(chemin, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", LARG, HAUT, 8, 2, 0, 0, 0))
                + bloc(b"IDAT", zlib.compress(lignes, 6)) + bloc(b"IEND", b""))


def peint(rvb, traits, rayon=5):
    """Trace les traits (positions 0..1) dans un tampon RVB, en tamponnant des disques le long de chaque segment."""
    demi = [int((rayon * rayon - dy * dy) ** 0.5) for dy in range(-rayon, rayon + 1)]
    for tr in traits:
        coul = bytes(RVB.get(tr.get("c"), RVB["jaune"]))
        pts = [(p[0] * (LARG - 1), p[1] * (HAUT - 1)) for p in tr["pts"]]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:] or pts):
            pas = int(max(abs(x1 - x0), abs(y1 - y0)) / 2) + 1
            for i in range(pas + 1):
                cx, cy = round(x0 + (x1 - x0) * i / pas), round(y0 + (y1 - y0) * i / pas)
                for dy, d in zip(range(-rayon, rayon + 1), demi):
                    y, g, dr = cy + dy, max(0, cx - d), min(LARG, cx + d + 1)
                    if 0 <= y < HAUT and dr > g:
                        rvb[(y * LARG + g) * 3:(y * LARG + dr) * 3] = coul * (dr - g)


def image_video(fichier, t):
    """L'image de la vidéo à l'instant t (lue sur le serveur par ffmpeg), dans le cadre 9:16."""
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg introuvable (ou utilise --seul)")
    url = URL + "/media-revue/" + urllib.parse.quote(fichier)
    vf = "scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:(ow-iw)/2:(oh-ih)/2" % (LARG, HAUT, LARG, HAUT)
    for essai in (t, max(0.0, t - 0.2)):   # t peut tomber juste après la dernière image
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", "%.3f" % essai, "-i", url, "-frames:v", "1", "-vf", vf,
                            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=120)
        if len(r.stdout) == LARG * HAUT * 3:
            return bytearray(r.stdout)
    sys.exit("image illisible dans %s : %s" % (fichier, r.stderr.decode(errors="replace").strip()[:300]))


def exporte_dessins(items, dossier, seul=False, tout=False):
    os.makedirs(dossier, exist_ok=True)
    nb = 0
    for r in items:
        for n in r.get("notes", []):
            if n.get("forme") != "dessin" or (n.get("supprime_le") and not tout):
                continue
            base = os.path.join(dossier, "revue%d_note%d_%s" % (r["id"], n["id"], tc(n["t"]).replace(":", "m").replace(".", "s")))
            blanc = n.get("fond") == "blanc"
            if seul:   # gris sous un dessin fait sur l'image : tous les crayons restent visibles
                rvb = bytearray((b"\xff" if blanc else b"\x80") * (LARG * HAUT * 3))
            else:
                image = image_video(r["fichier"], n["t"])
                if blanc:
                    ecrit_png(base + "_image.png", image)
                    print(base + "_image.png  (l'image que le croquis remplace)")
                rvb = bytearray(b"\xff" * (LARG * HAUT * 3)) if blanc else image
            peint(rvb, n["traits"])
            ecrit_png(base + ".png", rvb)
            print("%s.png  —  %s  —  %s" % (base, tc(n["t"]), " ".join(n["texte"].split())))
            nb += 1
    if not nb:
        print("(aucun croquis)")
    return 0


def opt(a, nom, defaut=None):
    if nom in a:
        i = a.index(nom)
        if i + 1 >= len(a):
            sys.exit("valeur manquante après " + nom)
        v = a[i + 1]
        del a[i:i + 2]
        return v
    return defaut


def main(a):
    if not a or a[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    cmd, a = a[0], list(a[1:])
    as_json = "--json" in a
    tout = "--tout" in a
    seul = "--seul" in a
    a = [x for x in a if x not in ("--json", "--tout", "--seul")]
    if cmd == "add" and len(a) == 2:
        return ajoute(a[0], a[1])
    if cmd == "list":
        for r in appel("GET", "/api/revues")["items"]:
            print("%4d  %-9s %3d post-it(s)  %s  %s" % (r["id"], LIB.get(r["statut"], r["statut"]), r.get("nb_notes", 0),
                                                       r["titre"], "(modifiée après envoi)" if r.get("modifie_apres_envoi") else ""))
        return 0
    if cmd == "dessins":
        dossier = opt(a, "--dossier", DOSSIER)
        if len(a) == 1:
            items = appel("GET", "/api/revues")["items"]
            if a[0] != "all":
                items = [r for r in items if r["id"] == int(a[0])]
                if not items:
                    sys.exit("revue introuvable : " + a[0])
            return exporte_dessins(items, dossier, seul, tout)
    if cmd == "notes" and len(a) == 1:
        items = appel("GET", "/api/revues")["items"]
        if a[0] != "all":
            items = [r for r in items if r["id"] == int(a[0])]
            if not items:
                sys.exit("revue introuvable : " + a[0])
        if as_json:
            print(json.dumps([x for r in items for x in plat(r, tout)], ensure_ascii=False, indent=1))
        else:
            for r in items:
                affiche_revue(r, tout)
        return 0
    if cmd == "script-add" and len(a) == 2:
        return ajoute_script(a[0], a[1])
    if cmd == "scripts" and not a:
        for r in appel("GET", "/api/scripts")["items"]:
            print("%4d  %-9s %3d post-it(s)  %s  %s  %s" % (
                r["id"], LIB.get(r["statut"], r["statut"]), r.get("nb_notes", 0),
                "de+fr" if "de" in r["paragraphes"][0] else "fr   ", r["titre"] + ("  [SCRIPT FINAL]" if r.get("final_le") else ""),
                "(modifié après envoi)" if r.get("modifie_apres_envoi") else ""))
        return 0
    if cmd == "script-notes" and len(a) == 1:
        items = appel("GET", "/api/scripts")["items"]
        if a[0] != "all":
            items = [r for r in items if r["id"] == int(a[0])]
            if not items:
                sys.exit("script introuvable : " + a[0])
        if as_json:
            print(json.dumps([x for r in items for x in plat_script(r, tout)], ensure_ascii=False, indent=1))
        else:
            for r in items:
                affiche_script(r, tout)
        return 0
    if cmd == "script-statut" and len(a) == 2:
        if a[1] not in LIB:
            sys.exit("statut attendu : a_revoir, envoyee ou archivee")
        r = appel("PATCH", "/api/scripts/%d" % int(a[0]), {"statut": a[1]}, jeton=True)
        print("%d  %s  %s" % (r["id"], LIB[r["statut"]], r["titre"]))
        return 0
    if cmd == "envoyees":
        etat = opt(a, "--etat", CURSEUR)
        since = opt(a, "--since")
        depuis_videos = since
        if depuis_videos is None:
            try:
                with open(etat) as f:
                    depuis_videos = int(f.read().strip() or 0)
            except (FileNotFoundError, ValueError):
                depuis_videos = 0
        ev = appel("GET", "/api/revues/events?since=%d" % int(depuis_videos))
        scripts, dernier_script = scripts_envoyes(etat + ".scripts", since, tout)
        vus = []
        if ev["events"]:
            items = {r["id"]: r for r in appel("GET", "/api/revues")["items"]}
            for e in ev["events"]:  # une revue renvoyée deux fois n'est montrée qu'une fois, dans son état actuel
                if e["revue"] in items and e["revue"] not in vus:
                    vus.append(e["revue"])
        if vus or scripts:
            if as_json:
                print(json.dumps([{"revue": items[i], "notes": plat(items[i], tout)} for i in vus]
                                 + [{"script": r, "notes": plat_script(r, tout)} for r in scripts], ensure_ascii=False, indent=1))
            else:
                for i in vus:
                    affiche_revue(items[i], tout)
                for r in scripts:
                    affiche_script(r, tout)
        ecrit_curseur(etat, ev["last"])
        if dernier_script is not None:
            ecrit_curseur(etat + ".scripts", dernier_script)
        return 0
    if cmd == "statut" and len(a) == 2:
        if a[1] not in LIB:
            sys.exit("statut attendu : a_revoir, envoyee ou archivee")
        r = appel("PATCH", "/api/revues/%d" % int(a[0]), {"statut": a[1]}, jeton=True)
        print("%d  %s  %s" % (r["id"], LIB[r["statut"]], r["titre"]))
        return 0
    sys.exit("commande inconnue ou arguments manquants (revue_cli help)")


def ajoute(fichier, titre):
    """Envoi en flux avec curl ; le jeton passe par l'entrée standard (-H @-), jamais en argument."""
    if not os.path.isfile(fichier) or not fichier.lower().endswith(".mp4"):
        sys.exit("fichier .mp4 introuvable : " + fichier)
    if not TOKEN:
        sys.exit("DASH_TOKEN manquant (jeton du tableau de bord)")
    if not shutil.which("curl"):
        sys.exit("curl introuvable")
    q = {"nom": os.path.basename(fichier), "titre": titre}
    if shutil.which("ffprobe"):
        try:
            d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", fichier],
                               capture_output=True, text=True, timeout=30).stdout.strip()
            if d and float(d) > 0:
                q["duree"] = "%.1f" % float(d)
        except (subprocess.SubprocessError, ValueError):
            pass
    url = URL + "/api/revues?" + urllib.parse.urlencode(q)
    r = subprocess.run(["curl", "-sS", "--fail-with-body", "-X", "POST", "-H", "@-", "-H", "Content-Type: video/mp4",
                        "--data-binary", "@" + fichier, url], input="X-Token: %s\n" % TOKEN, capture_output=True, text=True)
    try:
        rep = json.loads(r.stdout or "{}")
    except json.JSONDecodeError:
        rep = {}
    if r.returncode != 0:
        sys.exit("Envoi refusé : %s %s" % (rep.get("erreur", ""), r.stderr.strip()))
    print("Revue %d créée : %s/#revue-%d (%.1f Mo)" % (rep["id"], URL, rep["id"], rep.get("taille", 0) / 1048576))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
