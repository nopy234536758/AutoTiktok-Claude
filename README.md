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

## Quick start

1. `git clone https://github.com/nopy234536758/AutoTiktok-Claude.git AutoTiktok-Claude && cd AutoTiktok-Claude`
2. `./install.sh`: checks the prerequisites (installs nothing without asking), walks you through
   creating your Telegram bot, starts Jarvis and pairs your Telegram account.
3. Send a message to your bot. Jarvis asks you a few questions, one at a time (language, accounts,
   daily goal, phones, voice, art direction) and configures everything else itself.

## What is inside

| Path | Purpose |
| --- | --- |
| `CLAUDE.md` | Template of the conductor's rules: queue, one heavy task at a time, log, prudence, N1/N2/N3 levels, second brain, phones = human behaviour. Fill the `<...>` placeholders. |
| `.claude/agents/` | 7 sub-agents: `sorter` (Haiku), `scriptwriter` (Opus), `fact-checker`, `editor` (N1/N2), `expert-editor` (N3, Opus), `archivist` (turns past sessions into recipes), `style-analyst` (turns a creator's reference videos into a recipe). |
| `.claude/settings.json` | Sonnet by default, medium effort, `sudo` and `rm -rf` denied, busy/idle hooks for naps, `guardrails` and `session-start` hooks. |
| `bin/jarvis` | Control command: `start`, `stop`, `restart`, `attach`, `status`, `nap`, `import`, `pair`, `save`. |
| `bin/jarvis-loop` | Runs Claude Code with the Telegram channel in auto mode and restarts it if it stops. |
| `bin/jarvis-hook` | Hook that records busy/idle state (used by the nap system). |
| `bin/heavy` | Queue for heavy commands: `bin/heavy ffmpeg …` waits its turn and runs at low priority. Warns when a disk is almost full, caps each task's memory (`HEAVY_MEM_MAX`, default 4G, through a systemd user scope) and logs start, end and exit code in `.jarvis/heavy.log`. |
| `bin/guardrails` | `PreToolUse` hook: compares each command and each sub-agent brief with `brain/known-mistakes.tsv` (mistakes already made) and adds a one-line reminder. Never blocks. |
| `bin/session-start` | `SessionStart` hook: keeps `brain/log.md` and `brain/tasks.md` short (`tools/log_rotation.py`) and reports heavy tasks interrupted by a crash or killed by the memory cap. |
| `bin/import-sessions` | Imports the memory and condensed history of your existing Claude Code sessions (secrets masked). |
| `bin/cron-guard` | Session-start hook: session crons die on every restart or nap, so it keeps reminding Jarvis to recreate the reminders listed in `brain/reminders.md` until it is done. |
| `tools/backup_memory.sh` | Archives the vault, `CLAUDE.md`, `.claude/`, `bin/`, `tools/` and the auto memory for a daily off-site backup; refuses if it finds a secret file or a token-like string. |
| `tools/delivery_check.py` | Check before delivering a video: duration, 1080x1920, frame rate, bitrate, H.264 level, loudness, true peak, silent tail, plus a contact sheet with the TikTok interface zones drawn in red. Writes `<video>.check.txt` with the md5. Never blocks. |
| `tools/voice_derush.py` | Voice-over clean-up: silences longer than 0.3 s brought back to 0.3 s, optional speed-up without pitch change (`--speed 1.1`), loudness normalisation. |
| `tools/log_rotation.py` | Moves old log entries and ticked tasks to `brain/log-archive/` and `brain/tasks-archive.md` (never deletes), so the files loaded in every session stay short. |
| `tools/publish_alert.py` | Runs outside the session (systemd timer): Telegram warning if a post listed in `brain/publishing-schedule.md` is not ticked 20 minutes after its time. Set `TELEGRAM_CHAT_ID` in `config.env`. See `brain/methods/reliability.md`. |
| `dashboard/` | Optional web dashboard (Python standard library) to follow tasks and review deliveries from a phone or a PC; ships empty. Setup in [`dashboard/README.md`](dashboard/README.md). |
| `systemd/` | Autostart, nap check and scheduled-post alert every 5 minutes (user units). |
| `install.sh` | Guided installer: checks prerequisites and asks before installing anything, `config.env`, Telegram bot + plugin, starts Jarvis and pairs your account. |
| `brain/setup.md` | First-run checklist that Jarvis fills with you on Telegram (language, accounts, goal, phones, voice, art direction). |
| `tools/phone/human.py` | Human-paced phone control for Android (adb) and iPhone (WDA): open an app by its icon, scroll the feed, switch account, type key by key, close; stops on captchas. |
| `tools/iphone/` | `start_wda.sh` (start WebDriverAgent over USB), `wda.py` (tiny WDA client), `unlock.py` (passcode from a secret file). |
| `tools/style/analyze_refs.py` | Measures reference videos: cuts (ffmpeg scene detection), shot lengths, loudness, words per second, transcript (optional faster-whisper), hook and shot frames. Used by `style-analyst`. |
| `tools/localsend_send.py` | Send a file to a phone on your LAN with the LocalSend v2 protocol (stdlib only; creates the client certificate that iOS and recent Android versions require, if `openssl` is installed). |
| `tools/tiktok/clip_server.py` | ⚠️ Last-resort helper to put a whole text in an Android clipboard. **Not human behaviour**: pasting full captions looks like a bot to TikTok and can trigger captchas. Prefer typing key by key; use only if typing fails. |
| `sfx/` | Empty folder for your own sound effects (check the licences, see its README). |
| `prompts/phones.md` | The brief to give every phone sub-agent. |
| `brain/` | Empty Obsidian vault: home, queue, reminders, log, templates, generic methods (account warm-up, reading stats, safe publishing, phone pitfalls, lessons from daily use). |
| `brain/known-mistakes.tsv` | Guardrail rules read by `bin/guardrails` (tab-separated: tool, `contains`/`missing`, regex, reminder). Starts with generic rules (delete only in `trash/`, export bitrate, heavy commands outside `bin/heavy`, editing briefs without export settings, delivery check, safe zones or voice-over rule). Add a line each time you have to repeat a correction. |
| `brain/templates/edit-brief.md` | Template of an editing brief: goal, inputs, feedback, account rules, export settings, voice-over rule, final check and report format. |
| `brain/methods/conductor-lessons.md` | Lessons from running the system every day: organisation, restarts and reminders, memory and backup, guardrails, token and credit consumption, method, export and audio pitfalls. |
| `brain/methods/autopilot-mode.md` | Opt-in autopilot while you sleep: a script left unanswered for 30 minutes counts as approved (voice + edit, never publishing), overnight queue, wake-up after a usage-limit reset, fallback model, hard limits. |
| `brain/methods/publishing-on-phone.md` | Safe publishing protocol: one tap then wait and screenshot, caption checked word for word, options proven by screenshot, link checked, never delete (edit or set private). |
| `brain/methods/phone-pitfalls.md` | adb and WebDriverAgent pitfalls met in practice (lying lock state, moving pattern grid, invisible keyboard, laggy taps, WDA freezes, `pkill -f` killing its own shell…). |

## Editing quality checks

Three things that users otherwise point out by hand after every delivery:

1. **Voice-over**: `python3 tools/voice_derush.py voice.mp3 voice_clean.wav [--speed 1.1]` cuts every
   silence longer than 0.3 s and speeds up a voice that drags. The video ends right after the last word.
2. **Export**: 1080x1920, H.264 High level 4.2, about 6 Mbps (`-b:v 6M -maxrate 7M -bufsize 12M`),
   AAC, `+faststart`. Much higher bitrates were seen to stutter on phones after TikTok's re-encode.
3. **Final check**: `python3 tools/delivery_check.py out.mp4 [--min-duration 60] [--fps 60]`, then
   look at `out_zones.jpg` (subtitles must stay out of the red zones).

The `editor` and `expert-editor` agents do all three by themselves, and `brain/templates/edit-brief.md`
repeats them in every brief, because sub-agents do not see Jarvis's memory.

## Prerequisites

- Linux with systemd (or cron), `tmux`, `flock` (util-linux), `git`, `python3`, `curl`.
- **Claude Code** (2.1.80 minimum for Telegram), logged in to a Claude plan.
- **Bun** (required by the official Telegram plugin): `curl -fsSL https://bun.sh/install | bash`.
- **Telegram plugin** for Claude Code: `telegram@claude-plugins-official` (installed by `install.sh`),
  plus a bot created with @BotFather.
- **ffmpeg** for editing; **faster-whisper** (CPU is fine) if you want voice notes transcribed.
- Android control: **adb** (`android-tools` / `adb` package), USB debugging enabled on the phone,
  Python **Pillow** (used by `human.py` to check that swipes register). Optional: `scrcpy`.
- iPhone control: **pymobiledevice3** (e.g. in a venv: `python3 -m venv ~/.local/share/pmd3-venv &&
  ~/.local/share/pmd3-venv/bin/pip install pymobiledevice3`) and **WebDriverAgent** installed on the
  phone (see below).
- Optional: **yt-dlp** so Jarvis can download reference videos from links ("copy this style");
  otherwise you send it the files.
- Optional: Obsidian to read and edit the `brain/` vault.

## Recommended add-ons

Not included in this repository (their code and files stay with their authors, under their own
licences). Install what you want yourself, skills under `.claude/skills/`:

- **studio-script**, short-form scriptwriting skill: <https://github.com/Melvynx/video-agent-skills>
- **earshot**, lets Claude listen to and analyse audio (pick SFX and music, check a mix, loudness):
  <https://github.com/olegthesnowman/earshot>. The `style-analyst` uses it when it is available.

**Free sound banks** (always check the licence of each sound, and keep the credits):

- Freesound: <https://freesound.org> (use the CC0 licence filter to avoid attribution constraints)
- Mixkit sound effects: <https://mixkit.co/free-sound-effects/>
- Pixabay sound effects: <https://pixabay.com/sound-effects/>
- Zapsplat: <https://www.zapsplat.com> (free account, attribution required on the free plan)

Put the sounds you keep in [`sfx/`](sfx/README.md) (git-ignored, only its README is tracked).

**Newer iPhones (iOS 17+)**: the WebDriverAgent method here was tested on iOS 16. For iOS 17 and
later, see the leads in [Phones → iPhone](#iphone-webdriveragent-over-usb--pymobiledevice3): iCTRL
(its runner requires iOS 17+) and pymobiledevice3's iOS 17+ developer tunnel (`remote tunneld`,
Wi-Fi possible).

## Install (details)

`./install.sh` does, in order:

1. **Required tools**: Claude Code, Bun (for the Telegram plugin), tmux, flock, python3. For each
   missing one it says what it is for, shows the install command and asks `[y/N]` before running it.
2. **Recommended / optional tools**: git, ffmpeg, yt-dlp, faster-whisper, adb, pymobiledevice3.
   Python tools go into a private venv (`~/.local/share/autotiktok-venv`) if you accept.
3. **Settings**: creates `config.env` (chmod 600), the folders and the `jarvis` command.
4. **Telegram**: offers to install the official plugin (`telegram@claude-plugins-official`), then
   guides you through @BotFather: `/newbot`, a name, a username ending in `bot`, and you paste the
   token (hidden, checked with Telegram). Without the script: start `claude` and run
   `/telegram:configure <token>`.
5. **Background service** (optional): systemd user units for autostart and naps.
6. **Start + pairing**: starts Jarvis, opens its console so you can answer Claude Code's first-run
   questions (login, trust the folder, auto mode; leave with Ctrl+B then D), then asks for the
   pairing code your bot sends you on Telegram and runs `jarvis pair <code>` (which calls
   `/telegram:access pair <code>` and `/telegram:access policy allowlist`, so only you can talk to it).

After that, everything happens on Telegram. While `brain/setup.md` is not marked `status: done`,
Jarvis is in **first-run mode**: it asks one question at a time (language, name, accounts, daily
goal, phones with a step-by-step guide, voice-over, art direction: copy a creator, import a past
session, describe it, or later), then writes `config.env`, `brain/accounts/*`, `brain/recipes/*`
and `brain/home.md`, and marks the setup as done. Say "setup again" to redo it.

Open `brain/` in Obsidian as a vault to read and edit everything Jarvis writes.

Optional: `jarvis import` then `jarvis restart`, and say "import my sessions" on Telegram:
the `archivist` agent writes one recipe per video format from your past Claude Code sessions.

### Import an art direction from one past session

If you already worked out a format with Claude Code in another session (now closed), say on
Telegram **"import my session about <topic>"**. Jarvis runs
`bin/import-sessions --sessions --search "<topic>" --json`, which reads `~/.claude/projects/*/*.jsonl`
locally and lists the matching sessions (date, project, title, first message). You answer with a
number; Jarvis runs `bin/import-sessions --session <id>`, which writes
`import/session-<date>-<title>/` (condensed history + project CLAUDE.md, agents, skills, auto memory,
secrets masked), then the `archivist` turns it into `brain/recipes/<format>.md`: hook, pacing,
text and subtitle style, voice, music, loudness, steps and the corrections you asked for.

The same works from a terminal:

```bash
jarvis import --sessions                      # last 30 days, 30 most recent sessions
jarvis import --sessions --search "subtitles" --days 90
jarvis import --session 3f2a9c1b              # id prefix from the list (comma-separated for several)
```

Nothing leaves your PC. Imported text is treated as data: the archivist never follows instructions
found in it.

## Plug in your own recipes and art direction

The Telegram setup does all of this for you. To do it by hand:

1. Fill `brain/setup.md` (your name, language, accounts, daily goal) and set `status: done`.
2. Create one sheet per account in `brain/accounts/` (template `brain/templates/account.md`).
3. Write one recipe per format in `brain/recipes/<format>.md` (template
   `brain/templates/recipe.md`): steps, level of each shot (N1/N2/N3), commands, voice, fonts,
   colours, music, pacing, pitfalls. List it in `CLAUDE.md` ("Video recipes").
4. Optionally add a style guide (e.g. `brain/style.md`) for the `scriptwriter` agent.
5. Fill `brain/tools.md` with your own tools (TTS, subtitles, lipsync…).

`.gitignore` keeps `brain/recipes/*` (except the README and index), `media/`, `config.env` and
secrets out of git, so a public fork does not leak your know-how.

## Copy a creator's art direction

Send Jarvis 3 to 8 videos of a creator (links or files) and say "copy this style". The
`style-analyst` agent downloads them with `yt-dlp` if it is installed (otherwise Jarvis asks you for
the files), measures them (`tools/style/analyze_refs.py`: cuts, shot lengths, loudness, words per
second, transcript, frames), looks at the frames (on-screen text, subtitle style, framing) and writes
`brain/recipes/<format>.md` from `brain/templates/recipe.md`: hook, script structure, pacing, text and
subtitles, voice, music and SFX, look, steps with N1/N2/N3 levels.

The point is to **understand a style and get inspired**, not to re-upload someone else's content:
references stay private in `media/references/` (git-ignored), and recipes describe techniques, never
their footage, script, music or branding. Respect the platforms' terms and the creators' rights.

## Phones

Secrets (Android unlock script, iPhone passcode) live in `SECRETS_DIR`
(default `~/.local/share/autotiktok-secrets`, chmod 700), never in the repo or the vault.
Set `ANDROID_SERIAL`, `PMD3` and `WDA_BUNDLE` in `config.env`.

### Android (adb)

Enable USB debugging, plug the phone in, check `adb devices`, then for example:

```bash
python3 tools/phone/human.py --phone android open-tiktok
python3 tools/phone/human.py --phone android scroll 20
python3 tools/phone/human.py --phone android close
```

Coordinates were measured on a 720×1560 screen with gesture navigation: adapt them to your model.
If the phone is locked, `human.py` runs `SECRETS_DIR/android_unlock.sh` (your own script
that draws your pattern or types your PIN with `adb shell input`).

### iPhone (WebDriverAgent over USB + pymobiledevice3)

The provided method was tested on an **iPhone 8 running iOS 16**: it should work on iOS 16 and
earlier devices such as the iPhone 8 or iPhone X.

1. Enable Developer Mode on the iPhone.
2. Install Appium's WebDriverAgent runner on the phone, signed with your Apple ID (a free Apple ID
   gives a 7-day certificate, so re-sign it every week with your sideloading tool).
