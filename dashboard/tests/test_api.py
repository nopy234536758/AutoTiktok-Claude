#!/usr/bin/env python3
"""Starts server.py on a free port with synthetic data in a temporary folder, then checks every route.
Usage: python3 -I tests/test_api.py  (exit code 0 = all good, last line "TOUT EST BON")."""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import struct
import urllib.request
import zlib

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
JETON = "jeton-de-test"
ECHECS = []


def port_libre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def req(base, methode, chemin, corps=None, entetes=None, brut=None):
    h = {"Accept": "application/json"}
    data = None
    if corps is not None:
        data = json.dumps(corps).encode()
        h["Content-Type"] = "application/json"
    if brut is not None:
        data = brut
    h.update(entetes or {})
    r = urllib.request.Request(base + chemin, data=data, method=methode, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=5) as rep:
            return rep.status, rep.headers, rep.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def entetes_seuls(port, chemin, longueur, entetes):
    """Envoie seulement les en-têtes d'un gros POST et lit la réponse (le serveur doit refuser sans lire le corps)."""
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.putrequest("POST", chemin)
    for k, v in dict(entetes, **{"Content-Length": str(longueur)}).items():
        c.putheader(k, v)
    c.endheaders()
    code = c.getresponse().status
    c.close()
    return code


def ok(cond, msg):
    print(("OK   " if cond else "ÉCHEC ") + msg)
    if not cond:
        ECHECS.append(msg)


