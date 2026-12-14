#!/usr/bin/env python3
"""Sends a file to a LocalSend device (protocol v2) on the local network.

Usage: python3 localsend_send.py <file> [device_ip] [--name <part_of_the_name>]

- Without an IP: discovery by UDP multicast (224.0.0.167:53317) + HTTPS scan of the /24.
- Does not use TCP port 53317 (the PC's own LocalSend may hold it): this script's small
  /register server listens on 53318 and announces itself over http.
- Standard library only.
"""
import concurrent.futures
import hashlib
import http.client
import http.server
import ipaddress
import json
import mimetypes
import os
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone

ALIAS = os.environ.get("LOCALSEND_ALIAS", "AutoTiktok PC")
MCAST_GRP = "224.0.0.167"
LS_PORT = 53317
MY_PORT = 53318
# Client certificate, required by LocalSend on iOS and by recent Android versions
# (TLSV13_ALERT_CERTIFICATE_REQUIRED). Created automatically on first use (self-signed, outside the
# repo) if openssl is installed; by hand:
#   mkdir -p ~/.local/share/autotiktok-localsend && cd ~/.local/share/autotiktok-localsend
#   openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj "/CN=LocalSend" -keyout key.pem -out cert.pem
CERT_DIR = os.path.expanduser(os.environ.get("LOCALSEND_CERT_DIR", "~/.local/share/autotiktok-localsend"))
CERT, KEY = os.path.join(CERT_DIR, "cert.pem"), os.path.join(CERT_DIR, "key.pem")
if not (os.path.exists(CERT) and os.path.exists(KEY)) and shutil.which("openssl"):
    os.makedirs(CERT_DIR, mode=0o700, exist_ok=True)
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3650",
                    "-subj", "/CN=LocalSend", "-keyout", KEY, "-out", CERT], capture_output=True)
    if os.path.exists(KEY):
        os.chmod(KEY, 0o600)
HAS_CERT = os.path.exists(CERT) and os.path.exists(KEY)


def _fingerprint():
    """LocalSend fingerprint = SHA-256 of the certificate (DER); random without a certificate."""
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
ACCEPT_TIMEOUT = 130  # seconds allowed to accept on the phone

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
        s.connect(("10.255.255.255", 1))  # UDP: no packet is sent, only used to find the local IP
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


# ---------- discovery ----------
found = {}  # ip -> info
found_lock = threading.Lock()


def add_device(ip, info, how):
    if not isinstance(info, dict) or info.get("fingerprint") == FINGERPRINT:
        return
    with found_lock:
        if ip not in found:
            log(f"  found ({how}): {ip}  \"{info.get('alias')}\"  {info.get('deviceModel')} / {info.get('deviceType')}")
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
        log(f"  (/register server unavailable on {MY_PORT}: {e})")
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
        log(f"  (cannot listen to multicast: {e}, continuing without it)")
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
        log(f"  (multicast announce failed: {e})")
    s.close()


def probe_info(ip, timeout=1.5):
    """Queries /api/localsend/v2/info over https, then http."""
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
            add_device(ip, info, "scan")

    with concurrent.futures.ThreadPoolExecutor(max_workers=64) as ex:
        list(ex.map(job, ips))


def is_phone(info):
    t = (info.get("deviceType") or "").lower()
    m = (info.get("deviceModel") or "").lower()
    return t == "mobile" or "iphone" in m or "ios" in m


def discover(my_ip, name_hint=None):
    log("Looking for LocalSend devices…")
    srv = start_register_server()
    stop = threading.Event()
    threading.Thread(target=multicast_listen, args=(stop, my_ip), daemon=True).start()
    time.sleep(0.3)
    for _ in range(3):
        multicast_announce(my_ip)
        time.sleep(1.0)
    time.sleep(1.5)
    if not any(is_phone(i) for i in found.values()):
        log("Scanning the /24 network…")
        scan_subnet(my_ip)
    stop.set()
    if srv:
        srv.shutdown()
    cands = {ip: i for ip, i in found.items() if ip != my_ip}
    if name_hint:
        cands = {ip: i for ip, i in cands.items() if name_hint.lower() in (i.get("alias") or "").lower()}
    phones = {ip: i for ip, i in cands.items() if is_phone(i)}
    return phones or cands


# ---------- sending ----------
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

    log(f"Send request to {ip} ({info.get('alias')}): {name}, {size/1e6:.1f} MB")
    log(f"→ Accept on the phone (up to {ACCEPT_TIMEOUT} s)…")
    c = conn_for(ip, info, ACCEPT_TIMEOUT)
    try:
        c.request("POST", "/api/localsend/v2/prepare-upload", body=body,
                  headers={"Content-Type": "application/json"})
        r = c.getresponse()
        data = r.read()
    except socket.timeout:
        return "timeout", "no answer from the phone (not accepted in time)"
    finally:
        c.close()
    if r.status == 204:
        return "ok", "nothing to transfer (204)"
    if r.status != 200:
        msg = {401: "PIN required", 403: "refused on the phone", 409: "blocked by another session",
               429: "too many requests"}.get(r.status, data[:200].decode(errors="replace"))
        return "refused" if r.status == 403 else "error", f"HTTP {r.status}: {msg}"
    resp = json.loads(data)
    session = resp["sessionId"]
    token = resp["files"].get(file_id)
    if not token:
        return "refused", "file not accepted"

    log("Accepted. Transferring…")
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
        return "ok", f"sent in {dt:.0f} s ({size/1e6/max(dt,0.01):.1f} MB/s)"
    return "error", f"upload HTTP {r.status}: {data[:200].decode(errors='replace')}"


def main():
    args = sys.argv[1:]
    hint = None
    if "--name" in args:
        i = args.index("--name")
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
            log(f"No LocalSend answers on {ip}:{LS_PORT} (app open? same Wi-Fi?)")
            sys.exit(1)
        log(f"Device: {ip}  \"{info.get('alias')}\"  {info.get('deviceModel')}")
    else:
        devs = discover(my_ip, hint)
        if not devs:
            log("No LocalSend device found (app open in the foreground? same Wi-Fi?)")
            sys.exit(1)
        if len(devs) > 1:
            log("Several devices, give the IP: " + ", ".join(f"{k} ({v.get('alias')})" for k, v in devs.items()))
            sys.exit(1)
        ip, info = next(iter(devs.items()))
        if "protocol" not in info or "port" not in info:
            info = {**(probe_info(ip, timeout=4) or {}), **info}

    status, msg = send_file(path, ip, info)
    log(("OK: " if status == "ok" else "FAILED: ") + msg)
    sys.exit(0 if status == "ok" else 1)


if __name__ == "__main__":
    main()
