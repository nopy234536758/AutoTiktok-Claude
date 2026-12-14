# Jarvis dashboard

A small private web dashboard for the studio, meant for your phone (add it to the home screen) and for Jarvis's
agents. Python 3 standard library only, plain HTML/CSS/JS, no dependencies, no CDN. It ships empty: no data,
no accounts, no channels.

Tabs (the interface text is in French; identifiers and API field names are French too):
- **Argent** (Money): revenue per day / week / month / year / total, per channel, with charts. Rows come from
  `data/revenus.csv`, filled by Jarvis. Channels appear on their own as soon as they have a row.
- **Créer** (Create): order a video (channel, original script or remake of a reference, voice, music, model, effort,
  duration...). The order is stored and a line is added to Jarvis's to-do.
- **To-do**: you add lines; Jarvis moves them through `a_faire` → `en_cours` → `termine` with the token.
  A separate "À toi" list holds the things only you can do (you tick them yourself).
- **En cours** (In progress): one card per video, step by step, with the agent on it and the estimated delivery time.
- **Revue** (Review): watch a delivered video, tap the frame (or draw a zone or a sketch) to pin a timed sticky note,
  then "Envoyer mes retours" (send feedback). Scripts can be reviewed the same way by highlighting a passage.

## Setup

```bash
cd dashboard
cp env.example env && chmod 600 env
python3 -c "import secrets;print(secrets.token_urlsafe(32))"   # paste it as TOKEN= in env
nano env                                                         # HOST, PORT, optional CHANNELS / VOICES / MUSIC
set -a; . ./env; set +a; python3 -I server.py                    # http://127.0.0.1:8765/
```

`data/` is created and filled on first use; it is ignored by git, like `env` and the `media*` folders.

Optional systemd user unit (expects the folder at `~/jarvis-dashboard`, edit the paths otherwise):

```bash
mkdir -p ~/.config/systemd/user && cp jarvis-dashboard.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now jarvis-dashboard
loginctl enable-linger "$USER"        # start without an open session
journalctl --user -u jarvis-dashboard -f
```

**Security.** Bind to `127.0.0.1` or to a private VPN address of the machine (for example a WireGuard or Tailscale
interface) and reach it from your phone through that VPN. Never expose it to the public internet: page actions
(adding to-do lines, feedback, orders) need no token, only a same-origin check. Token-protected writes are refused
while `TOKEN` is empty. The browser microphone needs HTTPS (or localhost); over plain http, use the keyboard's
dictation or upload a voice memo instead.

## How Jarvis and agents push updates

Agents use the two CLIs, with `DASH_URL` (default `http://127.0.0.1:8765`) and `DASH_TOKEN` (the server's TOKEN)
in their environment:

```bash
export DASH_URL=http://127.0.0.1:8765 DASH_TOKEN=...
./todo_cli.sh list                                    # to-do
./todo_cli.sh status 12 en_cours "started"
./todo_cli.sh avance-debut "My video" "Channel A" 18:30 "Script" "Voice" "Edit" "Feedback"
./todo_cli.sh avance "My video" "Edit" "en cours" monteur
./todo_cli.sh revenus-add 2000-01-31 "Channel A" 1.23
./todo_cli.sh video-put renders/my_video_v1.mp4 "My video" v1
./revue_cli.sh add renders/my_video_v1.mp4 "My video v1"   # put it in the Review tab
./revue_cli.sh envoyees                               # feedback sent since the last call (empty if none)
./todo_monitor.sh "$DASH_URL"                         # prints NOUVELLE_TODO / NOUVEL_AVIS lines as they arrive
```

`./todo_cli.sh help` and `./revue_cli.sh help` list every command. `avancement.sh` wraps `todo_cli.py` with a lock
so parallel agents don't overwrite each other; it reads `DASH_URL` / `DASH_TOKEN` from the environment or from
`~/.config/jarvis-dashboard/client.env` (`chmod 600`, lines `DASH_URL=...` and `DASH_TOKEN=...`).

## Configuration (env)

| Variable | Default | Role |
| --- | --- | --- |
| `HOST`, `PORT` | `127.0.0.1`, `8765` | listen address |
| `TOKEN` | empty | write token (`X-Token` header) |
| `DATA_DIR` | `./data` | JSON / CSV data |
| `CHANNELS`, `VOICES`, `MUSIC` | empty | comma-separated lists for the Create tab (empty `CHANNELS` = free text field) |
| `ALIASES` | empty | `long=short,...` words treated as equal when matching feedback to In progress cards |
| `CURRENCY` | `EUR` | symbol or code shown after amounts |
| `FUSEAU` | `UTC` | time zone used for "today" |
| `MEDIA_DIR`, `MEDIA_VUES_DIR`, `MEDIA_REVUE_DIR` | `./media`, `./media_vues`, `./media_revue` | delivered, retired and review videos (files are moved, never deleted) |
| `RETRAIT_HEURES`, `MAX_VIDEOS`, `MAX_VIDEO_BYTES`, `MIN_FREE_BYTES` | 24, 40, 300 MB, 3 GB | delivered video limits |

## Main API routes

Writes marked "token" need `X-Token: $TOKEN`. JSON in and out, files written atomically.

| Route | Role |
| --- | --- |
| `GET /api/config` | channels, voices, music, currency |
| `GET /api/revenus`, `POST /api/revenus` (token) | revenue rows `{date, chaine, eur, montant_origine, devise, precision}` |
| `GET /api/encours`, `PUT /api/encours` (token) | In progress cards |
| `GET/POST /api/todo`, `PATCH /api/todo/<id>` (token), `GET /api/todo/events?since=N` | to-do |
| `GET/POST /api/commandes`, `PATCH /api/commandes/<id>` (token) | video orders from the Create tab |
| `POST /api/videos?nom=x.mp4&video=…&version=v1` (token), `GET /api/videos` | delivered videos |
| `GET/POST /api/reviews`, `GET /api/reviews/events` | feedback on delivered videos |
| `GET /api/revues`, `POST /api/revues?nom=x.mp4&titre=…` (token), `GET /api/revues/events` | video reviews and sticky notes |
| `GET /api/scripts`, `POST /api/scripts` (token), `GET /api/scripts/events` | script reviews |
| `GET /api/version`, `GET /api/sante` | change fingerprints (the page polls every 5 s), health |

## Tests

`python3 -I tests/test_api.py` starts its own server on a free port with synthetic data and checks every route
(last line `TOUT EST BON`).
