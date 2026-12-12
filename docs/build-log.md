# Build log

How the author's own moggr was built, in order, with what was measured along the way. For a fresh install, follow [deploy/README.md](../deploy/README.md).

Droplet: DigitalOcean, blr1, size `c-4` (4 dedicated vCPU / 8 GB; resize if STT is slow).

## Base (deploy/cloud-init.yaml)
- Users: `hermes` (runs Hermes + moggr), root via key only, password auth off.
- ufw: 22, 80, 443 only. Caddy from the official apt repo. 4 GB swap.

## Hermes
- Installed as `hermes` via the official installer (`--non-interactive --skip-browser --skip-computer-use`), v0.23.1.
- Service: `hermes gateway install` (systemd **user** unit `hermes-gateway`, linger enabled). Logs: `journalctl --user -u hermes-gateway` as `hermes`, or `~/.hermes/logs/agent.log`.
- Config overrides: `deploy/hermes/config.yaml.example`. API server on `127.0.0.1:8642` only, bearer key required.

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

## Music app overhaul (2026-11-12, plan `docs/plans/2026-11-12-001-*`)

- After deploying this, reconnect Spotify once from the deck (Music → the heart shows "Reconnect Spotify", or open `/spotify/login`). Likes need the new `user-library-read` and `user-library-modify` scopes. Tokens from before keep the old scopes, and until you reconnect the heart says so.
- A Spotify 429 now blocks every Spotify call from moggr (deck polls, voice, MCP, duck) until its `Retry-After` passes. The server answers `kind: rate_limited` itself during that window. A long `QUOTA_EXCEEDED` is waited out with no extra calls to Spotify.
- Play goes to the active device, then the device last seen playing, then `SPOTIFY_DEVICE`, then any Mac. Previously the Mac came first.

## Zoro's own browser (2026-11-11, plan `docs/plans/2026-11-11-003-*`)
- Installed as root: the Bot Desktop packages (TigerVNC + Xfce, the list `hermes computer-use screen status` prints) and `google-chrome-stable` from Google's apt repo (`/etc/apt/keyrings/google-chrome.gpg`). This reverses the installer's `--skip-computer-use`.
- Config: `browser`, `bot_desktop`, `webapp`, `hooks` in `deploy/hermes/config.yaml.example`. One persistent profile, `~/.hermes/bot-desktop/browser-profile`, shared by Zoro and the takeover view. The browser is on Telegram (and the webapp) only; the desk API toolset is unchanged.
- Zoro's rules: `hermes/SOUL-browser.md`, appended to `~/.hermes/SOUL.md` (backup `SOUL.md.bak-browser`).
- Screenshots: Hermes never sends files from `~/.config`, where the browser saves `shot.png`, but it resolves symlinks first and trusts `~/.hermes/browser_screenshots`. So both harness tmp dirs live there, with symlinks left behind: `~/.config/browser-harness/tmp` → `browser_screenshots/bh-config`, `~/.hermes/bot-desktop/xdg/browser-harness/tmp` → `browser_screenshots/bh-xdg`. `hermes/scripts/screenshot-dirs.sh` (root-owned at `/usr/local/lib/moggr/`) sets this up and runs before every gateway start via the drop-in `~/.config/systemd/user/hermes-gateway.service.d/screenshots.conf` (`ExecStartPre=-/usr/local/lib/moggr/screenshot-dirs.sh`), so an update can't undo it.
- Approval gate: `hermes/hooks/approve_outward.py`, installed root-owned at `/usr/local/lib/moggr/approve_outward.py` and allowlisted in `~/.hermes/shell-hooks-allowlist.json` (without that entry the gateway silently skips it: check `hermes hooks list`). Clicks and typing on a signed-in site (`SIGNED_IN`) ask on Telegram (reply yes/no), and so does any act after a navigation the gate cannot read (a URL built at run time, a second hop, a script redirect). Add a site to `SIGNED_IN` after logging in to it. Desktop clicks (`computer_use`) already ask by default.
- Tests: `python3 -m unittest discover -s deploy/hermes/hooks`.

