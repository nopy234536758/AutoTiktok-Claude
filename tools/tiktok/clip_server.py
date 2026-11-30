#!/usr/bin/env python3
"""Small local web page with a big "COPY" button to put a text in the clipboard
of an Android phone (useful for umlauts/emojis that `adb shell input text` cannot handle).

⚠️ Last resort only: pasting a whole text looks like a bot (see
prompts/phones.md). Prefer human.py `type` (on-screen keyboard, key by key).

Usage:
  python3 tools/tiktok/clip_server.py KEY=file.txt [KEY2=file2.txt ...]
  adb reverse tcp:8765 tcp:8765        # then open http://127.0.0.1:8765/KEY in Chrome on the phone
"""
import html
import http.server
import sys

TXT = {}
for arg in sys.argv[1:]:
    key, _, path = arg.partition("=")
    TXT["/" + key] = open(path, encoding="utf-8").read().strip()
if not TXT:
    sys.exit(__doc__)


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        t = TXT.get(self.path)
        if t is None:
            self.send_response(404); self.end_headers(); return
        b = f'''<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width"><body style="margin:0;font:16px sans-serif">
<button id=b style="width:100%;height:300px;font-size:60px;background:#9dff5c">COPY</button><div id=s style="font-size:40px;padding:10px">...</div>
<textarea id=x style="width:100%;height:600px">{html.escape(t)}</textarea>
<script>b.onclick=async()=>{{x.select();let ok=false;try{{await navigator.clipboard.writeText(x.value);ok=true}}catch(e){{}};try{{ok=document.execCommand('copy')||ok}}catch(e){{}};s.textContent=ok?'COPIED':'FAILED'}}</script>'''.encode()
        self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.end_headers(); self.wfile.write(b)

    def log_message(self, *a):
        pass


http.server.ThreadingHTTPServer(('127.0.0.1', 8765), H).serve_forever()
