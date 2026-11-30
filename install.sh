#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────
#  Installation de Jarvis (à lancer une seule fois)
#  Utilisation :  cd AutoTiktok-Claude && ./install.sh
# ─────────────────────────────────────────────────────────────
set -euo pipefail

STUDIO="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
cd "$STUDIO"

vert()  { printf '\033[32m%s\033[0m\n' "$*"; }
jaune() { printf '\033[33m%s\033[0m\n' "$*"; }
rouge() { printf '\033[31m%s\033[0m\n' "$*"; }

echo "== Installation de Jarvis dans : $STUDIO"
echo

# ── 1. Outils nécessaires ────────────────────────────────────
trouver() { command -v "$1" 2>/dev/null || true; }

CLAUDE_BIN="$(trouver claude)"
for c in "$HOME/.local/bin/claude" "$HOME/.claude/local/claude"; do
  if [[ -z "$CLAUDE_BIN" && -x "$c" ]]; then CLAUDE_BIN="$c"; fi
done
BUN_BIN="$(trouver bun)"
if [[ -z "$BUN_BIN" && -x "$HOME/.bun/bin/bun" ]]; then BUN_BIN="$HOME/.bun/bin/bun"; fi
TMUX_BIN="$(trouver tmux)"

manque=()
[[ -n "$CLAUDE_BIN" ]] || manque+=("Claude Code (commande claude)")
[[ -n "$BUN_BIN" ]]    || manque+=("Bun")
[[ -n "$TMUX_BIN" ]]   || manque+=("tmux")
command -v flock >/dev/null 2>&1 || manque+=("flock (paquet util-linux)")
if (( ${#manque[@]} > 0 )); then
  rouge "Il manque : ${manque[*]}"
  echo "Installe-les (voir README.md, section « Prérequis »), puis relance ./install.sh"
  exit 1
fi
vert "✓ claude, bun, tmux et flock trouvés"

# Version de Claude Code
version_min() { [[ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | head -n 1)" == "$1" ]]; }  # vrai si $1 <= $2
version="$("$CLAUDE_BIN" --version 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | head -n 1 || true)"
if [[ -z "$version" ]]; then
  jaune "! Impossible de lire la version de Claude Code (on continue)"
elif ! version_min 2.1.80 "$version"; then
  rouge "Claude Code $version est trop ancien pour Telegram (il faut au moins 2.1.80). Lance : claude update"
  exit 1
elif ! version_min 2.1.288 "$version"; then
  jaune "! Claude Code $version : fais « claude update » pour profiter de tous les réglages d'économie"
else
  vert "✓ Claude Code $version"
fi

# ── 2. Réglages (config.env) ─────────────────────────────────
CHEMIN="$PATH"
for d in "$(dirname "$BUN_BIN")" "$(dirname "$CLAUDE_BIN")"; do
  case ":$CHEMIN:" in *":$d:"*) ;; *) CHEMIN="$d:$CHEMIN" ;; esac
done

if [[ -f config.env ]]; then
  jaune "! config.env existe déjà : je le garde (supprime-le pour le recréer)"
else
  {
    echo "# Réglages de Jarvis. Après une modification : jarvis restart"
    printf 'CLAUDE_BIN=%q\n' "$CLAUDE_BIN"
    printf 'TMUX_BIN=%q\n' "$TMUX_BIN"
    printf 'JARVIS_PATH=%q\n' "$CHEMIN"
    echo
    echo "# Nom de la session tmux"
    echo "JARVIS_SESSION=jarvis"
    echo "# Sieste : redémarrage à neuf après X minutes de repos (économise des tokens)"
    echo "SIESTE_MINUTES=60"
    echo "# Filet de sécurité si Jarvis reste « au travail » sans aucune activité (en heures)"
    echo "OCCUPE_MAX_HEURES=6"
    echo "# 1 = Jarvis visible aussi dans l'app Claude (onglet Code), 0 = Telegram seulement"
    echo "REMOTE_CONTROL=1"
    echo "NOM_REMOTE=Jarvis"
    echo "# Noms des programmes lourds : pas de sieste tant qu'un de ceux-là tourne"
    echo "# (les tâches lancées via bin/lourd sont protégées de toute façon)"
    echo "MOTIFS_LOURDS='ffmpeg|ffprobe|rhubarb|whisperx|auto-editor'"
    echo "# Token du bot Telegram (donné par @BotFather). Secret : ne le partage jamais."
    echo "TELEGRAM_BOT_TOKEN="
    echo
    echo "# ── Téléphones (facultatif, voir README) ──"
    echo "# Dossier des secrets (codes de déverrouillage…), hors du dépôt, chmod 700"
    echo "SECRETS_DIR=\$HOME/.local/share/autotiktok-secrets"
    echo "# Android : numéro de série adb (commande « adb devices »)"
    echo "ANDROID_SERIAL="
    echo "# iPhone : chemin de pymobiledevice3 et bundle id du runner WebDriverAgent"
    echo "PMD3=pymobiledevice3"
    echo "WDA_BUNDLE="
  } > config.env
  vert "✓ config.env créé"
fi
chmod 600 config.env

# Token du bot : variable JARVIS_TELEGRAM_TOKEN, ou question si on est au clavier
jeton="${JARVIS_TELEGRAM_TOKEN:-}"
if [[ -z "$jeton" ]] && ! grep -qE '^TELEGRAM_BOT_TOKEN=.+' config.env && [[ -t 0 ]]; then
  echo
  read -r -s -p "Colle le token de ton bot Telegram (ou Entrée pour le faire plus tard) : " jeton || true
  echo
fi
if [[ -n "$jeton" ]]; then
  { grep -v '^TELEGRAM_BOT_TOKEN=' config.env; printf 'TELEGRAM_BOT_TOKEN=%q\n' "$jeton"; } > config.env.tmp
  mv -f config.env.tmp config.env && chmod 600 config.env
  vert "✓ Token Telegram enregistré dans config.env"
fi

# ── 3. Dossiers et droits ────────────────────────────────────
chmod +x bin/jarvis bin/jarvis-boucle bin/jarvis-hook bin/lourd bin/importer-sessions
mkdir -p .jarvis corbeille medias cerveau
mkdir -p "$HOME/.local/share/autotiktok-secrets" && chmod 700 "$HOME/.local/share/autotiktok-secrets"
if ! grep -q "Jarvis installé" cerveau/journal.md 2>/dev/null; then
  echo "- $(date +%F) : Jarvis installé." >> cerveau/journal.md
fi
vert "✓ Dossiers prêts"

# ── 3b. Plugin Telegram officiel ─────────────────────────────
journal_plugin="$STUDIO/.jarvis/plugin-telegram.log"
if timeout 180 "$CLAUDE_BIN" plugin install telegram@claude-plugins-official --scope user </dev/null >"$journal_plugin" 2>&1 \
   || timeout 180 "$CLAUDE_BIN" plugin install telegram --marketplace anthropics/claude-plugins-official --scope user </dev/null >>"$journal_plugin" 2>&1; then
  vert "✓ Plugin Telegram installé"
else
  jaune "! Plugin Telegram pas installé automatiquement (détails : .jarvis/plugin-telegram.log)."
  echo "    Lance « claude » et tape : /plugin install telegram@claude-plugins-official"
fi

# ── 3c. Historique (git) : chaque changement est réversible ──
if command -v git >/dev/null 2>&1; then
  if [[ ! -d .git ]]; then
    [[ -f .gitignore ]] || printf '%s\n' "medias/" "corbeille/" "import/" ".jarvis/" "config.env" "config.env.tmp" \
      "*.mp4" "*.mov" "*.mkv" "*.wav" "*.mp3" > .gitignore
    git init -q
    git config user.name "Jarvis"
    git config user.email "jarvis@localhost"
    git add -A && git commit -qm "Installation de Jarvis" >/dev/null
    vert "✓ Historique git créé (« annule le dernier changement » devient possible)"
  else
    vert "✓ Historique git déjà en place"
  fi
else
  jaune "! git absent : pas d'historique des changements (sudo apt install git pour l'activer)"
fi

# ── 4. Commande « jarvis » ───────────────────────────────────
mkdir -p "$HOME/.local/bin"
ln -sf "$STUDIO/bin/jarvis" "$HOME/.local/bin/jarvis"
case ":$PATH:" in
  *":$HOME/.local/bin:"*) vert "✓ Commande « jarvis » disponible" ;;
  *)
    jaune "! Pour taper « jarvis » de partout, ajoute ~/.local/bin à ton PATH :"
    echo "    echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.bashrc && source ~/.bashrc"
    ;;
esac

# ── 5. Démarrage automatique + siestes (systemd) ─────────────
if command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; then
  unites="$HOME/.config/systemd/user"
  mkdir -p "$unites"
  for f in systemd/*; do
    contenu="$(cat "$f")"
    printf '%s\n' "${contenu//@STUDIO@/$STUDIO}" > "$unites/$(basename "$f")"
  done
  if systemctl --user daemon-reload \
     && systemctl --user enable --now jarvis-sieste.timer >/dev/null 2>&1 \
     && systemctl --user enable jarvis.service >/dev/null 2>&1; then
    vert "✓ Démarrage automatique et siestes activés (systemd)"
  else
    jaune "! systemd n'a pas pu tout activer. Essaie à la main :"
    echo "    systemctl --user enable --now jarvis-sieste.timer && systemctl --user enable jarvis.service"
  fi
else
  jaune "! systemd utilisateur indisponible. Ajoute ces deux lignes avec « crontab -e » :"
  echo "    @reboot $STUDIO/bin/jarvis start"
  echo "    */5 * * * * $STUDIO/bin/jarvis sieste"
fi

# ── 6. Bloquer Fable (optionnel) ─────────────────────────────
echo
reponse="${JARVIS_BLOQUER_FABLE:-}"
if [[ -z "$reponse" ]]; then
  if [[ -t 0 ]]; then
    read -r -p "Retirer Fable du choix des modèles dans TOUS tes Claude Code (recommandé) ? [O/n] " reponse || true
    reponse="${reponse:-o}"
  else
    reponse="n"
  fi
fi
case "$reponse" in
  [nN]*)
    echo "Fable reste disponible ailleurs (Jarvis, lui, ne l'utilise jamais)." ;;
  *)
    if command -v python3 >/dev/null 2>&1; then
      python3 - "$HOME/.claude/settings.json" <<'PY'