### Live view (from the Mac)
1. `ssh -L 9120:127.0.0.1:9120 root@<droplet-ip>`, then in that shell: `su - hermes -c "hermes webapp --no-open"`. It prints a one-use link; open it on the Mac.
2. Bots → this bot → Screen. "Take control" to type yourself; "Hand back" when done. Zoro's browser actions are refused while you hold control.
3. When finished: `su - hermes -c "hermes webapp --sign-out"`.
Port 9120 is bound to 127.0.0.1 and ufw allows only 22/80/443, so the live view is never public.

### One-time login (and any later re-login)
1. Open the live view and take control.
2. Open the desktop's terminal. Close any Chrome on the profile: `pkill -f bot-desktop/browser-profile`.
3. Start Chrome without the automation (debug) flag, so Google allows the sign-in:
   `google-chrome-stable --user-data-dir=$HOME/.hermes/bot-desktop/browser-profile --no-first-run`
4. Sign in to the alt Google account. If Google offers a passkey, choose "Try another way", then password plus the prompt on your phone. Approve the security alert.
5. In the same window: X, Reddit and any other site, using "Continue with Google" where offered.
6. Close that Chrome window, then hand control back. From then on Zoro opens the same profile, already signed in.
7. Passwords and authenticator (TOTP) secrets for re-logins go in the vault, never into Telegram: the masked "save login" card in the webapp chat, or `su - hermes -c "hermes vault add"`. `hermes vault list` shows metadata only.
Expect Google to restrict some account settings for about 7 days after a new-device sign-in.

### Verified (2026-11-11)
- Google login from the droplet's blr1 IP in real Chrome started without the debug flag: email, then password, no 2FA prompt and no "browser may not be secure" block. Chrome sync and Google's recovery/address prompts were declined.
- Zoro (`hermes chat -t browser,terminal`) then read the alt Gmail inbox through its own Chrome, which it launched with the debug flag on the same profile: still signed in.
- Gate: Zoro was asked to click Compose with nobody present to approve. It was blocked, and Zoro reported the block without trying to get around it.
- Reddit: `/login` from the droplet IP shows a "Prove your humanity" reCAPTCHA. A human solves it in the live view.
- Operator helper `/usr/local/bin/zdesk "<cmd>"` runs a command as `hermes` on the Bot Desktop display (`xdotool`, `import` for screenshots).

## Jarvis upgrade (2026-11-13, plan `docs/plans/2026-11-13-001-*`)

### Research to Telegram
- `SOUL.md` on the droplet: the old "heavy work → delegate_task" sentence is replaced by `hermes/SOUL-research.md`, with `TELEGRAM_OWNER` filled in from `hermes send --list telegram`. Backups: `~/.hermes/SOUL.md.bak-jarvis`, `~/.hermes/config.yaml.bak-jarvis`.
- The desk can't run work in the background (the API server has no async delivery, so `delegate_task` and cron `action=run` both run inline), so research is a cron one-shot: `schedule "in 1m"` (a bare `"1m"` repeats every minute), `deliver telegram:<owner>`, `enabled_toolsets [web, delegation, memory]`.
- `platform_toolsets.cron: [web, delegation, memory, todo]`: jobs without their own list get no browser or terminal. Cron adds the moggr MCP server by default. A per-job list can still widen this; only `agent.disabled_toolsets` caps it.
- `MOGGR_HERMES_HOME=/home/hermes/.hermes` in moggr's `.env` turns on the watcher (`server/moggr/jobs.py`). It reads `cron/jobs.json` every 30 s, and when a `research:` job's run is recorded with `last_status ok`, no delivery error and not unverified, the deck shows and says "Research ready". Hermes writes `last_run_at` and `last_status` together when a run finishes (`cron/jobs.py` `_record_run_outcome`).
- Verified: a desk request ("research budget mechanical keyboards in India") was scheduled with the narrow toolset. The deck said "On it, I'll send it to you on Telegram." The run took about 45 s, and the report arrived with no delivery error.

