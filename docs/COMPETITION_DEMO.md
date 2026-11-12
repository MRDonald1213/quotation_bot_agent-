# Competition Demo Operations

Public judge URL: <https://pacifism-sister-camcorder.ngrok-free.dev/>

Health check: <https://pacifism-sister-camcorder.ngrok-free.dev/health>

Public code and submission archive: <https://pacifism-sister-camcorder.ngrok-free.dev/static/source.zip>

Public video: <https://pacifism-sister-camcorder.ngrok-free.dev/static/demo.mp4>

The public judge demo runs against `data/freight_demo_ui.db` and its synthetic supplier CSV. The LaunchAgents force that database, disable Gmail polling and sending, turn on public demo mode, and keep the app bound to `127.0.0.1:8766`. They never point at `data/freight.db` or port 8765.

## Configure and start

Set `REVIEWER_USERNAME`, `REVIEWER_PASSWORD`, `NGROK_AUTHTOKEN`, and `NGROK_DOMAIN` in the local, gitignored `.env`. The configured domain is `pacifism-sister-camcorder.ngrok-free.dev`. The public demo mode rejects the legacy `admin / 1234` login, disables live Gmail status/sync/OAuth, and exposes only synthetic message summaries from the dedicated demo DB. Local admin behavior outside public demo mode stays available. Never put reviewer credentials or the ngrok auth token in the repository or a public slide.

Install ngrok for macOS from its official download page, then run:

```bash
python3 scripts/install_competition_launch_agents.py
```

The installer creates two `KeepAlive` and `RunAtLoad` user LaunchAgents, sets `OLLAMA_KEEP_ALIVE=-1`, starts the demo service, checks `/health`, and then starts the tunnel. The tunnel uses ngrok's current `--url https://<domain>` option with the configured domain and forwards to port 8766. The old `--domain` spelling is not accepted by the installed current CLI.

The LaunchAgents can be inspected or unloaded with:

```bash
launchctl print gui/$(id -u)/com.freightagent.competition-demo-server
launchctl print gui/$(id -u)/com.freightagent.competition-demo-ngrok
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/com.freightagent.competition-demo-ngrok.plist
launchctl bootout gui/$(id -u) ~/Library/LaunchAgents/com.freightagent.competition-demo-server.plist
```

The machine must stay powered on and the user must remain logged in for LaunchAgents and the tunnel to stay up. To keep the Mac awake during judging, run `caffeinate -s` in a terminal; the optional persistent power setting is `sudo pmset -c sleep 0` and must be run manually by the owner. No `sudo` command is run by the installer.

## Operational boundary

The public reviewer can read the seeded synthetic workspace and mailbox, compare quotations, and use the local Ollama assistant. Admin-only data changes, imports, live mailbox operations, and email sends are disabled for reviewer sessions; live Gmail access is disabled for all sessions in public demo mode. The public inbox endpoint only returns rows tagged with `DEMO-` from `freight_demo_ui.db`, and returns no email addresses, message bodies, or local file paths.

UptimeRobot can monitor `https://pacifism-sister-camcorder.ngrok-free.dev/health`. Configure that monitor in the owner's UptimeRobot account; this repository does not create or manage external accounts.

For evaluator-facing access instructions and local setup, see [JUDGE_SUBMISSION.md](JUDGE_SUBMISSION.md).
