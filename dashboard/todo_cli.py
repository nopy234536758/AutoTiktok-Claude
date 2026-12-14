#!/usr/bin/env python3
"""Small dashboard client for Jarvis and its agents.

  todo_cli list [a_faire|en_cours|termine]   list tasks (id, status, text, note)
  todo_cli add "text" [a_faire|en_cours|termine] ["note"]
  todo_cli add-user "text" ["note"]          add to the user's own list (the user ticks it)
  todo_cli status <id> a_faire|en_cours|termine ["note"]
  todo_cli note <id> "note"                  change only the note ("" clears it)
  todo_cli encours-put file.json             replace the video cards (In progress tab)
  todo_cli avance-debut "Video" "Account" HH:MM "step"…   create an In progress card with the estimated delivery time
  todo_cli avance "Video" "Step" "à faire|en cours|fait|bloqué|attend user" [agent] [HH:MM]
  todo_cli commandes [id]                    videos ordered from the Create tab
  todo_cli commande-statut <id> nouvelle|en_cours|livree|annulee
  todo_cli events [N]                        additions since event no. N (default 0)
  todo_cli revenus-add YYYY-MM-DD "Channel" amount [currency original_amount precision]
  todo_cli revenus-import file.csv           columns date,chaine,eur[,montant_origine,devise,precision]
  todo_cli reviews [nouveau|lu|traite]       feedback left on delivered videos
  todo_cli review-status <id> lu|traite|nouveau ["reply"]
  todo_cli video-put file.mp4 "Video name" [version]   streamed upload (curl), 300 MB max
  todo_cli videos                            videos delivered to the site
  todo_cli video-termine <name.mp4> [non]    mark the video done (removed from the site 24 h later); "non" undoes
  todo_cli video-del <name.mp4>              remove from the site now (file moved to media_vues/, never deleted)

URL: DASH_URL (default http://127.0.0.1:8765); token: DASH_TOKEN
(status, note, encours-put, revenus-*, review-status, video-put, video-del).
Status values and field names are French identifiers (a_faire = to do, en_cours = in progress, termine = done).
Exit code 0 = OK, 1 = error (message on stderr).
"""
import csv
import datetime
import json
import os
import shutil
import subprocess
import sys
import urllib.parse
import urllib.error
import urllib.request

URL = os.environ.get("DASH_URL", "http://127.0.0.1:8765").rstrip("/")
TOKEN = os.environ.get("DASH_TOKEN", "")
STATUTS = ("a_faire", "en_cours", "termine")
LIB = {"a_faire": "à faire", "en_cours": "en cours", "termine": "terminé"}


def appel(methode, chemin, corps=None, jeton=False):
    h = {"Accept": "application/json"}
    data = None
    if corps is not None:
        data = json.dumps(corps, ensure_ascii=False).encode("utf-8")
        h["Content-Type"] = "application/json"
    if jeton:
        if not TOKEN:
            sys.exit("DASH_TOKEN missing (dashboard token)")
        h["X-Token"] = TOKEN
    req = urllib.request.Request(URL + chemin, data=data, method=methode, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode("utf-8") or "null")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode("utf-8")).get("erreur", "")
        except Exception:
            msg = ""
        sys.exit("Erreur %d %s" % (e.code, msg))
    except urllib.error.URLError as e:
        sys.exit("Server unreachable (%s): %s" % (URL, e.reason))


def maintenant():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def statut(v):
    if v not in STATUTS:
        sys.exit("statut attendu : a_faire, en_cours ou termine")
    return v


def ligne(it):
    s = "%4d  %-9s %s" % (it["id"], LIB.get(it.get("statut"), "?"), it.get("texte", ""))
    if it.get("pour") == "user":
        s += "  [ta liste]"
    if it.get("note"):
        s += "  — " + it["note"]
    return s