### Acknowledgements
- `ACKS` in `server/moggr/app.py` are synthesized once at startup (with `MOGGR_VOICE_WARM=1`) and played from memory. Keep them identical to the phrases in `SOUL-research.md`.

### Pages (`publish_page`)
- Cloudflare Pages project `<pages-project>` → `https://<pages-project>.pages.dev/<random slug>/`. `*.pages.dev` is on the Public Suffix List, so the deck's cookie is never sent there. Don't serve pages from any `*.<your domain>` host: the deck cookie is `SameSite=Lax` and moggr has no Origin check.
- Node 22 lives in `/opt/node`, linked into `/usr/local/bin`. wrangler runs through `npx --yes wrangler@4`. Every publish deploys all of `$MOGGR_DATA/pages`.
- moggr `.env`: `CLOUDFLARE_API_TOKEN` (Account → Cloudflare Pages → Edit only, which sees 0 zones), `CLOUDFLARE_ACCOUNT_ID`, `MOGGR_PAGES_PROJECT`, `MOGGR_PAGES_URL`, `MOGGR_TELEGRAM_TO`, `MOGGR_HERMES_BIN`.
- A deleted page folder disappears from the live site on the next deploy, but Cloudflare keeps each deployment's own URL. Delete old deployments (`wrangler pages deployment delete`) to really remove one.

### Accounts
| Account | Purpose | Scope | Where it lives | Revoke |
|---|---|---|---|---|
| Alt Google | Sign-in for every site ("Continue with Google") | Zoro's own identity | Bot Desktop Chrome profile | Google account → Security → sign out devices |
| Hermes vault | Any site that needs a password | Model never sees passwords | `~/.hermes` (encrypted) | `hermes vault remove` |
| Telegram bot | Reports, approvals | Owner allowlist | `~/.hermes/.env` | BotFather `/revoke` |
| Cloudflare token | `publish_page` | Pages: Edit, one account, no DNS | moggr `.env` | dash.cloudflare.com → My Profile → API Tokens |
| GitHub machine account | Not created yet (plan U10) | Fine-grained token, chosen repos, 90 days | Hermes `.env` (Telegram terminal only) | github.com → Settings → Developer settings |
Never give Zoro: your personal Google login or mail-send access, your personal GitHub token or SSH keys, the DigitalOcean token, the Cloudflare global key, or any payment method.

### Wake word
- The app now ships the fp32 encoder and joiner (`fetch-wake-word.sh`; `app/libs/.kws-fp32` marks the switch), with keywords `▁HE Y ▁ Z OR O :1.5 #0.20` (was `:4.0 #0.02`). The decoder stream is recreated each time the energy gate closes, so separate sounds can't join into one false "Hey Zoro".
- Tune without a rebuild: `localStorage["moggr.voiceTune"] = '{"gate":{"keywords":"▁HE Y ▁ Z OR O :1.5 #0.25 @HEY_ZORO"}}'` and reload. Lines whose tokens aren't in the model are rejected (`kws keywords rejected`). The startup line `kws model=fp32 keywords=…` shows what's active.
- Wake turns are recorded by the phone itself, from 1.2 s before the hit to the end of the question (`kws capture … outcome=`). The deck reads the WAV over the bridge, and the server strips the leading "Hey Zoro". The deck falls back to the web mic if it can't read the clip.
- **Measuring (U2):**
  - False wakes per listening hour: from `adb logcat -s moggr`, count the `kws hit` lines followed by `outcome=none` or an unrelated transcript, over 24 h of normal use plus 1 h of TV or music. Divide by awake listening hours (`kws stats` lines, one a minute).
  - Miss rate: 30 calls each at 1 m and 3 m, in a quiet room and with music at 50%.
  - Targets: under 0.5 false wakes per hour, at least 90% hits. Record the results below. If false wakes stay above target, do U9 (the wake-phrase check on the transcript).

