#!/usr/bin/env python3
"""Envoie un fichier vers un appareil LocalSend (protocole v2) du réseau local.

Usage : python3 localsend_envoi.py <fichier> [ip_appareil] [--nom <bout_du_nom>]

- Sans IP : découverte par multicast UDP (224.0.0.167:53317) + balayage HTTPS du /24.
- N'utilise pas le port 53317 en TCP (le LocalSend du PC peut l'occuper) : le petit
  serveur /register de ce script écoute sur 53318 et s'annonce en http.
- Bibliothèque standard uniquement.
"""
import concurrent.futures
import hashlib
import http.client
import http.server
import ipaddress
import json
import mimetypes
import os
import socket
import ssl
import struct
import sys
import threading
import time
import uuid
from datetime import datetime, timezone

ALIAS = os.environ.get("LOCALSEND_ALIAS", "AutoTiktok PC")
MCAST_GRP = "224.0.0.167"
LS_PORT = 53317
MY_PORT = 53318
# Certificat client (optionnel, exigé par LocalSend sur iOS : TLSV13_ALERT_CERTIFICATE_REQUIRED).
# Crée-le une fois, hors du dépôt :
#   mkdir -p ~/.local/share/autotiktok-localsend && cd ~/.local/share/autotiktok-localsend
#   openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=LocalSend" -keyout key.pem -out cert.pem
CERT_DIR = os.path.expanduser(os.environ.get("LOCALSEND_CERT_DIR", "~/.local/share/autotiktok-localsend"))
CERT, KEY = os.path.join(CERT_DIR, "cert.pem"), os.path.join(CERT_DIR, "key.pem")
HAS_CERT = os.path.exists(CERT) and os.path.exists(KEY)


def _fingerprint():
    """Empreinte LocalSend = SHA-256 du certificat (DER) ; aléatoire sans certificat."""
    if not HAS_CERT:
        return uuid.uuid4().hex
    der = ssl.PEM_cert_to_DER_cert(open(CERT).read())
    return hashlib.sha256(der).hexdigest()


FINGERPRINT = _fingerprint()
INFO = {
    "alias": ALIAS,
    "version": "2.0",
    "deviceModel": "Linux",
    "deviceType": "desktop",
    "fingerprint": FINGERPRINT,
    "port": MY_PORT,
    "protocol": "http",
    "download": False,
}
ACCEPT_TIMEOUT = 130  # secondes laissées pour accepter sur le téléphone

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE
if HAS_CERT:
    SSL_CTX.load_cert_chain(CERT, KEY)


def log(msg):
    print(msg, flush=True)


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # UDP : aucun paquet envoyé, sert à trouver l'IP locale
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


# ---------- découverte ----------
found = {}  # ip -> info
found_lock = threading.Lock()


def add_device(ip, info, how):
    if not isinstance(info, dict) or info.get("fingerprint") == FINGERPRINT:
        return
    with found_lock:
        if ip not in found:
            log(f"  trouvé ({how}) : {ip}  « {info.get('alias')} »  {info.get('deviceModel')} / {info.get('deviceType')}")
        found[ip] = {**found.get(ip, {}), **info}


class RegisterHandler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        if self.path.startswith("/api/localsend/v2/register"):
            try:
                add_device(self.client_address[0], json.loads(body or b"{}"), "register")
            except ValueError:
                pass
            out = json.dumps({k: INFO[k] for k in ("alias", "version", "deviceModel", "deviceType", "fingerprint", "download")}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
        else:
            self.send_response(404)
            self.end_headers()

    def do_GET(self):
        if self.path.startswith("/api/localsend/v2/info"):
            out = json.dumps(INFO).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *a):
        pass


def start_register_server():
    try:
        srv = http.server.ThreadingHTTPServer(("0.0.0.0", MY_PORT), RegisterHandler)
    except OSError as e:
        log(f"  (serveur /register indisponible sur {MY_PORT} : {e})")
        return None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def multicast_listen(stop, my_ip):
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        s.bind(("", LS_PORT))
        mreq = struct.pack("4s4s", socket.inet_aton(MCAST_GRP), socket.inet_aton(my_ip))
        s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        s.settimeout(0.5)
    except OSError as e:
        log(f"  (écoute multicast impossible : {e}, on continue sans)")
        return
    while not stop.is_set():
        try:
            data, addr = s.recvfrom(65535)
        except socket.timeout:
            continue
        except OSError:
            break
        try:
            add_device(addr[0], json.loads(data), "multicast")
        except ValueError:
            pass
    s.close()


def multicast_announce(my_ip):
    msg = json.dumps({**INFO, "announce": True}).encode()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    try:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(my_ip))
    except OSError:
        pass
    try:
        s.sendto(msg, (MCAST_GRP, LS_PORT))
    except OSError as e:
        log(f"  (annonce multicast échouée : {e})")
    s.close()


def probe_info(ip, timeout=1.5):
    """Interroge /api/localsend/v2/info en https puis http."""
    for proto in ("https", "http"):
        try:
            if proto == "https":
                c = http.client.HTTPSConnection(ip, LS_PORT, timeout=timeout, context=SSL_CTX)
            else:
                c = http.client.HTTPConnection(ip, LS_PORT, timeout=timeout)
            c.request("GET", "/api/localsend/v2/info?fingerprint=" + FINGERPRINT)
            r = c.getresponse()
            data = r.read()
            c.close()
            if r.status == 200:
                info = json.loads(data)
                info["protocol"] = proto
                info.setdefault("port", LS_PORT)
                return info
        except (OSError, ValueError, http.client.HTTPException):
            continue
    return None


