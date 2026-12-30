# Loomboard

**A self-hosted project board for small hardware teams: chat, tasks, parts, decisions and a shared wiring-diagram editor in one place, with Claude working inside it.**

English · [Türkçe](docs/README.tr.md) · [Deutsch](docs/README.de.md) · [Español](docs/README.es.md) · [Français](docs/README.fr.md)

![Chat, Claude and the shared diagram](docs/images/hero.png)

Built for projects where every conversation turns into a part to buy, a job to do or a wire to run: car electronics, engine swaps, home-built machines, small product teams. Two people can draw the same schematic at the same time, a chat message becomes a decision or a task with one click, and Claude answers when asked, files things on the board and draws diagrams.

> **A Claude API key is required.** Loomboard is built on Anthropic's Claude API and talks to nothing else. Without a valid key the app shows a lock screen instead of opening.

## Why this exists

I am rebuilding the electronics of a 1986 Mercedes W124 with a friend: a new body controller on CAN and an engine running rusEFI. Our decisions lived in a chat app, the parts in a spreadsheet, the wiring on paper, and none of them agreed with each other. Loomboard started as the one page where all of that stays together, and it grew from there. The example project in `examples/` is that car.

## Features

| | |
|---|---|
| **Chat** | Live messaging, photos, replies, reactions, pinned messages, clickable links, turn a message into a decision, task or note |
| **Claude** | "Let Claude answer" or `@claude`: streamed replies, saves records to the board, draws diagrams, reads photos, optional web search, monthly spending limits per person and in total |
| **Tasks** | Four-column board, drag and drop, priority, due date, checklists, assignee, notifications on assignment and on the due day |
| **Parts** | Status (to buy, ordered, in stock, fitted), supplier, part number, unit price, total cost, datasheet link, import from Excel / CSV / KiCad BOM, CSV export |
| **Decisions and notes** | Decisions with their reasons, links between records, notes on any record |
| **Diagrams** | Shared wiring diagrams: 40+ symbols, boxes and connectors with pins, auto-routed coloured wires, gauge and length, versions, a shared symbol library, PNG / SVG / PDF export |
| **Harness output** | Wire list (from/to), cut list, connector pinout, unused-pin check, parts list from the diagram |
| **Everything else** | Search across all projects (Ctrl+K), sub-projects, a history of who did what, installable on phones (PWA), push notifications, light and dark theme |
| **Languages** | English, Türkçe, Deutsch, Español, Français: each person picks their own; Claude replies in that language |

<table>
<tr>
<td width="50%"><img src="docs/images/wire-list.png" alt="Wire list and checks"><br><sub>Wire list, cut list and checks from the diagram</sub></td>
<td width="50%"><img src="docs/images/tasks.png" alt="Task board"><br><sub>Tasks: priority, checklists, drag and drop</sub></td>
</tr>
<tr>
<td><img src="docs/images/parts.png" alt="Parts list"><br><sub>Parts: status, price, total</sub></td>
<td><img src="docs/images/search.png" alt="Search"><br><sub>Ctrl+K: messages, tasks, parts, diagrams</sub></td>
</tr>
</table>

<p align="center">
<img src="docs/images/phone-chat.png" alt="Chat on a phone" width="240">
&nbsp;&nbsp;
<img src="docs/images/phone-drawing.png" alt="Diagram on a phone" width="240">
</p>

## Quick start

