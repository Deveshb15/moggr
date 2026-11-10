# hermes-desk deploy notes

Droplet: `hermes-desk` (id <droplet-id>), `<droplet-ip>`, blr1, size `c-4` (4 dedicated vCPU / 8 GB, $84/mo; `c-8` is not offered in blr1 for this account; resize if STT is slow). Tag `moggr`. SSH keys: `dev_new` (this Mac's `~/.ssh/id_ed25519`) and `Devesh Macbook`.

## Base (cloud-init.yaml)
- Users: `hermes` (runs Hermes + moggr), root via key only, password auth off.
- ufw: 22, 80, 443 only. Caddy from the official apt repo. 4 GB swap.

## Hermes
- Installed as `hermes` via the official installer (`--non-interactive --skip-browser --skip-computer-use`), v0.23.1.
- Service: `hermes gateway install` (systemd **user** unit `hermes-gateway`, linger enabled). Logs: `journalctl --user -u hermes-gateway` as `hermes`, or `~/.hermes/logs/agent.log`.
- Config overrides: `hermes/config.yaml.example`. API server on `127.0.0.1:8642` only, bearer key required.

## DNS
Cloudflare: A `hermes` → `<droplet-ip>`, DNS only (grey cloud). Caddy issues the cert automatically.

## Verified (2026-11-10)
- `/health` ok; unauthenticated `/v1/models` → 401.
- Chat turn served by `claude-haiku-5-5` (~16.7k prompt tokens/turn, mostly cacheable).
- Fallback: invalid primary model → `deepseek-flash` answered; primary restored.

## Voice v2 (2026-11-10)
- SOUL.md: Zoro can drive the desk screen (`deck_open`, `deck_focus`, `desk_weather`) and answers in one or two speakable sentences.
- moggr starts a fresh Hermes conversation after 30 min of quiet (`desk-<timestamp>`): the old single `desk` session had grown to 79 messages / ~26k tokens and cost +1.5 s per turn.
- Measured, end of speech -> Zoro's voice: fast-lane answers ~3 s, Hermes answers ~4.5 s, commands act in ~1-2 s (was 6-10 s). STT (OpenAI) ~1 s, Kokoro first sentence ~1-1.5 s.
- Voice barge-in is off: on the Moto, the call-mode echo canceller mutes the user while Zoro plays. Tap anywhere stops Zoro.

## Notifications and sub-agents (2026-11-10)
- `notify_deck(title, body, speak)` (moggr MCP) shows a banner on the deck and Zoro reads it aloud (not 23:00-08:00). The last 20 are replayed to a deck that reconnects (shown if <15 min old and not dismissed).
- Reminders: SOUL.md tells Zoro to create a `cronjob` with `deliver: local` whose prompt calls `notify_deck`. Verified: "remind me in 1 minute to stretch" fired and called notify_deck. Hermes's scheduler ticks every 60 s, so reminders can land up to ~1 min late.
- `delegation` is enabled for the API server: heavy asks go to a Sonnet sub-agent (~30 s); SOUL.md has Zoro say "On it" first.