def scan_subnet(my_ip):
    net = ipaddress.ip_network(my_ip + "/24", strict=False)
    ips = [str(h) for h in net.hosts() if str(h) != my_ip]

    def job(ip):
        info = probe_info(ip)
        if info:
            add_device(ip, info, "balayage")

    with concurrent.futures.ThreadPoolExecutor(max_workers=64) as ex:
        list(ex.map(job, ips))


def is_phone(info):
    t = (info.get("deviceType") or "").lower()
    m = (info.get("deviceModel") or "").lower()
    return t == "mobile" or "iphone" in m or "ios" in m


def discover(my_ip, name_hint=None):
    log("Recherche des appareils LocalSend…")
    srv = start_register_server()
    stop = threading.Event()
    threading.Thread(target=multicast_listen, args=(stop, my_ip), daemon=True).start()
    time.sleep(0.3)
    for _ in range(3):
        multicast_announce(my_ip)
        time.sleep(1.0)
    time.sleep(1.5)
    if not any(is_phone(i) for i in found.values()):
        log("Balayage du réseau /24…")
        scan_subnet(my_ip)
    stop.set()
    if srv:
        srv.shutdown()
    cands = {ip: i for ip, i in found.items() if ip != my_ip}
    if name_hint:
        cands = {ip: i for ip, i in cands.items() if name_hint.lower() in (i.get("alias") or "").lower()}
    phones = {ip: i for ip, i in cands.items() if is_phone(i)}
    return phones or cands


# ---------- envoi ----------
def conn_for(ip, info, timeout):
    port = int(info.get("port") or LS_PORT)
    if (info.get("protocol") or "https") == "https":
        return http.client.HTTPSConnection(ip, port, timeout=timeout, context=SSL_CTX)
    return http.client.HTTPConnection(ip, port, timeout=timeout)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def send_file(path, ip, info):
    size = os.path.getsize(path)
    name = os.path.basename(path)
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    file_id = uuid.uuid4().hex
    mtime = datetime.fromtimestamp(os.path.getmtime(path), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = json.dumps({
        "info": INFO,
        "files": {file_id: {
            "id": file_id, "fileName": name, "size": size, "fileType": mime,
            "sha256": sha256_of(path), "preview": None,
            "metadata": {"modified": mtime, "accessed": mtime},
        }},
    }).encode()

    log(f"Demande d'envoi à {ip} ({info.get('alias')}) : {name}, {size/1e6:.1f} Mo")
    log(f"→ Accepte sur le téléphone (jusqu'à {ACCEPT_TIMEOUT} s)…")
    c = conn_for(ip, info, ACCEPT_TIMEOUT)
    try:
        c.request("POST", "/api/localsend/v2/prepare-upload", body=body,
                  headers={"Content-Type": "application/json"})
        r = c.getresponse()
        data = r.read()
    except socket.timeout:
        return "timeout", "pas de réponse du téléphone (non accepté à temps)"
    finally:
        c.close()
    if r.status == 204:
        return "ok", "rien à transférer (204)"
    if r.status != 200:
        msg = {401: "PIN demandé", 403: "refusé sur le téléphone", 409: "bloqué par une autre session",
               429: "trop de requêtes"}.get(r.status, data[:200].decode(errors="replace"))
        return "refus" if r.status == 403 else "erreur", f"HTTP {r.status} : {msg}"
    resp = json.loads(data)
    session = resp["sessionId"]
    token = resp["files"].get(file_id)
    if not token:
        return "refus", "fichier non accepté"

    log("Accepté. Transfert…")
    c = conn_for(ip, info, 120)
    q = f"sessionId={session}&fileId={file_id}&token={token}"
    t0 = time.time()
    try:
        c.putrequest("POST", "/api/localsend/v2/upload?" + q)
        c.putheader("Content-Type", mime)
        c.putheader("Content-Length", str(size))
        c.endheaders()
        sent, last = 0, 0
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                c.send(chunk)
                sent += len(chunk)
                pct = sent * 100 // size
                if pct >= last + 10:
                    last = pct - pct % 10
                    log(f"  {pct} %")
        r = c.getresponse()
        data = r.read()
    finally:
        c.close()
    dt = time.time() - t0
    if r.status == 200:
        return "ok", f"envoyé en {dt:.0f} s ({size/1e6/max(dt,0.01):.1f} Mo/s)"
    return "erreur", f"upload HTTP {r.status} : {data[:200].decode(errors='replace')}"


def main():
    args = sys.argv[1:]
    hint = None
    if "--nom" in args:
        i = args.index("--nom")
        hint = args[i + 1]
        del args[i:i + 2]
    if not args or not os.path.isfile(args[0]):
        print(__doc__)
        sys.exit(2)
    path = args[0]
    my_ip = local_ip()

    if len(args) > 1:
        ip = args[1]
        info = probe_info(ip, timeout=4)
        if not info:
            log(f"Aucun LocalSend ne répond sur {ip}:{LS_PORT} (app ouverte ? même Wi-Fi ?)")
            sys.exit(1)
        log(f"Appareil : {ip}  « {info.get('alias')} »  {info.get('deviceModel')}")
    else:
        devs = discover(my_ip, hint)
        if not devs:
            log("Aucun appareil LocalSend trouvé (app ouverte au premier plan ? même Wi-Fi ?)")
            sys.exit(1)
        if len(devs) > 1:
            log("Plusieurs appareils, précise l'IP : " + ", ".join(f"{k} ({v.get('alias')})" for k, v in devs.items()))
            sys.exit(1)
        ip, info = next(iter(devs.items()))
        if "protocol" not in info or "port" not in info:
            info = {**(probe_info(ip, timeout=4) or {}), **info}

    status, msg = send_file(path, ip, info)
    log(("OK : " if status == "ok" else "ÉCHEC : ") + msg)
    sys.exit(0 if status == "ok" else 1)


if __name__ == "__main__":
    main()
