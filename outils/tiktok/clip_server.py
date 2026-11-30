#!/usr/bin/env python3
"""Petite page web locale avec un gros bouton « COPIER » pour mettre un texte dans le presse-papiers
d'un téléphone Android (utile pour les trémas/emojis que `adb shell input text` ne gère pas).

⚠️ À n'utiliser qu'en dernier recours : coller un texte entier ressemble à un robot (voir
prompts/telephones.md). Préfère humain.py `taper` (clavier à l'écran, touche par touche).

Usage :
  python3 outils/tiktok/clip_server.py CLE=fichier.txt [CLE2=fichier2.txt ...]
  adb reverse tcp:8765 tcp:8765        # puis ouvrir http://127.0.0.1:8765/CLE dans Chrome sur le téléphone
"""
import html
import http.server
import sys

TXT = {}
for arg in sys.argv[1:]:
    cle, _, chemin = arg.partition("=")
    TXT["/" + cle] = open(chemin, encoding="utf-8").read().strip()
if not TXT:
    sys.exit(__doc__)


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        t = TXT.get(self.path)
        if t is None:
            self.send_response(404); self.end_headers(); return
        b = f'''<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><body style="margin:0;font:16px sans-serif">
<button id=b style="width:100%;height:300px;font-size:60px;background:#9dff5c">COPIER</button><div id=s style="font-size:40px;padding:10px">...</div>
<textarea id=x style="width:100%;height:600px">{html.escape(t)}</textarea>
<script>b.onclick=async()=>{{x.select();let ok=false;try{{await navigator.clipboard.writeText(x.value);ok=true}}catch(e){{}};try{{ok=document.execCommand('copy')||ok}}catch(e){{}};s.textContent=ok?'COPIE OK':'ECHEC'}}</script>'''.encode()
        self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.end_headers(); self.wfile.write(b)

    def log_message(self, *a):
        pass


http.server.ThreadingHTTPServer(('127.0.0.1', 8765), H).serve_forever()