import json, os, shutil, sys
p = sys.argv[1]
os.makedirs(os.path.dirname(p), exist_ok=True)
data = {}
existait = os.path.exists(p)
if existait:
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        print("! ~/.claude/settings.json illisible : je n'y touche pas.")
        sys.exit(0)
    if not os.path.exists(p + ".avant-jarvis"):
        shutil.copy2(p, p + ".avant-jarvis")
if not isinstance(data, dict):
    print("! ~/.claude/settings.json a un format inattendu : je n'y touche pas.")
    sys.exit(0)
data["availableModels"] = ["opus", "sonnet", "haiku"]
with open(p, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)
    f.write("\n")
print("✓ Fable retiré du sélecteur de modèles"
      + (" (ancienne version : ~/.claude/settings.json.avant-jarvis)" if existait else ""))
PY
    else
      jaune "! python3 absent : ajoute toi-même \"availableModels\": [\"opus\", \"sonnet\", \"haiku\"] dans ~/.claude/settings.json"
    fi
    ;;
esac

# ── 7. La suite ──────────────────────────────────────────────
echo
vert "Installation terminée ! La suite (détaillée dans README.md) :"
if ! grep -qE '^TELEGRAM_BOT_TOKEN=.+' config.env; then
  echo "  0. Crée ton bot avec @BotFather (/newbot) sur Telegram, puis relance ./install.sh pour coller le token."
fi
cat <<'EOF'
  1. jarvis start   puis   jarvis attach   : accepte les questions du premier démarrage,
     puis quitte la console avec Ctrl+B puis D (Jarvis continue de tourner).
  2. Envoie un message à ton bot sur Telegram : il te répond avec un code.
  3. jarvis appairer <code>   : seul ton compte pourra lui parler.
  4. jarvis importer   puis   jarvis restart   : il récupère la mémoire de tes sessions.
  5. Ouvre le dossier « cerveau » dans Obsidian (Ouvrir un dossier comme coffre).
EOF