def main(a):
    if not a or a[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    cmd = a[0]
    if cmd == "list":
        items = appel("GET", "/api/todo")["items"]
        filtre = statut(a[1]) if len(a) > 1 else None
        for st in STATUTS:
            sel = [it for it in items if it.get("statut") == st and (not filtre or st == filtre)]
            if sel:
                print("# %s (%d)" % (LIB[st], len(sel)))
                for it in sel:
                    print(ligne(it))
        return 0
    if cmd == "add" and len(a) >= 2:
        corps = {"texte": a[1]}
        if len(a) > 2:
            corps["statut"] = statut(a[2])
        if len(a) > 3:
            corps["note"] = a[3]
        print(ligne(appel("POST", "/api/todo", corps)))
        return 0
    if cmd == "add-user" and len(a) >= 2:   # ta liste (il coche lui-même)
        corps = {"texte": a[1], "pour": "user"}
        if len(a) > 2:
            corps["note"] = a[2]
        print(ligne(appel("POST", "/api/todo", corps)))
        return 0
    if cmd == "status" and len(a) >= 3:
        corps = {"statut": statut(a[2])}
        if len(a) > 3:
            corps["note"] = a[3]
        print(ligne(appel("PATCH", "/api/todo/%d" % int(a[1]), corps, jeton=True)))
        return 0
    if cmd == "note" and len(a) == 3:
        print(ligne(appel("PATCH", "/api/todo/%d" % int(a[1]), {"note": a[2]}, jeton=True)))
        return 0
    if cmd == "encours-put" and len(a) == 2:
        with open(a[1], encoding="utf-8") as f:
            rows = json.load(f)
        r = appel("PUT", "/api/encours", rows, jeton=True)
        print("En cours remplacé : %d lignes" % r.get("lignes", 0))
        return 0
    if cmd == "avance-debut" and len(a) >= 5:   # "Vidéo" "Compte" HH:MM étape1 étape2 …
        video, compte, heure, etapes = a[1], a[2], a[3], a[4:]
        rows = [r for r in appel("GET", "/api/encours").get("rows", []) if r.get("video") != video]
        rows += [{"video": video, "compte": compte, "tache": t, "statut": "à faire", "livraison": heure,
                  "ordre": i + 1, "mis_a_jour": maintenant()} for i, t in enumerate(etapes)]
        appel("PUT", "/api/encours", rows, jeton=True)
        print("%s : %d étapes, livraison vers %s" % (video, len(etapes), heure))
        return 0
    if cmd == "avance" and len(a) >= 4:   # "Vidéo" "Étape" statut [agent] [HH:MM nouvelle estimation]
        video, tache, st = a[1], a[2], a[3]
        rows = appel("GET", "/api/encours").get("rows", [])
        cible = [r for r in rows if r.get("video") == video and r.get("tache") == tache]
        if not cible:
            sys.exit("étape introuvable : %s / %s" % (video, tache))
        cible[0].update(statut=st, mis_a_jour=maintenant())
        if len(a) > 4:
            cible[0]["agent"] = a[4]
        if len(a) > 5:
            for r in rows:
                if r.get("video") == video:
                    r["livraison"] = a[5]
        appel("PUT", "/api/encours", rows, jeton=True)
        print("%s / %s : %s" % (video, tache, st))
        return 0
    if cmd == "commandes":   # onglet Créer : commandes [id]  (liste, ou détail d'une commande)
        items = appel("GET", "/api/commandes")["items"]
        for c in items:
            if len(a) > 1 and str(c["id"]) != a[1]:
                continue
            if len(a) > 1:
                print(json.dumps(c, ensure_ascii=False, indent=1))
            else:
                print("%4d  %-9s %s / %s" % (c["id"], c["statut"], c["chaine"], c["type"]))
        return 0
    if cmd == "commande-statut" and len(a) == 3:
        c = appel("PATCH", "/api/commandes/%d" % int(a[1]), {"statut": a[2]}, jeton=True)
        print("%d %s" % (c["id"], c["statut"]))
        return 0
    if cmd == "events":
        r = appel("GET", "/api/todo/events?since=%d" % int(a[1] if len(a) > 1 else 0))
        for e in r["events"]:
            print("%d  %s" % (e["n"], e["texte"]))
        print("last=%d" % r["last"])
        return 0
    if cmd == "revenus-add" and len(a) >= 4:
        r = {"date": a[1], "chaine": a[2], "eur": nombre(a[3])}
        if len(a) > 4:
            r["devise"] = a[4]
        if len(a) > 5:
            r["montant_origine"] = nombre(a[5])
        if len(a) > 6:
            r["precision"] = a[6]
        res = appel("POST", "/api/revenus", [r], jeton=True)
        print("Revenus : %d ajoutée(s), %d remplacée(s), %d lignes au total" % (res["ajoutees"], res["remplacees"], res["total"]))
        return 0
    if cmd == "revenus-import" and len(a) == 2:
        rows = []
        with open(a[1], encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                x = {"date": (r.get("date") or "").strip(), "chaine": (r.get("chaine") or "").strip(), "eur": nombre(r.get("eur"))}
                if (r.get("montant_origine") or "").strip():
                    x["montant_origine"] = nombre(r["montant_origine"])
                if (r.get("devise") or "").strip():
                    x["devise"] = r["devise"].strip()
                if (r.get("precision") or "").strip():
                    x["precision"] = r["precision"].strip()
                rows.append(x)
        tot = [0, 0, 0]
        for i in range(0, len(rows), 2000):
            res = appel("POST", "/api/revenus", rows[i:i + 2000], jeton=True)
            tot = [tot[0] + res["ajoutees"], tot[1] + res["remplacees"], res["total"]]
        print("Revenus importés : %d ajoutée(s), %d remplacée(s), %d lignes au total" % tuple(tot))
        return 0
    if cmd == "reviews":
        items = appel("GET", "/api/reviews")["items"]
        for it in sorted(items, key=lambda x: x.get("cree", ""), reverse=True):
            if len(a) > 1 and it.get("statut") != a[1]:
                continue
            print("%4d  %-8s %s :: %s" % (it["id"], it.get("statut", ""), it.get("video", ""), " ".join(it.get("texte", "").split())))
            if it.get("reponse"):
                print("      ↳ " + " ".join(it["reponse"].split()))
        return 0
    if cmd == "review-status" and len(a) >= 3:
        if a[2] not in ("nouveau", "lu", "traite"):
            sys.exit("statut attendu : nouveau, lu ou traite")
        corps = {"statut": a[2]}
        if len(a) > 3:
            corps["reponse"] = a[3]
        it = appel("PATCH", "/api/reviews/%d" % int(a[1]), corps, jeton=True)
        print("%d  %s  %s" % (it["id"], it["statut"], it.get("reponse", "")))
        return 0
    if cmd == "video-put" and len(a) >= 3:
        return video_put(a[1], a[2], a[3] if len(a) > 3 else "")
    if cmd == "videos":
        for it in appel("GET", "/api/videos")["items"]:
            print("%-40s %-6s %7.1f Mo  %s  %s" % (it["nom"], it.get("version", ""), it["taille"] / 1048576, it.get("date", "")[:16], it.get("video", "")))
        return 0
    if cmd == "video-termine" and len(a) >= 2:
        it = appel("PATCH", "/api/videos/" + urllib.parse.quote(a[1]), {"termine": not (len(a) > 2 and a[2] == "non")}, jeton=True)
        print("%s : %s" % (it["nom"], ("retirée du site le " + it["retrait_le"][:16]) if it.get("retrait_le") else "pas terminée"))
        return 0
    if cmd == "video-del" and len(a) == 2:
        appel("DELETE", "/api/videos/" + urllib.parse.quote(a[1]), jeton=True)
        print("Supprimée : " + a[1])
        return 0
    sys.exit("commande inconnue ou arguments manquants (todo_cli help)")


def nombre(v):
    try:
        x = float(str(v).replace(",", ".").strip())
    except (TypeError, ValueError):
        sys.exit("montant invalide : %r" % v)
    return x


def video_put(fichier, video, version):
    """Envoi en flux avec curl (--data-binary @fichier : rien n'est chargé en mémoire)."""
    if not os.path.isfile(fichier) or not fichier.lower().endswith(".mp4"):
        sys.exit("fichier .mp4 introuvable : " + fichier)
    if not TOKEN:
        sys.exit("DASH_TOKEN missing (dashboard token)")
    if not shutil.which("curl"):
        sys.exit("curl introuvable")
    q = {"nom": os.path.basename(fichier), "video": video}
    if version:
        q["version"] = version
    if shutil.which("ffprobe"):
        try:
            d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", fichier],
                               capture_output=True, text=True, timeout=30).stdout.strip()
            if d and float(d) > 0:
                q["duree"] = "%.1f" % float(d)
        except (subprocess.SubprocessError, ValueError):
            pass
    url = URL + "/api/videos?" + urllib.parse.urlencode(q)
    # le jeton passe par l'entrée standard (-H @-), pas dans la liste des processus
    r = subprocess.run(["curl", "-sS", "--fail-with-body", "-X", "POST", "-H", "@-", "-H", "Content-Type: video/mp4",
                        "--data-binary", "@" + fichier, url], input="X-Token: %s\n" % TOKEN, capture_output=True, text=True)
    try:
        rep = json.loads(r.stdout or "{}")
    except json.JSONDecodeError:
        rep = {}
    if r.returncode != 0:
        sys.exit("Envoi refusé : %s %s" % (rep.get("erreur", ""), r.stderr.strip()))
    print("Vidéo en ligne : %s/media/%s (%.1f Mo)" % (URL, rep.get("nom"), rep.get("taille", 0) / 1048576))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