You need Docker with Compose, a domain name, a Google OAuth client and a [Claude API key](https://console.anthropic.com).

```sh
cp .env.example .env && chmod 600 .env     # fill in: domain, database password, Google, Claude
docker compose up -d --build
docker compose exec app python -m app.admin add-user YOU@EXAMPLE.COM "Your Name" --admin
```

Optional: load the example project (a 1986 Mercedes W124 body-electronics build) to look around:

```sh
docker compose exec -T app python -m app.admin import - --owner YOU@EXAMPLE.COM < examples/w124.json
```

- **Sign-in** is Google only (OpenID Connect) and only for e-mail addresses on the allow list, which the admin manages inside the app. In Google Cloud > APIs & Services > Credentials create an OAuth client (Web application) with the redirect URI `https://YOUR_DOMAIN/auth/google/callback`.
- **Certificate:** `TLS_MODE=local` gives a self-signed certificate (browser warning). For a real one set `TLS_MODE=cloudflare` and a `CLOUDFLARE_API_TOKEN` limited to DNS edit on your zone (Let's Encrypt over DNS-01, no open ports needed).
- **Claude:** `ANTHROPIC_API_KEY` is required. `CLAUDE_MODEL` picks the model; `CLAUDE_USER_USD` and `CLAUDE_TOTAL_USD` are the monthly limits in USD per person and in total.
- **Reminders** for tasks due today go out once a day after `REMINDER_HOUR` (default 9) in `TIMEZONE` (default UTC, e.g. `Europe/Berlin`).
- After changing `.env` run `docker compose up -d` (`restart` does not re-read it).

### Putting it on the internet

The recommended way is a Cloudflare Tunnel: no ports are opened on your router or firewall.

1. Cloudflare Zero Trust > Networks > Tunnels: create a tunnel and add a public hostname with the service `http://app:8000`.
2. Add `TUNNEL_TOKEN=...` and `COMPOSE_PROFILES=tunnel` to `.env`, then `docker compose up -d`.

### Phones and notifications

Android / Chrome: menu > "Add to Home screen". iPhone / iPad: Safari > Share > "Add to Home Screen". Notifications are switched on per device with the bell button in the bottom-left corner.

## Backups

The `backup` service dumps the database into `BACKUP_DIR` every night at 03:00, restores the dump into a scratch database and compares row counts; photos are archived next to it. Backups older than `BACKUP_DAYS` days are removed.

```sh
docker compose exec backup /backup.sh simdi          # back up now
# restore (overwrites current data)
docker compose stop app
docker compose exec -T db pg_restore -U pano -d pano --clean --if-exists < yedek/pano-DATE.dump
docker compose run --rm -T -v "$PWD/yedek:/y:ro" --entrypoint sh --user 0 app -c 'tar -xzf /y/dosyalar-DATE.tgz -C /veri'
docker compose start app
```

Backups live on the same disk as the server; copy the folder somewhere else regularly.

## Security

- No passwords: sign-in is Google only (OpenID Connect with `state`, `nonce`, PKCE, `email_verified`) plus an allow list.
- Session cookie is `__Host-`, HttpOnly, Secure, SameSite=Lax; the server stores only its hash.
- Every project endpoint checks membership; non-members cannot even learn that a project exists.
- Strict CSP, no user or model text is ever rendered as HTML, Origin check on every write and on the WebSocket.
- Per-address rate limits, request body limit, HSTS.
- Claude is called only from the server with the server's key; the key never reaches the browser.

Found a vulnerability? Please contact the repository owner privately before opening a public issue.

## Development

```sh
./test.sh              # unit tests plus a two-user browser test; never touches live data
OUT=dir ./test.sh      # also writes screenshots to dir
```

Tests never call the real Claude API (they talk to a fake one).

| Where | What |
|---|---|
| `server/app` | FastAPI: `auth` (Google, sessions), `api` (projects, chat, search), `board` (records, diagrams), `claude` (replies, tools, spending, key lock), `push` (notifications), `files` (photos), `live` (WebSocket), `ratelimit` (rate limits), `i18n` (languages), `admin` (command line: users, import) |
| `server/migrations` | SQL files, applied once, in order |
| `web` | Build-less JavaScript modules: `drawing.js` diagram editor, `drawing-store.js` per-item saving and conflicts, `routing.js` wire routing, `drawing-lists.js` harness output, `chat.js`, `records.js` (tasks, parts, decisions, notes), `i18n.js` + `web/locales/*.json` translations |
| `proxy` | Caddy (HTTPS) |
| `tools` | `backup.sh` nightly backup and restore check, `tour.sh` English UI walk-through that produces the README screenshots |
| `examples` | Sample project for the import command |

Stack: FastAPI + PostgreSQL, live updates over WebSocket, a frontend without a framework or build step. The app runs as a single process (live connections are kept in memory).

The project started in Turkish: URL routes, element ids and a few stored codes are still Turkish, because live data and installed apps depend on them. Everything else, including the source strings shown to users, is English.

### Adding a language

Copy `web/locales/tr.json` and `server/app/locales/tr.json` to your language code, translate the values, and add the code to `LANGS` in `web/js/i18n.js` and `server/app/i18n.py`.

Translations other than English and Turkish were not written by native speakers. If something reads wrong in your language, a fix to the dictionary file is very welcome.

## License

[GNU Affero General Public License v3.0](LICENSE). If you run a modified version for other people, you must offer them its source.

Copyright © 2026 Serhat Tunga Çalık
