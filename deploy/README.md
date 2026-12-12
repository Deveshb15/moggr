# Deploying moggr

This guide sets up moggr on one Linux server: Hermes Agent, `moggr-server` and Caddy for HTTPS. It ends with a paired phone on your desk. The parts after step 6 are optional, and each one turns on when you set its keys.

What the author runs, and what was measured along the way, is in [docs/build-log.md](../docs/build-log.md).

## 0. What you need

- A Linux server with a public IP. Ubuntu 24.04 is assumed. With local speech fallback, 4 vCPU and 8 GB is comfortable. With cloud speech-to-text only, a smaller box works.
- A domain or subdomain you can point at it, such as `moggr.example.com`.
- Model keys for Hermes: an Anthropic key (the defaults use Claude Haiku 5.5, with Claude Sonnet 5.5 for sub-agents), and optionally a fallback provider.
- `OPENAI_API_KEY` for fast speech-to-text (about 1 s). Without it, moggr uses local Whisper, which is slower.
- An Android phone (Android 12+, arm64) to act as the desk screen. Any browser also works for the screen, without the wake word.
- To build the launcher: JDK 21, the Android SDK (platform 36) and `adb`. Android Studio ships all three.

## 1. Base server

Create the server with [`cloud-init.yaml`](cloud-init.yaml) as user data, or run its steps by hand. It creates the `hermes` user, turns off password SSH, opens only ports 22, 80 and 443 in ufw, installs Caddy and adds 4 GB of swap.

Point an `A` record for your domain at the server. If you use Cloudflare, set it to DNS only, so Caddy can get the certificate.

## 2. Hermes Agent