| Date | Build | False wakes/h | Hits 1 m | Hits 3 m | Notes |
|---|---|---|---|---|---|

## Battery (2026-11-13)
Measured unplugged, screen on at the usual dim auto-brightness, 4 min per run (`current_now` sampled every 5 s):

| | Battery draw | Frames/s | CPU (moggr + renderer + SurfaceFlinger) |
|---|---|---|---|
| Before | 528–551 mA | 120 | 185–199% |
| After | 268–284 mA | 0–1 | 3.5% |

All rows were measured on Home: `am start -a VIEW -d https://moggr.example.com/#/music` does not resolve (HomeActivity has no VIEW filter), so the "Music" runs stayed on Home.
Breakdown after the fix (Home, 1 min each): about 12 mA for the wake word (284 → 272 with it paused). The backlight at the usual auto level (64/255) adds about 75 mA: 209 mA at minimum, 583 mA at maximum.

- Cause: the dock orb's endless `breathe`/`swirl` animation (on every screen) and a 1 s progress-bar transition restarted every second kept the WebView redrawing at the panel's 120 Hz.
- Fix: the orb is still when idle and animates only while Zoro listens, thinks or speaks. The bar steps once a second with no transition. `HomeActivity` asks for 60 Hz.
- Phone settings: airplane mode with Wi-Fi kept on (`settings put global airplane_mode_radios cell,bluetooth,nfc,wimax`, then `cmd connectivity airplane-mode enable`). There's no SIM, so the modem was searching for a network nonstop.
- Check after any deck change: `adb shell dumpsys gfxinfo dev.moggr.launcher | grep "Total frames rendered"`, twice 10 s apart, should rise by about 10 or less on an idle screen. Anything that animates forever puts the drain back.
- Round two (2026-11-14):
  - Spotify is now pushed. While a deck is on `/events` and has asked for Spotify in the last 75 s, moggr checks Spotify every 2 s and publishes a `spotify` event only when something changes (`spotify.changed`). The deck then polls only every 30 s as a safety net, down from 30 polls a minute to 2.
  - Play Movies and Moto Game Mode are disabled (`pm disable-user --user 0`; undo with `pm enable`).
  - Measured 297 mA at 17% (284 mA at 25–30% before). The expected 4–10 mA saving is within noise: at low charge the voltage is lower, so the same power reads as more current.
- Battery readout: Home's date line shows `64% · ~14 h` (`· charging` while plugged in), bold under 20%. A spoken notice comes at 20% and 10%, once per discharge. The deck posts `/api/battery` on each change; "how's the battery?" is answered by the fast lane, and Hermes has `deck_battery`. The hours estimate uses `DECK_MA = 280` in `deck/store.js`; change it if the measured draw changes.

## Past research search (2026-11-14, plan `docs/plans/2026-11-14-002-*`)
- `search_reports` (moggr MCP) searches the research reports Hermes saves at `$MOGGR_HERMES_HOME/cron/output/<job>/<time>.md`. Only jobs named `research: …` are included, and only their `## Response`. It returns the top 3 reports in full (6,000-character cap). A report matches if it contains any of the query words; rarer words count more. With no match it lists every report's topic. `SOUL-research.md` tells Zoro to use it for "what did that research say?".
- Why not GBrain: a benchmark on 2026-11-14 used 16 reports and 25 questions, Claude Haiku 5.5, and blind grading by GPT-6.1 Sol. A reports folder scored 48/50, Hermes session search 40/50, keyword-only GBrain 40/50, and plain Hermes 13/50. GBrain's keyword search returned nothing for many natural questions. Revisit at hundreds of reports.

## Use-case backlog (2026-11-14, plan `docs/plans/2026-11-14-003-*`)