def teste_revue(base, tmp, env):
    """Post-its : point (ancien format) et zones (rect, ellipse, trait), API et revue_cli."""
    mp4 = b"\x00\x00\x00\x18ftypisom" + b"\x07" * 2000
    c, _, b = req(base, "POST", "/api/revues?nom=z.mp4&titre=Zones", brut=mp4, entetes={"X-Token": JETON, "Content-Type": "video/mp4"})
    ok(c == 201, "revue créée")
    url = "/api/revues/%d" % json.loads(b)["id"]

    def pose(**k):
        c, _, b = req(base, "POST", url + "/notes", dict({"t": 1, "texte": "n"}, **k))
        return c, json.loads(b)

    c, p = pose(x=0.5, y=0.25)
    ok(c == 201 and not {"forme", "w", "h", "pts"} & set(p), "point : même format qu'avant")
    c, r = pose(forme="rect", x=0.1, y=0.2, w=0.3, h=0.4)
    ok(c == 201 and (r["forme"], r["x"], r["y"], r["w"], r["h"]) == ("rect", 0.1, 0.2, 0.3, 0.4), "zone rectangle enregistrée")
    c, e = pose(forme="ellipse", x=0, y=0, w=1, h=1)
    ok(c == 201 and e["forme"] == "ellipse", "zone ellipse enregistrée")
    c, tr = pose(forme="trait", pts=[[0.2, 0.7], [0.6, 0.5], [0.4, 0.90001]])
    ok(c == 201 and (tr["x"], tr["y"], tr["w"], tr["h"]) == (0.2, 0.5, 0.4, 0.4) and tr["pts"][2] == [0.4, 0.9],
       "pinceau : cadre calculé, points arrondis")
    croquis = [{"c": "rouge", "pts": [[0.25, 0.25], [0.75, 0.25]]}, {"c": "bleu", "pts": [[0.5, 0.5]]}]
    c, d = pose(forme="dessin", traits=croquis)
    ok(c == 201 and d["fond"] == "image" and d["traits"] == croquis and (d["x"], d["y"], d["w"], d["h"]) == (0.25, 0.25, 0.5, 0.25), "croquis enregistré")
    c, d2 = pose(forme="dessin", fond="blanc", traits=croquis)
    for mauvais in ({"forme": "dessin", "traits": []}, {"forme": "dessin", "traits": [{"c": "rose", "pts": [[0.1, 0.1]]}]},
                    {"forme": "dessin", "fond": "noir", "traits": croquis}, {"forme": "dessin", "traits": [{"c": "noir", "pts": [[2, 0]]}]},
                    {"forme": "dessin", "traits": [{"c": "noir", "pts": [[0.1, 0.1]] * 300}] * 11}, {"forme": "dessin", "traits": croquis * 51},
                    {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}, {"forme": "rect", "x": 0.1, "y": 0.1},
                    {"forme": "rect", "x": 0.8, "y": 0.1, "w": 0.5, "h": 0.2}, {"forme": "rect", "x": 0.1, "y": 0.1, "w": 0, "h": 0.2},
                    {"forme": "losange", "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.2}, {"forme": "trait", "pts": [[0.1, 0.1]]},
                    {"forme": "trait", "pts": [[0.1, 0.1], [2, 0.1]]}, {"forme": "trait", "pts": [[0.1, 0.1]] * 301},
                    {"forme": "trait", "pts": [0.1, 0.2]}):
        ok(pose(**mauvais)[0] == 400, "zone refusée : %s" % json.dumps(mauvais)[:70])
    ok(req(base, "PATCH", url + "/notes/%d" % r["id"], {"x": 0.9})[0] == 400
       and req(base, "PATCH", url + "/notes/%d" % p["id"], {"w": 0.2})[0] == 400, "PATCH : géométrie d'une zone refusée")
    c, _, b = req(base, "PATCH", url + "/notes/%d" % r["id"], {"texte": "corrigé"})
    ok(c == 200 and json.loads(b)["w"] == 0.3, "PATCH du texte : la zone est gardée")
    cli = subprocess.run([sys.executable, os.path.join(RACINE, "revue_cli.py"), "notes", "all"], capture_output=True, text=True,
                         env=dict(env, DASH_URL=base, DASH_TOKEN=JETON)).stdout
    for attendu in ("point     x=0.50 y=0.25  #", "rectangle x=0.10 y=0.20 w=0.30 h=0.40", "ellipse   x=0.00 y=0.00 w=1.00 h=1.00",
                    "pinceau   x=0.20 y=0.50 w=0.40 h=0.40"):
        ok(attendu in cli, "revue_cli notes : " + attendu)
    ok("dessin    x=0.25 y=0.25 w=0.50 h=0.25" in cli and "croquis sur fond blanc → revue_cli dessins" in cli, "revue_cli notes : croquis signalé")
    dossier = os.path.join(tmp, "dessins")
    s = subprocess.run([sys.executable, os.path.join(RACINE, "revue_cli.py"), "dessins", "all", "--seul", "--dossier", dossier],
                       capture_output=True, text=True, env=dict(env, DASH_URL=base, DASH_TOKEN=JETON))
    pngs = sorted(os.listdir(dossier))
    ok(s.returncode == 0 and len(pngs) == 2, "revue_cli dessins --seul : 2 PNG")

    def pixel(nom, x, y):
        b = open(os.path.join(dossier, nom), "rb").read()
        brut = zlib.decompress(b[41:41 + struct.unpack(">I", b[33:37])[0]])
        i = y * (720 * 3 + 1) + 1 + x * 3
        return b[:8] == b"\x89PNG\r\n\x1a\n" and tuple(brut[i:i + 3])
    ok(pixel(pngs[0], 360, 320) == (255, 59, 48) and pixel(pngs[0], 360, 640) == (0, 122, 255)
       and pixel(pngs[0], 10, 10) == (128, 128, 128) and pixel(pngs[1], 10, 10) == (255, 255, 255), "PNG : traits et fonds aux bons endroits")


def teste_scripts(base, tmp, env):
    """Scripts à revoir : création, post-its sur un passage, envoi, statut, revue_cli."""
    J = {"X-Token": JETON}
    paras = [{"de": "Die Erde 🌍 dreht sich.", "fr": "La Terre tourne."}, {"de": "<b>Zweiter</b> Absatz.", "fr": "Deuxième paragraphe."}]
    ver0 = json.loads(req(base, "GET", "/api/version")[2])["parts"]["scripts"]
    neuf = {"titre": "Essai DE", "paragraphes": paras}
    ok(req(base, "POST", "/api/scripts", neuf)[0] == 403, "script sans jeton → 403")
    for mauvais in ({"titre": "", "paragraphes": paras}, {"titre": "x", "paragraphes": []},
                    {"titre": "x", "paragraphes": [{"de": "nur"}]}, {"titre": "x", "paragraphes": [{"fr": "a", "en": "b"}]},
                    {"titre": "x", "paragraphes": [{"de": "a", "fr": "b"}, {"fr": "c"}]}, {"titre": "x", "paragraphes": [{"fr": "  "}]}, []):
        ok(req(base, "POST", "/api/scripts", mauvais, entetes=J)[0] == 400, "script refusé : %s" % json.dumps(mauvais)[:60])
    c, _, b = req(base, "POST", "/api/scripts", neuf, entetes=J)
    s = json.loads(b)
    ok(c == 201 and s["statut"] == "a_revoir" and s["paragraphes"] == paras, "script créé, texte gardé tel quel")
    url = "/api/scripts/%d" % s["id"]
    c, _, b = req(base, "GET", "/api/scripts")
    ok(c == 200 and [x["id"] for x in json.loads(b)["items"]] == [s["id"]] and req(base, "GET", url)[0] == 200, "liste et lecture d'un script")
    ok(req(base, "GET", "/api/scripts/999")[0] == 404, "script inconnu → 404")
    ok(json.loads(req(base, "GET", "/api/version")[2])["parts"]["scripts"] != ver0, "version : scripts change")

    note = {"p": 0, "langue": "de", "debut": 9, "fin": 16, "texte": "plus fort"}
    c, _, b = req(base, "POST", url + "/notes", dict(note, citation="inventée"))
    n = json.loads(b)
    ok(c == 201 and n["citation"] == "🌍 dreht", "post-it : citation recopiée du script (caractères, emoji compris)")
    for k in ({"p": 2}, {"p": "0"}, {"langue": "en"}, {"debut": -1}, {"fin": 9}, {"fin": 999}, {"debut": True}, {"texte": " "}, {"texte": "x" * 501}):
        ok(req(base, "POST", url + "/notes", dict(note, **k))[0] == 400, "post-it refusé : %s" % str(k)[:40])
    mauvaise = {"Origin": "http://ailleurs.example"}
    ok(req(base, "POST", url + "/notes", note, entetes=mauvaise)[0] == 403, "post-it d'une autre origine → 403")
    ok(req(base, "POST", "/api/scripts/999/notes", note)[0] == 404, "post-it sur script inconnu → 404")
    un = "%s/notes/%d" % (url, n["id"])
    c, _, b = req(base, "PATCH", un, {"texte": "beaucoup plus fort"})
    ok(c == 200 and json.loads(b)["texte"] == "beaucoup plus fort", "post-it modifié")
    ok(req(base, "PATCH", un, {"texte": "a", "debut": 0})[0] == 400, "le passage ne se déplace pas")
    ok(req(base, "PATCH", un, {"texte": "a"}, entetes=mauvaise)[0] == 403 and req(base, "DELETE", un, entetes=mauvaise)[0] == 403,
       "modifier / supprimer d'une autre origine → 403")
    c, _, b = req(base, "POST", url + "/notes", {"p": 1, "langue": "fr", "debut": 0, "fin": 8, "texte": "à jeter"})
    jete = "%s/notes/%d" % (url, json.loads(b)["id"])
    ok(req(base, "DELETE", jete)[0] == 200 and req(base, "DELETE", jete)[0] == 404, "post-it supprimé (une seule fois)")
    d = json.loads(req(base, "GET", url)[2])
    ok(d["nb_notes"] == 1 and len(d["notes"]) == 2 and d["notes"][1]["supprime_le"], "suppression douce")

    ok(req(base, "POST", url + "/envoyer", {"modele": "gpt"})[0] == 400, "modèle inconnu → 400")
    ok(req(base, "POST", url + "/envoyer", {}, entetes=mauvaise)[0] == 403, "envoi d'une autre origine → 403")
    c, _, b = req(base, "POST", url + "/envoyer", {"modele": "opus", "effort": "high"})
    e = json.loads(b)
    ok(c == 200 and (e["statut"], e["modele"], e["effort"], e["envois"]) == ("envoyee", "opus", "high", 1), "retours envoyés")
    req(base, "PATCH", un, {"texte": "encore"})
    ok(json.loads(req(base, "GET", url)[2])["modifie_apres_envoi"] is True, "modifié après envoi")
    ev = json.loads(req(base, "GET", "/api/scripts/events?since=0")[2])
    ok(ev["last"] == 1 and ev["events"][0]["script"] == s["id"], "événement d'envoi")

    def cli(*a):
        return subprocess.run([sys.executable, os.path.join(RACINE, "revue_cli.py")] + list(a), capture_output=True, text=True,
                              env=dict(env, DASH_URL=base, DASH_TOKEN=JETON))
    r = cli("script-notes", str(s["id"]))
    for attendu in ("§1 DE", "« 🌍 dreht »", "→ encore", "modèle opus, effort high"):
        ok(attendu in r.stdout, "revue_cli script-notes : " + attendu)
    ok("à jeter" not in r.stdout and "à jeter" in cli("script-notes", str(s["id"]), "--tout").stdout, "script-notes --tout")
    ok(json.loads(cli("script-notes", "all", "--json").stdout)[0]["paragraphe"] == 1, "script-notes --json")
    etat = os.path.join(tmp, "curseur-envois")
    ok("# script [%d]" % s["id"] in cli("envoyees", "--etat", etat).stdout, "envoyees signale le script")
    ok("# script" not in cli("envoyees", "--etat", etat).stdout, "envoyees : rien la 2e fois")
    f = os.path.join(tmp, "s.json")
    with open(f, "w", encoding="utf-8") as h:
        json.dump([{"fr": "Bonjour."}], h)
    r = cli("script-add", f, "Essai FR")
    ok(r.returncode == 0 and "#script-%d" % (s["id"] + 1) in r.stdout, "revue_cli script-add")
    r = cli("scripts")
    ok("Essai FR" in r.stdout and "de+fr" in r.stdout, "revue_cli scripts")
    ok(req(base, "PATCH", url, {"statut": "archivee"})[0] == 403, "statut sans jeton → 403")
    ok(req(base, "PATCH", url, {"statut": "fini"}, entetes=J)[0] == 400, "statut inconnu → 400")
    ok(cli("script-statut", str(s["id"]), "archivee").returncode == 0
       and json.loads(req(base, "GET", url)[2])["statut"] == "archivee", "revue_cli script-statut")
    ok(req(base, "GET", "/scripts.js")[0] == 200, "scripts.js servi")


def main():
    tmp = tempfile.mkdtemp(prefix="dash-test-")
    # données de test synthétiques : 90 lignes de revenus (3 chaînes × 30 jours) et 25 cartes « exemple »
    import datetime as _dt
    with open(os.path.join(tmp, "revenus.csv"), "w", encoding="utf-8") as f:
        f.write("date,chaine,eur,montant_origine,devise,precision\n")
        for k in range(30):
            jour = (_dt.date(2026, 11, 9) + _dt.timedelta(days=k)).isoformat()
            for n, ch in enumerate(("Volcans", "Chaîne B", "Chaîne C")):
                f.write("%s,%s,%.2f,,,exact\n" % (jour, ch, 1 + n + k / 10))
    with open(os.path.join(tmp, "encours.json"), "w", encoding="utf-8") as f:
        json.dump({"exemple": True, "mis_a_jour": "", "rows": [
            {"video": "Exemple %d" % (k // 5 + 1), "compte": "Chaîne B", "ordre": k % 5 + 1, "tache": "Étape %d" % (k % 5 + 1),
             "statut": "à faire", "agent": "Jarvis", "lien": "", "mis_a_jour": ""} for k in range(25)]}, f)
    # ancien format (avant le workflow à 3 états) : la migration doit le convertir
    with open(os.path.join(tmp, "todo.json"), "w", encoding="utf-8") as f:
        json.dump({"seq": 2, "ev": 2, "events": [{"n": 1, "id": 1, "texte": "ancienne", "cree": "2026-12-09T10:00:00+01:00"},
                                                 {"n": 2, "id": 2, "texte": "ancienne faite", "cree": "2026-12-09T10:01:00+01:00"}],
                   "items": [{"id": 1, "texte": "ancienne", "fait": False, "cree": "2026-12-09T10:00:00+01:00", "fait_le": ""},
                             {"id": 2, "texte": "ancienne faite", "fait": True, "cree": "2026-12-09T10:01:00+01:00",
                              "fait_le": "2026-12-09T11:00:00+01:00"}]}, f)
    port = port_libre()
    base = "http://127.0.0.1:%d" % port
    horloge = os.path.join(tmp, "horloge.txt")   # heure simulée pour le retrait des vidéos
    with open(horloge, "w") as f:
        f.write("2026-12-09T10:00:00+01:00")
    media, vues = os.path.join(tmp, "media"), os.path.join(tmp, "media_vues")
    env = dict(os.environ, HOST="127.0.0.1", PORT=str(port), TOKEN=JETON, DATA_DIR=tmp, QUIET="1",
               MEDIA_DIR=media, MEDIA_VUES_DIR=vues, MEDIA_REVUE_DIR=os.path.join(tmp, "media_revue"), CHANNELS="Volcans,Chaîne B,Chaîne C", ALIASES="volcans=volcan", HORLOGE_FICHIER=horloge, RETRAIT_INTERVALLE="0.3",
               MAX_VIDEO_BYTES=str(200 * 1024), MAX_VIDEOS="3", MIN_FREE_BYTES="0")
    srv = subprocess.Popen([sys.executable, os.path.join(RACINE, "server.py")], env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for _ in range(50):
            try:
                if req(base, "GET", "/api/sante")[0] == 200:
                    break
            except OSError:
                time.sleep(0.1)
        # --- fichiers statiques
        for chemin, typ in (("/", "text/html"), ("/index.html", "text/html"), ("/apple.css", "text/css"),
                            ("/plus.css", "text/css"), ("/app.js", "text/javascript")):
            c, h, b = req(base, "GET", chemin)
            ok(c == 200 and h["Content-Type"].startswith(typ) and len(b) > 50, "GET %s" % chemin)
        c, h, _ = req(base, "GET", "/")
        ok("frame-ancestors 'none'" in (h.get("Content-Security-Policy") or ""), "en-tête CSP présent")
        ok(h.get("Access-Control-Allow-Origin") is None, "aucun en-tête CORS")
        for chemin in ("/static/", "/data/todo.json", "/../server.py", "/%2e%2e/server.py", "/static/app.js", "/data/"):
            ok(req(base, "GET", chemin)[0] == 404, "GET %s refusé (404)" % chemin)
        # --- revenus
        c, _, b = req(base, "GET", "/api/revenus")
        rows = json.loads(b)["rows"]
        ok(c == 200 and len(rows) == 90 and {"date", "chaine", "eur", "precision"} <= set(rows[0]), "GET /api/revenus (90 lignes)")
        tot = round(sum(r["eur"] for r in rows), 2)
        print("     total revenus = %.2f" % tot)
        # --- encours
        c, _, b = req(base, "GET", "/api/encours")
        e = json.loads(b)
        ok(c == 200 and e["exemple"] is True and len(e["rows"]) == 25, "GET /api/encours (exemple, 25 lignes)")
        nouv = [{"video": "Test", "compte": "Chaîne B", "ordre": 1, "tache": "Script", "statut": "fait",
                 "agent": "Jarvis", "lien": "", "mis_a_jour": "2026-12-09T18:00"}]
        ok(req(base, "PUT", "/api/encours", nouv)[0] == 403, "PUT /api/encours sans jeton → 403")
        ok(req(base, "PUT", "/api/encours", nouv, {"X-Token": "faux"})[0] == 403, "PUT /api/encours mauvais jeton → 403")
        ok(req(base, "PUT", "/api/encours", [{"statut": "n'importe"}], {"X-Token": JETON})[0] == 400, "PUT statut inconnu → 400")
        c, _, b = req(base, "PUT", "/api/encours", nouv, {"X-Token": JETON})
        ok(c == 200 and json.loads(b)["lignes"] == 1, "PUT /api/encours avec jeton → 200")
        e = json.loads(req(base, "GET", "/api/encours")[2])
        ok(e["exemple"] is False and e["rows"][0]["video"] == "Test", "encours remplacé, exemple=false")
        # --- todo : migration de l'ancien format
        items = {it["id"]: it for it in json.loads(req(base, "GET", "/api/todo")[2])["items"]}
        ok(items[1]["statut"] == "a_faire" and items[1]["fait"] is False and items[1]["termine_le"] == "", "migration : fait=false → a_faire")
        ok(items[2]["statut"] == "termine" and items[2]["fait"] is True and items[2]["termine_le"] == "2026-12-09T11:00:00+01:00"
           and items[2]["mis_a_jour"] and items[2]["note"] == "", "migration : fait=true → termine (termine_le = fait_le)")
        with open(os.path.join(tmp, "todo.json"), encoding="utf-8") as f:
            ok(all("statut" in it for it in json.load(f)["items"]), "migration écrite dans todo.json au démarrage")
        last0 = json.loads(req(base, "GET", "/api/todo/events?since=0")[2])["last"]
        ok(last0 == 2, "events : curseur conservé après migration (last=2)")
        # --- ajouts (sans jeton, comme sur la page)
        inj = '<img src=x onerror=alert(1)><script>alert(2)</script>'
        c, _, b = req(base, "POST", "/api/todo", {"texte": inj})
        it = json.loads(b)
        ok(c == 201 and it["texte"] == inj and it["statut"] == "a_faire" and it["fait"] is False and it["cree"] and it["mis_a_jour"],
           "POST /api/todo (statut a_faire ; HTML gardé tel quel, affiché en textContent)")
        c, _, b = req(base, "POST", "/api/todo", {"texte": "  Deuxième\nligne  ", "statut": "en_cours", "note": "<b>note</b> https://exemple.fr/x"})
        it2 = json.loads(b)
        ok(c == 201 and it2["texte"] == "Deuxième ligne" and it2["statut"] == "en_cours" and it2["commence_le"]
           and it2["note"] == "<b>note</b> https://exemple.fr/x", "POST avec statut en_cours + note")
        ok(req(base, "POST", "/api/todo", {"texte": "a", "statut": "fini"})[0] == 400, "POST statut inconnu → 400")
        ok(req(base, "POST", "/api/todo", {"texte": "a", "note": "n" * 301})[0] == 400, "POST note > 300 car. → 400")
        ok(req(base, "POST", "/api/todo", {"texte": "x" * 501})[0] == 400, "POST texte > 500 car. → 400")
        ok(req(base, "POST", "/api/todo", {"texte": "   "})[0] == 400, "POST texte vide → 400")
        ok(req(base, "POST", "/api/todo", brut=b"texte=a", entetes={"Content-Type": "application/x-www-form-urlencoded"})[0] == 400,
           "POST formulaire (non JSON) → 400")
        ok(req(base, "POST", "/api/todo", {"texte": "a"}, {"Origin": "http://evil.example"})[0] == 403, "POST autre origine → 403")
        c, _, b = req(base, "POST", "/api/todo", {"texte": "a" * 10}, {"Origin": base})
        it3 = json.loads(b)
        ok(c == 201, "POST même origine → 201")
        ev = json.loads(req(base, "GET", "/api/todo/events?since=2")[2])
        ok(ev["last"] == 5 and [x["texte"] for x in ev["events"]][:2] == [inj, "Deuxième ligne"], "events since=2 → 3 ajouts")
        ok(len(json.loads(req(base, "GET", "/api/todo/events?since=4")[2])["events"]) == 1, "events since=4 → 1 ajout")
        ok(req(base, "GET", "/api/todo/events?since=abc")[0] == 400, "events since invalide → 400")
        # --- changements de statut : jeton obligatoire
        J = {"X-Token": JETON}
        u = "/api/todo/%d" % it["id"]
        ok(req(base, "PATCH", u, {"statut": "en_cours"})[0] == 403, "PATCH statut sans jeton → 403")
        ok(req(base, "PATCH", u, {"fait": True})[0] == 403, "PATCH fait (ancien format) sans jeton → 403")
        ok(req(base, "PATCH", u, {"note": "x"})[0] == 403, "PATCH note sans jeton → 403")
        ok(req(base, "PATCH", u, {"statut": "en_cours"}, {"X-Token": "faux"})[0] == 403, "PATCH mauvais jeton → 403")
        ok(json.loads(req(base, "GET", "/api/todo")[2])["items"][2]["statut"] == "a_faire", "statut inchangé après les refus")
        c, _, b = req(base, "PATCH", u, {"statut": "en_cours", "note": "montage lancé"}, J)
        p = json.loads(b)
        ok(c == 200 and p["statut"] == "en_cours" and p["commence_le"] and p["note"] == "montage lancé" and not p["fait"], "PATCH → en_cours + note (jeton)")
        c, _, b = req(base, "PATCH", u, {"statut": "termine"}, J)
        p = json.loads(b)
        ok(c == 200 and p["statut"] == "termine" and p["termine_le"] and p["fait"] is True and p["fait_le"] == p["termine_le"]
           and p["note"] == "montage lancé", "PATCH → termine (termine_le, fait dérivé, note gardée)")
        c, _, b = req(base, "PATCH", u, {"statut": "a_faire"}, J)
        p = json.loads(b)
        ok(c == 200 and p["statut"] == "a_faire" and p["termine_le"] == "" and p["fait"] is False, "PATCH → a_faire (termine_le effacé)")
        c, _, b = req(base, "PATCH", u, {"fait": True}, J)
        ok(c == 200 and json.loads(b)["statut"] == "termine", "PATCH {fait:true} (compat) → termine")
        c, _, b = req(base, "PATCH", u, {"note": ""}, J)
        ok(c == 200 and json.loads(b)["note"] == "" and json.loads(b)["statut"] == "termine", "PATCH note seule (effacée)")
        ok(req(base, "PATCH", u, {"statut": "fini"}, J)[0] == 400, "PATCH statut inconnu → 400")
        ok(req(base, "PATCH", u, {"fait": "oui"}, J)[0] == 400, "PATCH fait non booléen → 400")
        ok(req(base, "PATCH", u, {"note": "n" * 301}, J)[0] == 400, "PATCH note > 300 → 400")
        ok(req(base, "PATCH", u, {}, J)[0] == 400, "PATCH vide → 400")
        ok(req(base, "PATCH", "/api/todo/9999", {"statut": "termine"}, J)[0] == 404, "PATCH id inconnu → 404")
        ev = json.loads(req(base, "GET", "/api/todo/events?since=0")[2])
        ok(ev["last"] == 5 and len(ev["events"]) == 5, "events : les PATCH ne sont pas signalés (toujours 5)")
        # --- suppression (sans jeton, comme sur la page)
        ok(req(base, "DELETE", "/api/todo/%d" % it3["id"])[0] == 200, "DELETE /api/todo/<id> sans jeton")
        ok(req(base, "DELETE", "/api/todo/%d" % it3["id"])[0] == 404, "DELETE déjà supprimé → 404")
        ok(req(base, "DELETE", "/api/todo/%d" % it3["id"], entetes={"Origin": "http://evil.example"})[0] == 403, "DELETE autre origine → 403")
        items = json.loads(req(base, "GET", "/api/todo")[2])["items"]
        ok(len(items) == 4, "GET /api/todo après suppression (4)")
        # --- todo_cli
        cli = [sys.executable, os.path.join(RACINE, "todo_cli.py")]
        envc = dict(os.environ, DASH_URL=base, DASH_TOKEN=JETON)
        r = subprocess.run(cli + ["add", "via cli"], env=envc, capture_output=True, text=True)  # noqa
        idc = int(r.stdout.split()[0]) if r.returncode == 0 else -1
        ok(r.returncode == 0 and "via cli" in r.stdout, "todo_cli add")
        r = subprocess.run(cli + ["status", str(idc), "en_cours", "note cli"], env=envc, capture_output=True, text=True)
        ok(r.returncode == 0 and "en cours" in r.stdout and "note cli" in r.stdout, "todo_cli status en_cours + note")
        r = subprocess.run(cli + ["status", str(idc), "termine"], env=dict(envc, DASH_TOKEN=""), capture_output=True, text=True)
        ok(r.returncode != 0, "todo_cli status sans DASH_TOKEN → refus")
        r = subprocess.run(cli + ["list"], env=envc, capture_output=True, text=True)
        ok(r.returncode == 0 and "# en cours" in r.stdout and "via cli" in r.stdout, "todo_cli list")
        fe = os.path.join(tmp, "enc.json")
        with open(fe, "w") as f:
            json.dump(nouv, f)
        r = subprocess.run(cli + ["encours-put", fe], env=envc, capture_output=True, text=True)
        ok(r.returncode == 0 and "1 lignes" in r.stdout, "todo_cli encours-put")
        os.unlink(fe)
        J = {"X-Token": JETON}
        # --- icônes et manifeste
        for chemin in ("/apple-touch-icon.png", "/icons/apple-touch-icon.png", "/icons/icon-192.png", "/icons/icon-512.png"):
            c, h, b = req(base, "GET", chemin)
            ok(c == 200 and h["Content-Type"] == "image/png" and b[:8] == b"\x89PNG\r\n\x1a\n" and "max-age" in h["Cache-Control"],
               "GET %s → image/png, cache long" % chemin)
        c, h, b = req(base, "GET", "/manifest.webmanifest")
        ok(c == 200 and h["Content-Type"].startswith("application/manifest+json") and json.loads(b)["display"] == "standalone",
           "GET /manifest.webmanifest")
        ok(req(base, "GET", "/icons/../server.py")[0] == 404 and req(base, "GET", "/icons/")[0] == 404, "icônes : pas de chemin libre")
        # --- revenus : ajout / remplacement (upsert date + chaîne), jeton obligatoire
        un = {"date": "2026-12-08", "chaine": "Volcans", "eur": 99.5}
        ok(req(base, "POST", "/api/revenus", [un])[0] == 403, "POST /api/revenus sans jeton → 403")
        for mauvais, quoi in (({"date": "2026-13-01", "chaine": "Volcans", "eur": 1}, "date inexistante"),
                              ({"date": "09/12/2026", "chaine": "Volcans", "eur": 1}, "date non ISO"),
                              ({"date": "2026-12-09", "chaine": "Volcans", "eur": "12"}, "eur texte"),
                              ({"date": "2026-12-09", "chaine": "Volcans", "eur": True}, "eur booléen"),
                              ({"date": "2026-12-09", "chaine": "x" * 41, "eur": 1}, "chaîne > 40 car."),
                              ({"date": "2026-12-09", "chaine": "  ", "eur": 1}, "chaîne vide"),
                              ({"date": "2026-12-09", "chaine": "A,B", "eur": 1}, "virgule dans la chaîne"),
                              ({"date": "2026-12-09", "chaine": "A", "eur": 1, "devise": "EURO"}, "devise invalide")):
            ok(req(base, "POST", "/api/revenus", [mauvais], J)[0] == 400, "POST revenus refusé : " + quoi)
        ok(req(base, "POST", "/api/revenus", brut=b'[{"date":"2026-12-09","chaine":"A","eur":NaN}]',
               entetes=dict(J, **{"Content-Type": "application/json"}))[0] == 400, "POST revenus refusé : NaN")
        c, _, b = req(base, "POST", "/api/revenus", {"rows": [un, {"date": "2027-01-03", "chaine": "Chaîne C", "eur": 4.2},
                                                              {"date": "2027-01-04", "chaine": "Chaîne B", "eur": 3, "devise": "USD",
                                                               "montant_origine": 3.5, "precision": "exact"}]}, J)
        res = json.loads(b)
        ok(c == 200 and res == {"ok": True, "ajoutees": 2, "remplacees": 1, "total": 92}, "POST revenus : 1 remplacée, 2 ajoutées (%s)" % res)
        rows2 = json.loads(req(base, "GET", "/api/revenus")[2])["rows"]
        r8 = [r for r in rows2 if r["date"] == "2026-12-08" and r["chaine"] == "Volcans"]
        ok(len(r8) == 1 and r8[0]["eur"] == 99.5, "upsert : une seule ligne 2026-12-08 Volcans, montant remplacé")
        ok(rows2[-1]["date"] == "2027-01-04" and any(r["chaine"] == "Chaîne C" for r in rows2), "nouvelle chaîne et janvier 2027 présents, tri par date")
        ok(os.path.exists(os.path.join(tmp, "revenus.csv.bak")), "sauvegarde revenus.csv.bak écrite")
        c, _, b = req(base, "POST", "/api/revenus", un, J)
        ok(c == 200 and json.loads(b)["remplacees"] == 1, "POST revenus objet seul accepté (remplacement idempotent)")
        # --- vidéos livrées
        mp4 = b"\x00\x00\x00\x18ftypisom" + os.urandom(5000)
        V = lambda q: "/api/videos?" + q
        vh = {"Content-Type": "video/mp4"}
        ok(req(base, "POST", V("nom=a.mp4&video=Volcan&version=v1"), brut=mp4, entetes=vh)[0] == 403, "POST vidéo sans jeton → 403")
        ok(req(base, "POST", V("nom=a.mov&video=Volcan"), brut=mp4, entetes=dict(vh, **J))[0] == 400, "POST vidéo .mov → 400")
        ok(req(base, "POST", V("nom=a.mp4&video=Volcan"), brut=b"pas un mp4 du tout", entetes=dict(vh, **J))[0] == 400, "POST faux MP4 (sans ftyp) → 400")
        ok(req(base, "POST", V("nom=a.mp4&video=Volcan"), brut=b"\x00" * (201 * 1024), entetes=dict(vh, **J))[0] == 413, "POST vidéo trop lourde → 413")
        c, _, b = req(base, "POST", V("nom=../../etc/volcan%20v1.mp4&video=Volcan%20F1-F5&version=v1&duree=81.4"), brut=mp4, entetes=dict(vh, **J))
        v1 = json.loads(b)
        ok(c == 201 and v1["nom"] == "volcan_v1.mp4" and v1["taille"] == len(mp4) and v1["duree"] == 81.4, "POST vidéo : nom nettoyé (%s)" % v1.get("nom"))
        ok(os.path.isfile(os.path.join(media, "volcan_v1.mp4")) and not [f for f in os.listdir(media) if f.endswith(".part")], "fichier écrit dans media/, aucun .part")
        c, _, b = req(base, "POST", V("nom=volcan_v2.mp4&video=Volcan%20F1-F5&version=v2"), brut=mp4, entetes=dict(vh, **J))
        ok(c == 201, "POST vidéo v2")
        c, _, b = req(base, "POST", V("nom=autre.mp4&video=Physique&version=v1"), brut=mp4, entetes=dict(vh, **J))
        ok(c == 201, "POST vidéo d'une autre vidéo")
        c, _, b = req(base, "POST", V("nom=quatre.mp4&video=X"), brut=mp4, entetes=dict(vh, **J))
        ok(c == 507 and "supprime" in json.loads(b)["erreur"], "quota de vidéos atteint → 507 + message clair")
        lst = json.loads(req(base, "GET", "/api/videos")[2])["items"]
        ok([x["nom"] for x in lst] == ["autre.mp4", "volcan_v2.mp4", "volcan_v1.mp4"], "GET /api/videos : plus récentes en haut")
        c, h, b = req(base, "GET", "/media/volcan_v1.mp4", entetes={"Range": "bytes=0-99"})
        ok(c == 206 and len(b) == 100 and h["Content-Range"] == "bytes 0-99/%d" % len(mp4) and h["Content-Type"] == "video/mp4", "GET /media Range → 206")
        c, h, b = req(base, "GET", "/media/volcan_v1.mp4", entetes={"Range": "bytes=-10"})
        ok(c == 206 and b == mp4[-10:], "Range suffixe → 206 (10 derniers octets)")
        ok(req(base, "GET", "/media/volcan_v1.mp4", entetes={"Range": "bytes=99999-"})[0] == 416, "Range hors fichier → 416")
        c, h, b = req(base, "GET", "/media/volcan_v1.mp4?dl=1")
        ok(c == 200 and b == mp4 and "attachment" in h.get("Content-Disposition", ""), "téléchargement complet (attachment)")
        for chemin in ("/media/..%2Fserver.py", "/media/../server.py", "/media/%2e%2e%2fdata%2ftodo.json", "/media/todo.json", "/media/"):
            ok(req(base, "GET", chemin)[0] == 404, "traversée refusée : %s" % chemin)
        ok(req(base, "DELETE", "/api/videos/autre.mp4")[0] == 403, "DELETE vidéo sans jeton → 403")
        # --- avis (sans jeton : page) ; cartes « en cours » pour l'appariement automatique
        cartes = [{"video": "Volcans F1→F5", "compte": "Volcans", "ordre": 1, "tache": "Montage v2", "statut": "fait",
                   "lien": "rendus/volcan_f1f5/volcan_2026-12-09_1_v2.mp4"},
                  {"video": "Volcans F1→F5", "compte": "Volcans", "ordre": 2, "tache": "Avis", "statut": "attend user"},
                  {"video": "Volcans F1→F5", "compte": "Volcans", "ordre": 3, "tache": "Publication", "statut": "à faire"},
                  {"video": "Volcan Japon", "compte": "Volcans", "ordre": 1, "tache": "Avis", "statut": "attend user"}]
        ok(req(base, "PUT", "/api/encours", cartes, J)[0] == 200, "PUT encours : cartes Volcans F1→F5 + Volcan Japon")
        ver0 = json.loads(req(base, "GET", "/api/version")[2])
        ev0 = json.loads(req(base, "GET", "/api/reviews/events?since=0")[2])["last"]
        c, _, b = req(base, "POST", "/api/reviews", {"video": "Volcan F1-F5", "nom": "volcan_v2.mp4", "texte": inj + "\r\nligne 2"})
        a1 = json.loads(b)
        ok(c == 201 and a1["texte"] == inj + "\nligne 2" and a1["version"] == "v2" and a1["statut"] == "nouveau", "POST avis (HTML gardé brut, retour ligne, version)")
        er = {(r["video"], r["tache"]): r for r in json.loads(req(base, "GET", "/api/encours")[2])["rows"]}
        av = er[("Volcans F1→F5", "Avis")]
        ok(a1["carte"] == "Volcans F1→F5" and av["statut"] == "fait" and av["agent"] == "Moi" and av["mis_a_jour"].startswith("2026-12-09T10:00"),
           "avis « Volcan F1-F5 » → étape « Avis » de « Volcans F1→F5 » = fait (agent Moi, mis_a_jour)")
        ok(er[("Volcans F1→F5", "Publication")]["statut"] == "à faire" and er[("Volcan Japon", "Avis")]["statut"] == "attend user",
           "Publication reste « à faire », l'autre carte Volcan n'est pas touchée")
        ver1 = json.loads(req(base, "GET", "/api/version")[2])
        ok(ver1["v"] != ver0["v"] and ver1["parts"]["encours"] != ver0["parts"]["encours"] and ver1["parts"]["reviews"] != ver0["parts"]["reviews"]
           and ver1["parts"]["revenus"] == ver0["parts"]["revenus"] and ver1["parts"]["todo"] == ver0["parts"]["todo"],
           "GET /api/version : encours + reviews changent, revenus et todo non")
        lst = {x["nom"]: x for x in json.loads(req(base, "GET", "/api/videos")[2])["items"]}
        ok(lst["volcan_v1.mp4"]["termine_le"] and lst["volcan_v2.mp4"]["termine_le"] and lst["volcan_v1.mp4"]["retrait_le"].startswith("2026-12-10T10:00")
           and not lst["autre.mp4"].get("termine_le"), "avis → vidéo terminée (toutes versions), retrait prévu 24 h plus tard")
        ok(req(base, "POST", "/api/reviews", {"video": "R", "texte": "x" * 2001})[0] == 400, "avis > 2000 car. → 400")
        ok(req(base, "POST", "/api/reviews", {"video": "R", "texte": "  \n "})[0] == 400, "avis vide → 400")
        ok(req(base, "POST", "/api/reviews", {"video": "", "texte": "a"})[0] == 400, "avis sans vidéo → 400")
        ok(req(base, "POST", "/api/reviews", {"video": "R", "nom": "../x.mp4", "texte": "a"})[0] == 400, "avis nom de fichier invalide → 400")
        ok(req(base, "POST", "/api/reviews", {"video": "R", "nom": "absente.mp4", "texte": "a"})[0] == 404, "avis sur vidéo absente → 404")
        ok(req(base, "POST", "/api/reviews", {"video": "R", "texte": "a"}, {"Origin": "http://evil.example"})[0] == 403, "avis autre origine → 403")
        c, _, b = req(base, "POST", "/api/reviews", {"video": "Idée libre", "texte": "avis libre"})
        a2 = json.loads(b)
        ok(c == 201 and a2["fichier"] == "", "avis libre (vidéo hors liste)")
        # vocal
        ok(req(base, "POST", "/api/reviews/audio?video=Physique&ext=mp3", brut=b"ID3...", entetes={"Content-Type": "audio/mpeg"})[0] == 400, "vocal .mp3 refusé")
        c, _, b = req(base, "POST", "/api/reviews/audio?video=Physique", brut=b"\x1aE\xdf\xa3webm", entetes={"Content-Type": "audio/webm;codecs=opus"})
        a3 = json.loads(b)
        ok(c == 201 and a3["texte"] == "(vocal)" and a3["audio"].endswith(".webm") and a3["video"] == "Physique"
           and os.path.isfile(os.path.join(tmp, "avis_audio", a3["audio"])), "vocal webm → data/avis_audio/, texte « (vocal) »")
        ok(entetes_seuls(port, "/api/reviews/audio?video=X&ext=m4a", 15 * 1024 * 1024 + 1, {"Content-Type": "audio/mp4"}) == 413,
           "vocal > 15 Mo → 413 (refusé avant l'envoi du corps)")
        evs = json.loads(req(base, "GET", "/api/reviews/events?since=%d" % ev0)[2])
        ok(len(evs["events"]) == 3 and evs["events"][2]["texte"].startswith("(vocal) ") and evs["events"][2]["texte"].endswith(a3["audio"]),
           "events avis : 3 nouveaux, le vocal donne le chemin du fichier")
        # réponses de Jarvis : jeton obligatoire
        ua = "/api/reviews/%d" % a1["id"]
        ok(req(base, "PATCH", ua, {"statut": "lu"})[0] == 403, "PATCH avis sans jeton → 403")
        ok(req(base, "PATCH", ua, {"statut": "fini"}, J)[0] == 400, "PATCH avis statut inconnu → 400")
        ok(req(base, "PATCH", ua, {"reponse": "r" * 501}, J)[0] == 400, "PATCH réponse > 500 → 400")
        c, _, b = req(base, "PATCH", ua, {"statut": "traite", "reponse": "Corrigé en v3."}, J)
        ok(c == 200 and json.loads(b)["statut"] == "traite" and json.loads(b)["reponse"] == "Corrigé en v3.", "PATCH avis traite + réponse (jeton)")
        c, _, b = req(base, "PATCH", "/api/reviews/%d" % a3["id"], {"texte_transcrit": "baisse la musique"}, J)
        ok(c == 200 and json.loads(b)["texte_transcrit"] == "baisse la musique", "PATCH texte_transcrit du vocal")
        ok(len(json.loads(req(base, "GET", "/api/reviews/events?since=%d" % ev0)[2])["events"]) == 3, "les PATCH d'avis ne créent pas d'événement")
        ok(req(base, "DELETE", "/api/reviews/%d" % a2["id"])[0] == 200 and req(base, "DELETE", "/api/reviews/%d" % a2["id"])[0] == 404, "DELETE avis sans jeton (page)")
        # --- retrait 24 h après « terminée » (horloge simulée)
        def regle(t):
            with open(horloge, "w") as f:
                f.write(t)
            time.sleep(1.0)
        # appariement : idempotent, tolérant (nom de fichier seul), ambigu → rien
        enc_avant = req(base, "GET", "/api/encours")[2]
        regle("2026-12-09T10:30:00+01:00")
        c, _, b = req(base, "POST", "/api/reviews", {"video": "Volcan F1-F5", "nom": "volcan_v2.mp4", "texte": "encore"})
        ok(c == 201 and json.loads(b)["carte"] == "Volcans F1→F5" and req(base, "GET", "/api/encours")[2] == enc_avant,
           "2e avis sur la même vidéo : rien ne change (idempotent)")
        req(base, "DELETE", "/api/reviews/%d" % json.loads(b)["id"])
        c, _, b = req(base, "POST", "/api/reviews", {"video": "Volcan", "texte": "lequel ?"})
        ok(c == 201 and json.loads(b)["carte"] == "" and req(base, "GET", "/api/encours")[2] == enc_avant,
           "avis « Volcan » (2 cartes Volcan possibles) → ambigu, aucune carte touchée")
        req(base, "DELETE", "/api/reviews/%d" % json.loads(b)["id"])
        cartes[3] = dict(cartes[3], lien="rendus/volcan_japon/volcan_2026-12-08_1_v6.mp4")
        req(base, "PUT", "/api/encours", cartes, J)
        c, _, b = req(base, "POST", "/api/reviews/audio?video=volcan_2026-12-08_1_v6_tg&ext=m4a", brut=b"\x00\x00\x00\x18ftypM4A ", entetes={"Content-Type": "audio/mp4"})
        er = {(r["video"], r["tache"]): r for r in json.loads(req(base, "GET", "/api/encours")[2])["rows"]}
        ok(c == 201 and json.loads(b)["carte"] == "Volcan Japon" and er[("Volcan Japon", "Avis")]["statut"] == "fait",
           "avis vocal nommé d'après le fichier livré (volcan_2026-12-08_1_v6_tg) → carte « Volcan Japon » trouvée par le lien")
        req(base, "DELETE", "/api/reviews/%d" % json.loads(b)["id"])
        regle("2026-12-09T10:00:00+01:00")
        noms = lambda: [x["nom"] for x in json.loads(req(base, "GET", "/api/videos")[2])["items"]]
        regle("2026-12-10T09:59:00+01:00")
        ok("volcan_v1.mp4" in noms() and "volcan_v2.mp4" in noms(), "23 h 59 après l'avis : vidéos toujours là")
        ok(req(base, "PATCH", "/api/videos/autre.mp4", {"termine": True})[0] == 403, "PATCH vidéo terminée sans jeton → 403")
        c, _, b = req(base, "PATCH", "/api/videos/autre.mp4", {"termine": True}, J)
        ok(c == 200 and json.loads(b)["retrait_le"].startswith("2026-12-11T09:59"), "PATCH vidéo terminée (jeton) → retrait le lendemain")
        req(base, "PUT", "/api/encours", [{"video": "Volcan F1-F5", "compte": "Volcans", "ordre": 1, "tache": "Montage", "statut": "fait"},
                                          {"video": "Garde", "compte": "Chaîne B", "ordre": 1, "tache": "Script", "statut": "en cours"}], J)
        regle("2026-12-10T10:01:00+01:00")
        ok(noms() == ["autre.mp4"], "24 h 01 : les 2 versions retirées du site")
        jour = os.path.join(vues, "2026-12-10")
        ok(sorted(os.listdir(jour)) == ["volcan_v1.mp4", "volcan_v2.mp4"] and not os.path.exists(os.path.join(media, "volcan_v1.mp4")),
           "fichiers DÉPLACÉS dans media_vues/2026-12-10/ (pas effacés)")
        ok(req(base, "GET", "/media/volcan_v1.mp4")[0] == 404, "vidéo retirée : plus lisible")
        e = json.loads(req(base, "GET", "/api/encours")[2])
        arch = os.listdir(os.path.join(tmp, "archive"))
        ok([r["video"] for r in e["rows"]] == ["Garde"] and any("Volcan" in f for f in arch), "carte encours de la vidéo archivée dans data/archive/")
        ok(len(json.loads(req(base, "GET", "/api/reviews")[2])["items"]) == 2, "avis gardés dans l'historique")
        c, _, b = req(base, "DELETE", "/api/videos/autre.mp4", entetes=J)
        ok(c == 200 and os.path.isfile(os.path.join(jour, "autre.mp4")), "DELETE vidéo (jeton) → déplacée, jamais effacée")
        # disque insuffisant simulé (relance avec MIN_FREE_BYTES énorme)
        srv.terminate(); srv.wait(5)
        env2 = dict(env, MIN_FREE_BYTES=str(10 ** 18))
        srv = subprocess.Popen([sys.executable, os.path.join(RACINE, "server.py")], env=env2, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        for _ in range(50):
            try:
                if req(base, "GET", "/api/sante")[0] == 200:
                    break
            except OSError:
                time.sleep(0.1)
        c, _, b = req(base, "POST", V("nom=b.mp4&video=X"), brut=mp4, entetes=dict(vh, **J))
        ok(c == 507 and "espace disque" in json.loads(b)["erreur"], "disque insuffisant simulé → 507")
        # --- todo_cli : revenus, avis, vidéos
        fr = os.path.join(tmp, "imp.csv")
        with open(fr, "w") as f:
            f.write("date,chaine,eur,montant_origine,devise,precision\n2027-02-01,Chaîne C,1.5,,,\n2027-02-02,Chaîne B,2,2.4,USD,exact\n")
        r = subprocess.run(cli + ["revenus-import", fr], env=envc, capture_output=True, text=True)
        ok(r.returncode == 0 and "2 ajoutée" in r.stdout, "todo_cli revenus-import")
        r = subprocess.run(cli + ["revenus-add", "2027-02-01", "Chaîne C", "2,5"], env=envc, capture_output=True, text=True)
        ok(r.returncode == 0 and "1 remplacée" in r.stdout, "todo_cli revenus-add (remplace)")
        r = subprocess.run(cli + ["reviews"], env=envc, capture_output=True, text=True)
        ok(r.returncode == 0 and "Corrigé en v3." in r.stdout, "todo_cli reviews")
        r = subprocess.run(cli + ["review-status", str(a3["id"]), "lu", "je regarde"], env=envc, capture_output=True, text=True)
        ok(r.returncode == 0 and "lu" in r.stdout, "todo_cli review-status")
        fv = os.path.join(tmp, "cli.mp4")
        with open(fv, "wb") as f:
            f.write(mp4)
        srv.terminate(); srv.wait(5)
        srv = subprocess.Popen([sys.executable, os.path.join(RACINE, "server.py")], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        for _ in range(50):
            try:
                if req(base, "GET", "/api/sante")[0] == 200:
                    break
            except OSError:
                time.sleep(0.1)
        r = subprocess.run(cli + ["video-put", fv, "Vidéo CLI", "v1"], env=envc, capture_output=True, text=True)
        ok(r.returncode == 0 and "/media/cli.mp4" in r.stdout, "todo_cli video-put (curl en flux)")
        r = subprocess.run(cli + ["videos"], env=envc, capture_output=True, text=True)
        ok(r.returncode == 0 and "cli.mp4" in r.stdout, "todo_cli videos")
        r = subprocess.run(cli + ["video-termine", "cli.mp4"], env=envc, capture_output=True, text=True)
        ok(r.returncode == 0 and "retirée du site le" in r.stdout, "todo_cli video-termine")
        # --- moniteur : une ligne par nouvel ajout to-do ou nouvel avis, un curseur par flux
        etat = os.path.join(tmp, "moniteur.cursor")
        mon = subprocess.Popen(["bash", os.path.join(RACINE, "todo_monitor.sh"), base, etat], env=dict(os.environ, INTERVALLE="0.3"),
                               stdout=subprocess.PIPE, text=True, start_new_session=True)
        time.sleep(1.2)   # premier passage : se cale sur les derniers événements sans rien imprimer
        req(base, "POST", "/api/todo", {"texte": "Tâche du moniteur"})
        req(base, "POST", "/api/reviews", {"video": "Vidéo M", "texte": "ligne 1\nligne 2 " + "x" * 300})
        c, _, b = req(base, "POST", "/api/reviews/audio?video=Vid%C3%A9o%20V&ext=m4a", brut=b"\x00\x00\x00\x18ftypM4A ", entetes={"Content-Type": "audio/mp4"})
        vocal = json.loads(b)["audio"]
        time.sleep(1.5)
        os.killpg(mon.pid, 15)   # tout le groupe (bash + sleep/curl en cours)
        brut = mon.communicate(timeout=5)[0].splitlines()
        # les deux flux sont interrogés l'un après l'autre : l'ordre to-do / avis peut varier, pas l'ordre dans un flux
        lignes = [x for x in brut if x.startswith("NOUVELLE_TODO")] + [x for x in brut if not x.startswith("NOUVELLE_TODO")]
        ok(lignes[0] == "NOUVELLE_TODO: Tâche du moniteur", "moniteur : NOUVELLE_TODO (%s)" % (lignes[:1],))
        ok(len(lignes) == 3 and lignes[1].startswith("NOUVEL_AVIS: Vidéo M :: ligne 1 ligne 2 xxx") and len(lignes[1]) == len("NOUVEL_AVIS: Vidéo M :: ") + 200,
           "moniteur : NOUVEL_AVIS sur une ligne, 200 caractères max")
        ok(len(lignes) == 3 and lignes[2] == "NOUVEL_AVIS: Vidéo V :: (vocal) " + os.path.join(tmp, "avis_audio", vocal), "moniteur : vocal → chemin du fichier audio")
        ok(os.path.isfile(etat) and os.path.isfile(etat + ".avis"), "moniteur : un curseur par flux (todo + avis)")
        mon = subprocess.Popen(["bash", os.path.join(RACINE, "todo_monitor.sh"), base, etat], env=dict(os.environ, INTERVALLE="0.3"),
                               stdout=subprocess.PIPE, text=True, start_new_session=True)
        time.sleep(1.0)
        os.killpg(mon.pid, 15)
        ok(mon.communicate(timeout=5)[0] == "", "moniteur relancé : rien de réimprimé")
        c, _, b = req(base, "POST", "/api/commandes", {"chaine": "Volcans", "type": "kakashi", "reference": "https://example.com/x", "note": "essai"})
        ok(c == 201 and json.loads(b)["statut"] == "nouvelle", "commande créée (onglet Créer)")
        c, _, b = req(base, "GET", "/api/commandes")
        ok(c == 200 and len(json.loads(b)["items"]) == 1, "commande listée")
        ok(req(base, "POST", "/api/commandes", {"chaine": "x", "type": "kakashi"})[0] == 400, "commande : chaîne inconnue → 400")
        ok(req(base, "PATCH", "/api/commandes/1", {"statut": "en_cours"})[0] == 403, "commande : PATCH sans jeton → 403")
        teste_revue(base, tmp, env)
        teste_scripts(base, tmp, env)
        sid = json.loads(req(base, "GET", "/api/scripts")[2])["items"][0]["id"]
        c, _, b = req(base, "POST", "/api/scripts/%d/final" % sid, {"final": True})
        ok(c == 200 and json.loads(b).get("final_le"), "script marqué final")
        ok(any("Script final validé" in i["texte"] for i in json.loads(req(base, "GET", "/api/todo")[2])["items"]), "script final → ligne pour Jarvis")
        c, _, b = req(base, "POST", "/api/scripts/%d/final" % sid, {"final": False})
        ok(c == 200 and not json.loads(b).get("final_le"), "script final annulé")
        ok(req(base, "OPTIONS", "/api/todo")[0] == 405, "OPTIONS (préflight CORS) → 405")
        ok(req(base, "DELETE", "/api/encours")[0] == 405, "DELETE /api/encours → 405")
        ok(not [f for f in os.listdir(tmp) if f.startswith(".tmp-")] and not [f for f in os.listdir(media) if f.endswith(".part")],
           "aucun fichier temporaire restant")
    finally:
        srv.terminate()
        srv.wait(5)
        shutil.rmtree(tmp, ignore_errors=True)
    print("\n%s" % ("TOUT EST BON" if not ECHECS else "%d ÉCHEC(S)" % len(ECHECS)))
    return 1 if ECHECS else 0


if __name__ == "__main__":
    sys.exit(main())
