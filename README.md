# AutoTiktok-Claude

A Claude Code setup that turns a Linux PC into a short-video studio assistant ("Jarvis") that you
drive from a single Telegram chat. It plans and queues your tasks, delegates them to specialised
sub-agents, runs heavy jobs (renders, transcriptions) one at a time, keeps an Obsidian "second
brain" up to date, naps when idle to save tokens, and can operate real phones (Android over adb,
iPhone over WebDriverAgent) at human pace for stats, account warm-up and publishing.

This repository is the **system only**: rules, agents, scripts and empty templates. It ships with
no art direction, no recipes, no scripts and no account data. You plug in your own.

> **Warning.** Automating a social media app can break its terms of service and get accounts
> restricted or banned. Read the [Warnings](#warnings) section before using the phone tools.

## What is inside

| Path | Purpose |
| --- | --- |
| `CLAUDE.md` | Template of the conductor's rules: queue, one heavy task at a time, journal, prudence, N1/N2/N3 levels, second brain, phones = human behaviour. Fill the `<...>` placeholders. |
| `.claude/agents/` | 6 sub-agents: `trieur` (sorter, Haiku), `scenariste` (scriptwriter, Opus), `verificateur` (fact-checker), `monteur` (editor N1/N2), `monteur-expert` (editor N3, Opus), `archiviste` (turns past sessions into recipes). |
| `.claude/settings.json` | Sonnet by default, medium effort, `sudo` and `rm -rf` denied, busy/idle hooks for naps. |
| `bin/jarvis` | Control command: `start`, `stop`, `restart`, `attach`, `status`, `sieste`, `importer`, `appairer`, `sauvegarder`. |
| `bin/jarvis-boucle` | Runs Claude Code with the Telegram channel in auto mode and restarts it if it stops. |
| `bin/jarvis-hook` | Hook that records busy/idle state (used by the nap system). |
| `bin/lourd` | Queue for heavy commands: `bin/lourd ffmpeg …` waits its turn and runs at low priority. |
| `bin/importer-sessions` | Imports the memory and condensed history of your existing Claude Code sessions (secrets masked). |
| `systemd/` | Autostart + nap check every 5 minutes (user units). |
| `install.sh` | One-shot installer (checks prerequisites, creates `config.env`, installs the Telegram plugin, git history, systemd units). |
| `outils/tel/humain.py` | Human-paced phone control for Android (adb) and iPhone (WDA): open an app by its icon, scroll the feed, switch account, type key by key, close; stops on captchas. |
| `outils/iphone/` | `lancer_wda.sh` (start WebDriverAgent over USB), `wda.py` (tiny WDA client), `deverrouiller.py` (passcode from a secret file). |
| `outils/localsend_envoi.py` | Send a file to a phone on your LAN with the LocalSend v2 protocol (stdlib only, optional client certificate for iOS). |
| `outils/tiktok/clip_server.py` | ⚠️ Last-resort helper to put a whole text in an Android clipboard. **Not human behaviour**: pasting full captions looks like a bot to TikTok and can trigger captchas. Prefer typing key by key; use only if typing fails. |
| `prompts/telephones.md` | The brief to give every phone sub-agent. |
| `cerveau/` | Empty Obsidian vault: home, queue, journal, templates, generic methods (account warm-up, reading stats). |

## Prerequisites

- Linux with systemd (or cron), `tmux`, `flock` (util-linux), `git`, `python3`, `curl`.
- **Claude Code** (2.1.80 minimum for Telegram), logged in to a Claude plan.
- **Bun** (required by the official Telegram plugin): `curl -fsSL https://bun.sh/install | bash`.
- **Telegram plugin** for Claude Code: `telegram@claude-plugins-official` (installed by `install.sh`),
  plus a bot created with @BotFather.
- **ffmpeg** for editing; **faster-whisper** (CPU is fine) if you want voice notes transcribed.
- Android control: **adb** (`android-tools` / `adb` package), USB debugging enabled on the phone,
  Python **Pillow** (used by `humain.py` to check that swipes register). Optional: `scrcpy`.
- iPhone control: **pymobiledevice3** (e.g. in a venv: `python3 -m venv ~/.local/share/pmd3-venv &&
  ~/.local/share/pmd3-venv/bin/pip install pymobiledevice3`) and **WebDriverAgent** installed on the
  phone (see below).
- Optional: Obsidian to read and edit the `cerveau/` vault.

### Third-party skills (not included, install them yourself)

Skills that carry someone else's licence or someone's personal style are not shipped. Install what
you want under `.claude/skills/`, for example:

- `studio-script` from Melvynx/video-agent-skills (short-form scriptwriting).
- Any other skill you use for hooks, sound design or video rendering.

## Install

```bash
git clone <this repo> AutoTiktok-Claude
cd AutoTiktok-Claude
./install.sh            # asks for your Telegram bot token, stored in config.env (chmod 600)
jarvis start && jarvis attach   # accept the first-run questions, then Ctrl+B, D
```

Then send any message to your bot: it replies with a pairing code. Run `jarvis appairer <code>` so
that only your Telegram account can talk to it. Open `cerveau/` in Obsidian as a vault.

Optional: `jarvis importer` then `jarvis restart`, and say "import my sessions" on Telegram:
the `archiviste` agent writes one recipe per video format from your past Claude Code sessions.

## Plug in your own recipes and art direction

1. Fill the placeholders in `CLAUDE.md` (your name, language, accounts, daily goal).
2. Create one sheet per account in `cerveau/comptes/` (template `cerveau/modeles/compte.md`).
3. Write one recipe per format in `cerveau/recettes/<format>.md` (template
   `cerveau/modeles/recette.md`): steps, level of each shot (N1/N2/N3), commands, voice, fonts,
   colours, music, pacing, pitfalls. List it in `CLAUDE.md` ("Video recipes").
4. Optionally add a style guide (e.g. `cerveau/style.md`) for the `scenariste` agent.
5. Fill `cerveau/outils.md` with your own tools (TTS, subtitles, lipsync…).

`.gitignore` keeps `cerveau/recettes/*` (except the README and index), `medias/`, `config.env` and
secrets out of git, so a public fork does not leak your know-how.

## Phones

Secrets (Android unlock script, iPhone passcode) live in `SECRETS_DIR`
(default `~/.local/share/autotiktok-secrets`, chmod 700), never in the repo or the vault.
Set `ANDROID_SERIAL`, `PMD3` and `WDA_BUNDLE` in `config.env`.

### Android (adb)

Enable USB debugging, plug the phone in, check `adb devices`, then for example:

```bash
python3 outils/tel/humain.py --tel android ouvrir-tiktok
python3 outils/tel/humain.py --tel android scroll 20
python3 outils/tel/humain.py --tel android fermer
```

Coordinates were measured on a 720×1560 screen with gesture navigation: adapt them to your model.
If the phone is locked, `humain.py` runs `SECRETS_DIR/android_deverrouillage.sh` (your own script
that draws your pattern or types your PIN with `adb shell input`).

### iPhone (WebDriverAgent over USB + pymobiledevice3)

The provided method was tested on an **iPhone 8 running iOS 16**: it should work on iOS 16 and
earlier devices such as the iPhone 8 or iPhone X.

1. Enable Developer Mode on the iPhone.
2. Install Appium's WebDriverAgent runner on the phone, signed with your Apple ID (a free Apple ID
   gives a 7-day certificate, so re-sign it every week with your sideloading tool).