### What's live
- **"Zoro, what's this?"**: the fast lane says "Show me." and the deck opens the front camera full screen, counts 3-2-1, takes one JPEG (max 1024 px) and turns the camera off. It posts the photo to `/api/voice` as `image/jpeg`, and the server sends it to the desk conversation, so follow-ups work. Tap to cancel. Nothing is stored. The app has the CAMERA permission (granted with `pm grant` at install), and the WebView grants video only to the deck's own address.
- **"What's this song?"**: if Spotify is playing, Zoro names that track. Otherwise it says "Listening.", the deck records 10 s and posts with `X-Moggr-Mode: song`, AudD names the song (keyless; `AUDD_API_TOKEN` in moggr `.env` raises the limit), and its Spotify ID plays. A song that isn't on Spotify is named but not played.
- **Air quality**: Open-Meteo US AQI for both cities. It appears in `desk_weather`, the spoken weather and the weather app.
- **Voice notes**: the `save_note` and `search_notes` tools, stored in `$MOGGR_DATA/notes.jsonl`.
- **Calendar**: the `calendar.watch` loop and the `todays_meetings` tool. Every 2 minutes, but only once `~/.hermes/google_token.json` exists, it reads the next 12 h through the google-workspace skill's CLI (with Hermes's own Python). It shows the next meeting on Home, and at T-5 min it speaks and sends Telegram.
- **Rules**: `hermes/SOUL-routines.md` is appended to `SOUL.md` (backup `SOUL.md.bak-routines`). It covers remember-by-voice, notes, meetings, Telegram photo to reminder, watchers (`product-price-monitor` or a monitor URL, `[SILENT]` unless the change happened), release-time one-shots and voice-built routines (`routine: …`, deliver local).
- **Cron jobs** (IST):

  | Job | When | Delivers to |
  |---|---|---|
  | morning briefing | 09:30 | spoken short on the desk, full on Telegram |
  | daily digest | 18:00 | Telegram, `[SILENT]` if nothing |
  | memory upkeep | 03:00 | local; toolsets `session_search`, `memory`, set with `cron.jobs.update_job` because the CLI has no toolsets flag |
  | weekly notes | Sun 19:00 | Telegram |
  | personal mail digest | 20:00 | Telegram; `scripts/new_mail.py`, `--no-agent` |

  The mail digest's "sender: subject" lines are made without a model, so text inside an email can't steer Zoro. It stays silent until Google is connected.
- **Verified**:
  - The briefing ran once and arrived with weather, AQI 90 (Moderate) and news.
  - A test JPEG sent through `hermes.stream_reply` was described correctly by Haiku.
  - An Opus/WebM clip sent to AudD returned the track and its Spotify ID.

### Devesh's checklist (only you can do these)
1. **Share the work calendar**: calendar.google.com → Settings → your calendar → Share with specific people → Zoro's Gmail → "See all event details" (or free/busy if that's all IT allows).
2. **Google sign-in for Zoro's Gmail**:
   - In console.cloud.google.com, create a project and enable the Calendar and Gmail APIs.
   - In Google Auth Platform: set External, then **Publish app**, or the token expires in 7 days.
   - Create a Desktop OAuth client and download its JSON.
   - Then on the droplet: `setup.py --install-deps`, `--client-secret <json>`, `--auth-url --services email,calendar`, `--auth-code <redirect URL>`.
   - Set `MOGGR_CALENDARS=primary,<work address>` in `/home/hermes/moggr/.env` and restart moggr.
3. **Personal Gmail filters**: forward only bank, card, order and travel senders to Zoro's Gmail. Never forward OTP or sign-in mail.
4. **For later**:
   - a GitHub fine-grained token, for dev alerts
   - a free cricketdata.org key, for the live cricket face
   - a Swiggy Builders Club invite
   - which wearable you use
   - a Kite Connect app
   - smart-home hardware
   - IT's OK, for meeting titles and links
   - say a Hinglish sentence to Zoro, to test speech recognition