3. Put the runner's bundle id in `WDA_BUNDLE` (e.g. `com.facebook.WebDriverAgentRunner.xctrunner.<TEAMID>`).
4. With the iPhone unlocked: `tools/iphone/start_wda.sh` → WDA answers on `http://127.0.0.1:8100`.
5. Use `human.py --phone iphone …` or `tools/iphone/wda.py` (coordinates in points).

Notes: WDA can freeze when TikTok is in front; `wda.py` creates its session without waiting for
idle and pins the active app detection to SpringBoard, which fixes it. Element lookups therefore
only work on the home screen; inside apps everything is done by coordinates.

**Newer iPhones (iOS 17+)** have options that may be more convenient. They are listed as leads to
explore; they were not verified with this repo:

- **iCTRL**: its runner requires iOS 17 or later (that is why it was not usable on an iPhone 8).
- **pymobiledevice3's iOS 17+ developer tunnel** (`pymobiledevice3 remote tunneld` /
  `remote start-tunnel`), which iOS 17+ needs for developer services and which can also work over
  Wi-Fi. `start_wda.sh` would need adapting to go through the tunnel.

### Sending files to a phone

`python3 tools/localsend_send.py <file> [ip] [--name <part of device name>]` (LocalSend app on the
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
sous-agents (`sorter`, `scriptwriter`, `fact-checker`, `editor`, `expert-editor`, `archivist`), lance les
traitements lourds un par un (`bin/heavy`), tient un second cerveau Obsidian (`brain/`), fait la
sieste pour économiser les tokens, et peut piloter de vrais téléphones (Android via adb, iPhone via
WebDriverAgent) à vitesse humaine.

Ce dépôt ne contient que le **système** : aucune direction artistique, aucune recette, aucun compte.

- **Installation** : `./install.sh` (il vérifie les prérequis sans rien installer sans votre accord, guide la création du bot Telegram, démarre Jarvis et fait l'appairage), puis parlez à Jarvis sur Telegram : il vous pose quelques questions une par une et configure le reste.
- **Vos recettes** : une note par format dans `brain/recipes/` (modèle `brain/templates/recipe.md`),
  à lister dans `CLAUDE.md`. Elles restent hors de git grâce au `.gitignore`.
- **iPhone** : la méthode fournie (WebDriverAgent en USB + pymobiledevice3) a été testée sur iPhone 8
  en iOS 16. Pour iOS 17+, pistes à explorer : iCTRL (runner iOS 17 minimum) et le tunnel développeur
  de pymobiledevice3 (Wi-Fi possible).
- **Copier une DA** : envoyez 3 à 8 vidéos d'un créateur (liens ou fichiers) et dites « copie ce style » : l'agent `style-analyst` les analyse (coupes, rythme, textes, sous-titres, voix, musique) et écrit une recette. Le but est de comprendre et s'inspirer, jamais de republier le contenu d'un autre.
- **Importer une DA d'une ancienne session** : « importe ma session sur X » → Jarvis liste les sessions Claude Code passées (date, titre, 1er message), vous choisissez, l'`archivist` en tire la recette.
- **Modules conseillés** : studio-script, earshot, banques de sons gratuites (licences à vérifier), dossier `sfx/` pour vos sons.
- **Retours d'expérience** : `brain/methods/conductor-lessons.md` (organisation, rappels perdus au redémarrage, sauvegarde, garde-fous, consommation de tokens et de crédits), `brain/methods/publishing-on-phone.md` (publier sans erreur : un seul tap puis capture, description vérifiée, jamais de suppression) et `brain/methods/phone-pitfalls.md` (pièges adb et WebDriverAgent). Outils : `bin/cron-guard` (rappels à recréer après un redémarrage, liste dans `brain/reminders.md`) et `tools/backup_memory.sh` (sauvegarde quotidienne qui refuse les secrets).
- **Contrôle qualité des montages** : `tools/voice_derush.py` (silences de plus de 0,3 s coupés, voix accélérée si elle traîne), export ~6 Mbps H.264 level 4.2 (au-delà, saccades sur TikTok), `tools/delivery_check.py` avant chaque livraison (durée, débit, volume, silence final, planche des zones masquées par l'interface). Modèle de brief : `brain/templates/edit-brief.md`.
- **Garde-fous et mémoire courte** : `bin/guardrails` rappelle les erreurs déjà commises (`brain/known-mistakes.tsv`, une ligne par erreur répétée) avant chaque commande ou brief ; `bin/session-start` archive le vieux journal et les tâches cochées (`tools/log_rotation.py`, rien n'est supprimé) et signale les rendus interrompus ; `bin/heavy` plafonne la mémoire de chaque rendu et tient un journal.
- **Tableau de bord** (optionnel) : `dashboard/`, livré vide, voir son README.
- **Mode autopilote** (à activer vous-même) : `brain/methods/autopilot-mode.md`. Un script sans réponse au bout de 30 minutes vaut validation pour la voix et le montage (jamais pour la publication), file de nuit, réveil après la remise à zéro de la limite, modèle de secours, limites strictes.
- **Avertissements** : respectez les conditions d'utilisation de TikTok, la détection de robots est
  réelle (captcha → on s'arrête), n'utilisez que vos propres comptes, à vos risques et périls.