As root, let `hermes` keep services running after logout: `loginctl enable-linger hermes`. Then, as `hermes`, install [Hermes Agent](https://github.com/NousResearch/hermes-agent) with its official installer and run it as a service:

```sh
sudo -iu hermes
export XDG_RUNTIME_DIR=/run/user/$(id -u)   # sudo doesn't set it; systemctl --user needs it
# install Hermes (see its README), then:
hermes gateway install          # systemd user unit hermes-gateway
```

Set up `~/.hermes`:

- **`~/.hermes/.env`** (chmod 600): your model keys, plus the API server, which listens on loopback only.
  ```sh
  ANTHROPIC_API_KEY=...
  API_SERVER_ENABLED=true
  API_SERVER_HOST=127.0.0.1
  API_SERVER_PORT=8642
  API_SERVER_KEY=...   # openssl rand -hex 24; moggr's HERMES_KEY
  ```
- **`~/.hermes/config.yaml`**: apply the overrides in [`hermes/config.yaml.example`](hermes/config.yaml.example). The `mcp_servers.moggr` block is what gives Zoro its desk tools. Leave out `browser`, `bot_desktop`, `webapp` and `hooks` unless you set up Zoro's own browser (see the build log).
- **`~/.hermes/SOUL.md`**: start from [`hermes/SOUL.md`](hermes/SOUL.md), replace `OWNER` with your name, and append the `SOUL-*.md` parts you want:

  | Part | Adds |
  |---|---|
  | `SOUL-routines.md` | remember-by-voice, notes, meetings, watchers, routines |
  | `SOUL-tasks.md` | quick answers on the spot; longer work as background tasks reported on Telegram |
  | `SOUL-research.md` | research reports and `publish_page` rules |
  | `SOUL-code.md` | hands coding work to Claude Code (step 9) |
  | `SOUL-browser.md` | rules for Zoro's own signed-in browser |

  In each part, replace `TELEGRAM_OWNER` with your chat from `hermes send --list telegram`. A part that mentions Telegram needs Hermes's Telegram gateway set up.

Restart with `systemctl --user restart hermes-gateway`. Logs: `journalctl --user -u hermes-gateway`. Both need `XDG_RUNTIME_DIR` set, as above.

## 3. moggr-server

As `hermes`:

```sh
git clone https://github.com/Deveshb15/moggr ~/moggr
curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"   # uv, for this shell
cd ~/moggr/server && uv sync --frozen --no-dev --extra voice
cp ../deploy/env.example ../.env && chmod 600 ../.env   # then fill it in
```

[`env.example`](env.example) lists every setting. These are required: `MOGGR_SECRET`, `MOGGR_MCP_TOKEN`, `HERMES_KEY` (your `API_SERVER_KEY`) and `MOGGR_PUBLIC_URL`. Also set `MOGGR_OWNER`, `MOGGR_TZ` and `MOGGR_CITIES` to your own, and `MOGGR_HERMES_BIN` to the full path of `hermes` (`command -v hermes`), because systemd doesn't search your login PATH. Values with spaces need quotes.

Speech models go in `MOGGR_MODELS` (default `/home/hermes/moggr/models`). Text-to-speech needs Kokoro's `kokoro-v1.0.int8.onnx` and `voices-v1.0.bin` from the [kokoro-onnx releases](https://github.com/thewh1teagle/kokoro-onnx/releases). Whisper downloads itself into `models/whisper` the first time it runs.

As root, install the service:

```sh
cp /home/hermes/moggr/deploy/systemd/moggr-server.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now moggr-server
```

After the first start, and after every restart of `moggr-server`, also restart Hermes (the command is under Updating). Hermes connects to moggr's tools when it starts, so on first install it has none until then.

## 4. HTTPS

As root, copy [`Caddyfile`](Caddyfile) to `/etc/caddy/Caddyfile`, replace `moggr.example.com` with your domain, and run `systemctl reload caddy`. Caddy keeps `/mcp` private and streams everything else to moggr on `127.0.0.1:8000`.

Check it: `curl https://your.domain/health` should print `{"ok":true}`.

## 5. Pair a screen

Every screen pairs once with a single-use link:

```sh
sudo -iu hermes bash -c 'cd ~/moggr/server && set -a && . ../.env && ~/.local/bin/uv run --no-sync python -m moggr.pair'
```

Open the printed link on the phone or in a browser. It sets a long-lived cookie and opens the deck. Rotating `MOGGR_SECRET` unpairs every screen.

## 6. The Android launcher (optional, recommended)

The launcher is a thin home-screen app: a full-screen WebView of your deck, with the "Hey Zoro" wake word on the phone, a native mic, battery and app launching.

```sh
cd android
echo "moggr.host=your.domain" >> local.properties   # the build fails until this is set
./fetch-wake-word.sh                                 # sherpa-onnx and its keyword model (not in git)
./gradlew installDebug                               # phone connected over adb
```

Then set moggr as the phone's home app. The launcher has no address bar, so send it the pairing link from step 5 over adb:

```sh
adb shell am start -n dev.moggr.launcher/.HomeActivity -a android.intent.action.VIEW -d 'https://your.domain/pair?code=...'
```

 See [android/README.md](../android/README.md) for the wake word and tuning.

## 7. Spotify (optional)

Playback control needs Spotify Premium. Create an app at developer.spotify.com with the redirect URI `https://your.domain/spotify/callback`. Put its id and secret in `.env` as `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET` and `SPOTIFY_REDIRECT_URI`, restart, then open Music on the deck and connect.

## 8. Mac helper (optional)

The helper plays music through your Mac's media keys and Spotify's AppleScript, and shows what any Mac app is playing. It avoids Spotify's Web API rate limits. Set `MOGGR_MAC_TOKEN` in `.env` (`openssl rand -hex 24`), restart, then on the Mac, with the same token:

```sh
MOGGR_MAC_TOKEN=...   # the value from the server's .env
printf %s "$MOGGR_MAC_TOKEN" | mac/helper/install.sh https://your.domain
```

## 9. Pages and Claude Code jobs (optional)

- **Pages**: Zoro can publish a page with `publish_page` to Cloudflare Pages. Make a Pages project and an API token with Pages: Edit only, then set `MOGGR_PAGES_PROJECT`, `MOGGR_PAGES_URL`, `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`. It needs Node 22 on the server with `npx` in `/usr/bin` or `/usr/local/bin` (for example from NodeSource's apt repo), because wrangler runs through `npx` and systemd only searches those.
- **Claude Code jobs**: "build me a site that…" runs Claude Code as a separate `coder` user, which holds none of moggr's or Hermes's secrets. Needs Pages and `MOGGR_TELEGRAM_TO` (the finished job is reported there). As root:

  ```sh
  groupadd zoro && useradd -m -s /bin/bash -g zoro coder && usermod -aG zoro hermes
  chmod 750 /home/coder                              # hermes (group zoro) reads job results here
  install -d -o coder -g zoro -m 2770 /srv/zoro/spool
  mkdir -p /opt/zoro /etc/claude-code /home/coder/.claude
  cp /home/hermes/moggr/deploy/coder/run.py /opt/zoro/run.py
  cp /home/hermes/moggr/deploy/coder/managed-settings.json /etc/claude-code/
  cp /home/hermes/moggr/deploy/coder/CLAUDE.md /home/coder/.claude/ && chown -R coder:zoro /home/coder/.claude
  cp /home/hermes/moggr/deploy/coder/zoro-code.{path,service} /etc/systemd/system/
  ```

  Set your time zone in `/etc/systemd/system/zoro-code.service` (`MOGGR_TZ`). Then install Claude Code as `coder` and sign in once (`sudo -iu coder`, then Claude Code's installer and `claude`). Optionally sign `coder` in to `gh` and `vercel` too, if jobs should push to GitHub or deploy there. Finally:

  ```sh
  systemctl daemon-reload && systemctl enable --now zoro-code.path
  ```

  Set `MOGGR_CODE_SPOOL=/srv/zoro/spool` in `.env` and restart `moggr-server`. The Pages token must be able to create projects, because each site gets its own.

## Updating

```sh
sudo -iu hermes bash -c 'cd ~/moggr && git pull && cd server && uv sync --frozen --no-dev --extra voice'
sudo systemctl restart moggr-server
sudo -iu hermes XDG_RUNTIME_DIR=/run/user/$(id -u hermes) systemctl --user restart hermes-gateway
```

## Tests

From the repo root:

```sh
(cd server && uv run pytest)                     # server
node --test deck/app.test.mjs                    # deck
python3 -m unittest discover -s deploy/hermes/hooks
python3 -m unittest discover -s deploy/coder
(cd android && ./gradlew testDebugUnitTest)      # launcher; needs JDK 21
```