### Added after the first pass (U8 to U11)
- **Live scores** (`server/moggr/scores.py`): every 60 s `scores.watch` reads all of ESPN's keyless public scoreboards (`site.web.api.espn.com` for cricket, `site.api.espn.com` for F1 and football; both reachable from the droplet, unlike ESPNcricinfo's own API). ESPN has no official API and publishes no limits, so the watcher is polite: while a match is on and a deck is connected it re-reads just that match's feed every 10 s plus up to 2 s of jitter (ESPN's edge caches these feeds 1–10 s, so faster gains nothing); a 403 or 429 rests that feed for its `Retry-After`, else 2, 4, 8 … up to 30 minutes, and its match is dropped rather than left up stale. The deck gets an event only when the match changes, plus once a minute. Measured on 2026-11-15 during India v NZ: the cricket header was at most one ball behind the per-match feeds and about 20 KB gzipped; football boards are 7–9 KB. Only one match shows on Home, most important first:
  - **Cricket:** India's men in a Test, ODI or T20I; any ICC men's World Cup, Champions Trophy or WTC match; the IPL.
  - **F1:** the race only.
  - **Football:** every World Cup and Euros match; Premier League and Champions League games between two clubs in `BIG`.
  - Domestic and A-team cricket, women's and minor leagues, and friendlies never show.
  - Nothing is spoken on its own (wicket announcements were removed on 2026-11-15); "what's the score" answers in the fast lane. `MOGGR_CRICKET=0` turns the watcher off (tests do).
  - With no match and no meeting close, Home's bottom-left shows the air quality and today's high and low instead.
- **Sitting-down detection** (`deck/lib/presence.js`):
  - Runs only while the phone is charging, awake, on screen and Zoro is idle. Android's green camera dot shows while it runs.
  - Takes a 32x24 grey frame about once a second, and no frame leaves the phone.
  - 5 minutes with no motion dims the screen (`body.away`), and motion brings it back.
  - 90 minutes at the desk without a 5-minute break gives one spoken "Time to stretch".
- **CI failures**: the `scripts/ci_failures.py` cron job runs hourly from 09:00 to 23:00 IST with `--no-agent`. It uses the unauthenticated GitHub API for public repos pushed in the last 7 days, the first run only records, and it stays silent unless a run newly failed. Private repos need a token.
- **Hinglish**: `gpt-transcribe` with `languages=[en]` transcribed two Hinglish test sentences correctly, but in Devanagari ("Zoro, कल सुबह नौ बजे … रिमाइंडर सेट कर दो"). Hermes understands that, but the desk voice can't read Devanagari, so `SOUL.md` now says to answer Hinglish in Latin letters (backup `SOUL.md.bak-hinglish`). Fast-lane commands stay English-only.

Not built: the photo-frame face (you said to stop adding), ringing the phone (your call), and Kite, Swiggy, wearable and smart home (they need your accounts or hardware).

## Mac music helper (2026-11-14, plan `docs/plans/2026-11-14-004-*`)

Why: on 2026-11-14 Spotify blocked the app for about 5 hours (HTTP 429) because the server polled `/me/player` every 2 s. Playback now goes through a helper on Devesh's Mac, and the Web API is used only for search, playlists, queue and likes.

