"""Lit config.env (à la racine du studio) et renvoie un réglage.
Ordre : variable d'environnement > config.env > valeur par défaut. Bibliothèque standard uniquement."""
import os

STUDIO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_cache = None


def _lire():
    global _cache
    if _cache is None:
        _cache = {}
        p = os.path.join(STUDIO, "config.env")
        if os.path.exists(p):
            for ligne in open(p, encoding="utf-8"):
                ligne = ligne.strip()
                if ligne and not ligne.startswith("#") and "=" in ligne:
                    k, v = ligne.split("=", 1)
                    _cache[k.strip()] = v.strip().strip("'\"")
    return _cache


def reglage(nom, defaut=""):
    v = os.environ.get(nom) or _lire().get(nom)
    return os.path.expanduser(os.path.expandvars(v)) if v else defaut


def secret(nom_fichier):
    """Chemin d'un fichier secret dans SECRETS_DIR (jamais dans le dépôt)."""
    d = reglage("SECRETS_DIR", os.path.expanduser("~/.local/share/autotiktok-secrets"))
    return os.path.join(d, nom_fichier)
