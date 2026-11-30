"""Reads config.env (at the studio root) and returns a setting.
Order: environment variable > config.env > default value. Standard library only."""
import os

STUDIO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_cache = None


def _read():
    global _cache
    if _cache is None:
        _cache = {}
        p = os.path.join(STUDIO, "config.env")
        if os.path.exists(p):
            for line in open(p, encoding="utf-8"):
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    _cache[k.strip()] = v.strip().strip("'\"")
    return _cache


def setting(name, default=""):
    v = os.environ.get(name) or _read().get(name)
    return os.path.expanduser(os.path.expandvars(v)) if v else default


def secret(file_name):
    """Path of a secret file in SECRETS_DIR (never in the repo)."""
    d = setting("SECRETS_DIR", os.path.expanduser("~/.local/share/autotiktok-secrets"))
    return os.path.join(d, file_name)