- **Helper** (`mac/helper/zoro_mac.py`, standard-library Python on `/usr/bin/python3`): LaunchAgent `dev.moggr.zoro-mac`, files in `~/Library/Application Support/Zoro/` (`config.json` is 0600 and holds the server URL and `MOGGR_MAC_TOKEN`). It only connects out. Install or update: `printf %s "$TOKEN" | mac/helper/install.sh https://moggr.example.com` (without a token on stdin it keeps the config). Remove: `launchctl bootout gui/$(id -u)/dev.moggr.zoro-mac` and delete the plist.
- **Now playing**: `mac/nowplaying` (our own Objective-C library, loaded into `/usr/bin/perl` because macOS 15.4+ only lets Apple-entitled programs use MediaRemote). `stream` prints a line when macOS says something changed; the helper posts it to `/mac/state`, plus a full read every 30 s. Works for any app (Spotify, a YouTube or Netflix tab).
- **Commands** (allow-list in `command_argv`): play, pause, toggle, next, previous through MediaRemote; for Spotify also play a `spotify:` URI (opens Spotify if closed), volume, seek, shuffle, repeat through its AppleScript. The helper long-polls `/mac/commands`; commands older than 60 s are dropped.
- **Artwork and brands**: the helper uploads each artwork once (`/mac/art`, kept in memory, resent after a server restart). For browsers it asks the browser which tab is playing and sends only the host; `server/moggr/brands.py` maps it to a Simple Icons logo and colour (pinned version, cached in `$MOGGR_DATA/brands`). Netflix gives no artwork, so the deck shows its logo and takes its red.
- **Server**: `MOGGR_MAC_TOKEN` in moggr `.env` turns on `/mac/*` (bearer-checked like `/mcp`). While the helper is online (seen within 40 s) `Spotify.now_playing/play/control` go to the Mac. Offline, the push loop asks the Web API every 10 s while playing and every 60 s otherwise. `--timeout-graceful-shutdown 5` in the unit keeps restarts at 2 s despite held connections.
- **"Play X" during a Spotify block**: the fast lane hands over to Hermes, which finds the track's `open.spotify.com` link by web search and plays it with `spotify_play_link`.

### Deck changes that came with it
- **Music**: one top row (source eyebrow, icon actions), a title fitted to the largest size that fills the column, controls on the art's bottom edge; search takes the whole screen (playlists and recents before typing, two-column results with kind chips). Other apps than Spotify show only previous, play and next.
- **Themes** (`deck/lib/faces.js`, chosen by Devesh): cream 9-11, brights 11-13, duoCream and duoLemon 13-17, nine evening themes 17-21, "candle" 21-09. Covers still colour Home and Music while playing until 03:00; 03:00-09:00 he sleeps (candle only, nothing read aloud).

## Claude Code and location (2026-11-17, plan `docs/plans/2026-11-17-001-*`)