3. Put the runner's bundle id in `WDA_BUNDLE` (e.g. `com.facebook.WebDriverAgentRunner.xctrunner.<TEAMID>`).
4. With the iPhone unlocked: `outils/iphone/lancer_wda.sh` → WDA answers on `http://127.0.0.1:8100`.
5. Use `humain.py --tel iphone …` or `outils/iphone/wda.py` (coordinates in points).

Notes: WDA can freeze when TikTok is in front; `wda.py` creates its session without waiting for
idle and pins the active app detection to SpringBoard, which fixes it. Element lookups therefore
only work on the home screen; inside apps everything is done by coordinates.

**Newer iPhones (iOS 17+)** have options that may be more convenient. They are listed as leads to
explore; they were not verified with this repo:

- **iCTRL**: its runner requires iOS 17 or later (that is why it was not usable on an iPhone 8).
- **pymobiledevice3's iOS 17+ developer tunnel** (`pymobiledevice3 remote tunneld` /
  `remote start-tunnel`), which iOS 17+ needs for developer services and which can also work over
  Wi-Fi. `lancer_wda.sh` would need adapting to go through the tunnel.

### Sending files to a phone

`python3 outils/localsend_envoi.py <file> [ip] [--nom <part of device name>]` (LocalSend app on the
phone, accept the transfer). LocalSend on iOS requires a client certificate: create one as described
at the top of the script.

## Warnings

- **Terms of service.** TikTok and other platforms forbid or restrict automated use. Using these
  tools may violate their terms. You are responsible for how you use them.
- **Bot detection.** Platforms detect automation (captchas, shadow restrictions, bans). The tools
  try to behave like a person and stop at the first captcha, but there is no guarantee.
- **Only your own accounts.** Never operate accounts you do not own or are not authorised to use.
  No spam, no fake engagement, no impersonation.
- **Security.** Jarvis runs Claude Code in auto mode; keep only video work in the studio folder.
  Keep your bot token secret and pair only your own Telegram account.
- **At your own risk.** The software is provided "as is", without warranty (see `LICENSE`).

## Licence

MIT, see `LICENSE`.

---

## En français (résumé)

**AutoTiktok-Claude** est un assistant vidéo (« Jarvis ») qui tourne sur un PC Linux avec Claude
Code et que l'on pilote depuis un seul chat Telegram. Il note les tâches, les confie à des
sous-agents (trieur, scénariste, vérificateur, monteur, monteur expert, archiviste), lance les
traitements lourds un par un (`bin/lourd`), tient un second cerveau Obsidian (`cerveau/`), fait la
sieste pour économiser les tokens, et peut piloter de vrais téléphones (Android via adb, iPhone via
WebDriverAgent) à vitesse humaine.

Ce dépôt ne contient que le **système** : aucune direction artistique, aucune recette, aucun compte.

- **Installation** : `./install.sh`, puis `jarvis start`, `jarvis attach`, et `jarvis appairer <code>`.
- **Vos recettes** : une note par format dans `cerveau/recettes/` (modèle `cerveau/modeles/recette.md`),
  à lister dans `CLAUDE.md`. Elles restent hors de git grâce au `.gitignore`.
- **iPhone** : la méthode fournie (WebDriverAgent en USB + pymobiledevice3) a été testée sur iPhone 8
  en iOS 16. Pour iOS 17+, pistes à explorer : iCTRL (runner iOS 17 minimum) et le tunnel développeur
  de pymobiledevice3 (Wi-Fi possible).
- **Avertissements** : respectez les conditions d'utilisation de TikTok, la détection de robots est
  réelle (captcha → on s'arrête), n'utilisez que vos propres comptes, à vos risques et périls.
