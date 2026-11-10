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