**Claude Code runs as `coder`**, a user with no Hermes or moggr secrets (`/home/hermes` is hidden from its service).
- Group `zoro` = `coder` (primary) + `hermes`. `/home/coder` is 750 so moggr can read built sites; `~/.claude` stays 700.
- Claude Code: native install in `/home/coder/.local/bin/claude`, logged in to Devesh's subscription as `coder`. The old login under `hermes` is logged out (`claude auth logout`).
- `/etc/claude-code/managed-settings.json` (`deploy/coder/managed-settings.json`): Opus 5.5 at medium effort for every user. `deploy/coder/run.py` also passes `--model claude-opus-5-5 --effort medium` on every run.
- Jobs: moggr (`MOGGR_CODE_SPOOL=/srv/zoro/spool`) writes `/srv/zoro/spool/<ms>-<slug>/job.json` and touches `kick`. `zoro-code.path` then starts `zoro-code.service`, which runs `/opt/zoro/run.py` as `coder`, one job at a time, 45 minutes each. It writes `started`, `log.txt` and `result.json` next to the job.
- Projects live in `/home/coder/sites/<slug>`. A finished site's `publish/` folder is deployed by moggr (its Cloudflare token never reaches `coder`) to Pages project `zoro-<slug>`. The token needs permission to create Pages projects.
- Zoro's rules: `hermes/SOUL-code.md`, appended to `~/.hermes/SOUL.md` (backup `SOUL.md.bak-code`).
- Hand sessions: `ssh -t root@<droplet-ip> 'sudo -iu coder tmux new -A -s claude'`. Continue a Zoro project with `cd ~/sites/<slug> && claude --resume <session>` (the session id is in moggr's `data/code.json`).
- Update the runner: `install -m 755 deploy/coder/run.py /opt/zoro/run.py` (as root, after copying it up).
- **No questions** (plan `docs/plans/2026-11-17-002-*`): headless runs get `--disallowedTools AskUserQuestion,EnterPlanMode,ExitPlanMode`. `deploy/coder/CLAUDE.md` is `coder`'s `~/.claude/CLAUDE.md`; it tells every session, including hand sessions, to take the recommended option and ask only for an account, money, a secret or content it can't invent.
- **Parallel runs:** up to 3 projects at once, one run per project. Login jobs don't take a slot.
- **Retries:** a usage-limit stop pauses the project (one Telegram message) and resumes the same session after the reset, at most twice. Other failures are never retried. An unanswered question gets one reminder after 2 h, never 3–9 am.
- **Watch a running job:** `code_status` (or "how's the site going?") gives its latest step. Over SSH: `tail -f /srv/zoro/spool/<job>/log.jsonl`. A headless run can't be attached live; once it stops, continue it by hand as `coder` with `cd ~/sites/<slug> && claude --resume <session>`.
- **GitHub and Vercel:** `gh` (GitHub's apt repo) and `vercel` (`npm i -g vercel --prefix ~/.local`, as `coder`). Devesh asks Zoro on Telegram to set them up. Zoro signs up in its browser, then `code_login` runs `gh auth login --web` / `vercel login` as `coder` and hands Zoro the device page and one-time code. Tokens stay in `coder`'s home. Re-run with the same ask if a login expires. Every project then becomes a private repo; server apps may deploy to Vercel, static sites still go to Pages.
- **Gate order:** install the gate with github.com and vercel.com in `SIGNED_IN` *after* Zoro has signed up, as for the other sites. Otherwise every signup click asks for a yes; after that, only the device-code approval asks.

**Location:** the deck app asks for coarse location once. While it is on screen, it posts the phone's city-level fix to `POST /api/location` whenever it moves about 2 km or more. The server keeps it in `data/location.json`, and the weather, AQI, voice answers and `desk_weather` lead with it.

## Voice tasks (2026-11-17, plan `docs/plans/2026-11-17-003-*`)

- **Sorting:** `hermes/SOUL-tasks.md` replaces the research paragraph of `SOUL-research.md` in `~/.hermes/SOUL.md` (backup `SOUL.md.bak-tasks`, `TELEGRAM_OWNER` filled in). Zoro answers quick things inline: music, timers, notes, weather, time, battery, scores, short facts. Code goes to `code_task`. Everything else becomes a one-shot cron job `task: <name>` with web, delegation and memory (plus moggr's tools), delivered to Telegram. A task that needs a website also gets `browser` and `terminal`: Hermes only offers `browser_exec` to sessions that have the terminal (`model_tools._rewrite_browser_exec`), because it runs host Python. That is the same reach a Telegram chat with Zoro already has. The ack is "On it. I'll get back to you when I have something." (both sentences are warmed `ACKS`).
- **Approvals:** cron jobs can't ask (Hermes `approvals.cron_mode` is deny), so a task stops at an approval, CAPTCHA, SMS code or password. Its report then starts with "Needs you:". Devesh replies on Telegram, and Zoro there continues from the report, where the gate can ask him yes/no. Don't set `cron_mode: approve`: that waves through every gated click with nobody present.
- **Deck:** `jobs.watch` announces `task:` and `research:` runs. The notice is the report's first line (`reports.summary`), or "<task> needs you" / "<task> failed". It's spoken only when presence sees Devesh, never 3–9 am. The full report is on Telegram, and `search_reports` searches both kinds.
- **Music:** if music stopped during a conversation and Devesh didn't ask to pause or stop it, it plays again when the conversation ends (`Spotify.unduck`).
