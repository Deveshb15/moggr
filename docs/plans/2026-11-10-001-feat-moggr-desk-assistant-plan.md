---
title: "feat: moggr — always-on Jarvis desk assistant"
type: feat
status: active
date: 2026-11-10
---

# feat: moggr — always-on Jarvis desk assistant

## Summary

Turn a spare Moto g40 fusion into an always-on landscape desk display that talks to a Hermes Agent running on a DigitalOcean droplet. The phone shows clock, weather, calendar, Spotify and notifications, wakes on "hey jarvis", and can drive the Mac through an allowlisted companion. Delivery is phased so each phase is usable on its own.

## Problem Frame

The user wants a Stream-Deck-like, voice-first assistant on the desk: change Spotify songs (played on the Mac speakers), talk to an agent hands-free, get proactive briefings and reminders, and trigger Mac actions. The phone cannot host the agent reliably (no Android Whisper wheels, background killing), DO Hatch credits ($4,546, expire 2027-02-27) cover CPU droplets but not GPUs or DO inference, and model spend must stay low.

---

## Requirements

**Platform**
- R1. Hermes Agent runs 24/7 on droplet `hermes-desk` (CPU-Optimized 8 vCPU / 16 GB, blr1) and survives reboots.
- R2. Everything is served over HTTPS at `moggr.example.com`; nothing that can run tools is reachable without auth.
- R3. Primary model is Claude Haiku 5.5, delegated/hard work uses Claude Sonnet 5.5, and DeepSeek Flash is the automatic fallback.
- R4. Secrets live only in droplet/Mac env files with 0600 perms, never in the repo.

**Desk deck**
- R5. The phone shows a fullscreen landscape deck that stays on while charging.
- R6. The deck shows clock, weather, next calendar events, Spotify now-playing, and a notifications feed.
- R7. Spotify controls (play/pause, next/prev, volume, playlist buttons) act on the Mac's Spotify Connect device.

**Voice**
- R8. Saying the wake word starts listening without touching the phone; silence ends the utterance.
- R9. Speech is transcribed on the droplet, answered by Hermes, and the reply is spoken on the phone.
- R10. A visible transcript shows what was heard and what Hermes answered.

**Agent tools**
- R11. Hermes can search and play Spotify, read the calendar and weather, control the Mac, and post to the deck.
- R12. The Mac companion executes only allowlisted actions and connects outbound only.

**Proactive**
- R13. Hermes cron jobs (morning briefing, user-created reminders) surface on the deck and are spoken aloud.

---

## Scope Boundaries

- No native Android app; the deck is a PWA in Chrome. Screen-off listening is out of scope.
- No self-hosted LLM and no GPU droplet.
- No arbitrary shell from the Mac companion.
- Calendar is read-only.

### Deferred to Follow-Up Work

- Telegram gateway for away-from-desk use (U14).
- Streaming sentence-by-sentence TTS and barge-in (interrupting a spoken reply).
- Calendar write access (create events).
- Multi-room or second deck devices.

---

## Key Technical Decisions

- **Hermes stays stock; moggr extends it through MCP.** A moggr MCP server exposes Spotify, Mac, calendar, weather, and `notify_deck` tools via Hermes' `mcp_servers` config. This avoids forking Hermes, and tools get the `mcp_moggr_*` prefix.
- **One Python backend (`moggr-server`, FastAPI) on the droplet.** It serves the deck, holds the Hermes API key, proxies chat, runs STT/TTS, hosts the MCP endpoint, the Mac bridge WebSocket, and the deck SSE stream. Python is chosen because faster-whisper, Kokoro, and the MCP SDK are all Python-first.
- **The browser never talks to Hermes directly.** Hermes binds `127.0.0.1:8642` with `API_SERVER_KEY`; only `moggr-server` holds the key. This sidesteps CORS (off by default) and keeps the tool-capable API private.
- **Conversation continuity via `/v1/responses` with a named conversation.** One rolling desk conversation persists in Hermes' SQLite across restarts. `X-Hermes-Session-Key: desk` scopes long-term memory.
- **Model routing uses Hermes config, not custom code.** Set `model.provider: anthropic`, `model.default: claude-haiku-5-5`, `delegation.model: claude-sonnet-5-5`, and `fallback_providers: [{provider: deepseek, model: deepseek-flash}]`. Use the Claude key from the "Devesh" Console org (auto-reload off), never the LoveGPT org and never a Max-subscription OAuth token.
- **Cron notifications go through a tool call, not cron delivery.** Hermes cron has no HTTP delivery target, and jobs created from an `api_server` session cannot receive delivery. Job prompts instruct the agent to call `mcp_moggr_notify_deck`, which `moggr-server` fans out over SSE.
- **Deck auth uses a device token cookie.** A one-time pairing URL (`/pair?code=…`) sets a long-lived httpOnly, Secure cookie. Every deck route, SSE, and voice upload requires it. The pairing code is single-use and revocable.
- **Mac companion uses an outbound WebSocket.** The Mac dials `wss://moggr.example.com/mac` with its own token, so there are no inbound ports and no Tailscale. Commands are `{id, action, args}`, validated against a fixed allowlist on both ends.
- **Spotify uses the Authorization Code flow with the backend as a confidential client.** The refresh token is stored server-side, so both the deck and Hermes act even with the phone off. Playback targets the Mac's Connect device by name, with transfer-playback when it is inactive.
- **Wake word and VAD run in the browser.** openWakeWord WASM ("hey_jarvis") gates audio capture and Silero VAD (`@ricky0123/vad-web`) ends the utterance, so no audio leaves the phone before the wake word. Wake listening pauses while a reply is playing to avoid self-triggering.
- **STT and TTS run locally on the droplet.** STT is faster-whisper `large-v3-turbo` int8 on CPU and TTS is Kokoro-82M. Both are free and private; if measured STT latency exceeds ~2.5 s for a 5 s clip, drop to `distil-large-v3` or `small.en`.
- **Calendar uses Google Calendar's secret iCal URL.** It is read-only, needs no OAuth app, and gets refetched every 5 minutes.
- **Weather uses Open-Meteo.** No API key is needed.
- **Deck frontend is Vite + vanilla TypeScript with no framework.** It is a single screen with a handful of panels, and Vite is only needed to bundle the WASM/ONNX assets.

---

## High-Level Technical Design

### Components

```mermaid
flowchart LR
  subgraph Phone["Moto g40 (Chrome PWA)"]
    Deck[Deck UI panels]
    Wake[openWakeWord + VAD]
  end
  subgraph Droplet["hermes-desk droplet"]
    Caddy[Caddy TLS :443]
    MS[moggr-server FastAPI]
    STT[faster-whisper]
    TTS[Kokoro]
    MCP[moggr MCP endpoint]
    Hermes[Hermes gateway :8642 loopback]
  end
  subgraph Mac
    Comp[moggr-mac companion]
    Spot[Spotify app = Connect device]
  end
  Deck -- HTTPS + SSE + cookie --> Caddy --> MS
  Wake -- audio upload --> Caddy
  MS --> STT
  MS --> TTS
  MS -- Bearer key --> Hermes
  Hermes -- MCP tools --> MCP
  MCP --- MS
  Comp -- outbound WSS + token --> Caddy
  MS -- Spotify Web API --> SpotifyCloud[(Spotify)]
  SpotifyCloud --> Spot
  Hermes -- Anthropic / DeepSeek --> LLM[(LLM APIs)]
```

### Voice turn

```mermaid
sequenceDiagram
  participant P as Phone deck
  participant S as moggr-server
  participant H as Hermes
  participant M as MCP tools
  P->>P: wake word detected, start recording
  P->>P: VAD detects end of speech
  P->>S: POST /voice (audio, cookie)
  S->>S: faster-whisper → text
  S-->>P: SSE transcript.user
  S->>H: POST /v1/responses (conversation=desk, stream)
  H->>M: optional tool calls (spotify, mac, calendar)
  H-->>S: streamed text
  S-->>P: SSE transcript.assistant (deltas)
  S->>S: Kokoro TTS on final text
  S-->>P: audio URL
  P->>P: pause wake word, play audio, resume
```

### Deck voice states

```mermaid
stateDiagram-v2
  [*] --> Idle
  Idle --> Listening: wake word
  Listening --> Thinking: VAD end / 15s cap
  Listening --> Idle: no speech 5s
  Thinking --> Speaking: audio ready
  Thinking --> Idle: error (show toast)
  Speaking --> Idle: playback ends
  Idle --> Speaking: notification with speak=true
```

---

## Output Structure

```text
moggr/
  server/                 # FastAPI backend (Python, uv)
    pyproject.toml
    moggr/
      app.py              # routes, auth, SSE
      auth.py
      events.py           # in-process pub/sub → SSE
      hermes.py           # Hermes API client
      voice.py            # STT + TTS
      spotify.py
      mac_bridge.py       # WS hub for the Mac companion
      calendar_feed.py
      weather.py
      mcp_tools.py        # MCP server mounted on the app
    tests/
  deck/                   # Vite + TS PWA
    index.html
    public/manifest.webmanifest
    src/{main,api,wake,voice,panels}.ts
    src/__tests__/
  mac/                    # companion daemon (Python)
    moggr_mac/{companion,actions}.py
    com.moggr.companion.plist
    tests/
  deploy/
    Caddyfile
    systemd/{hermes-gateway,moggr-server}.service
    hermes/config.yaml.example
    env.example
    phone-setup.md
  docs/plans/
```

---

## Implementation Units

### Phase 0 — Droplet and agent

### U1. Provision droplet and base hardening

- **Goal:** Create `hermes-desk` and make it a safe host for Hermes and moggr.
- **Requirements:** R1, R2, R4
- **Dependencies:** none
- **Files:** `deploy/env.example`, `deploy/Caddyfile`, `deploy/README.md`
- **Approach:** Create the droplet with doctl: Ubuntu LTS, `c-8` size in blr1, SSH key 54431808, tag `moggr`. Do not touch `vidhu` or `edge-city`. Create a non-root `hermes` user and turn on the DO cloud firewall (22 from user IP if feasible, 80/443 open). Enable unattended-upgrades and install Caddy. The user adds a Cloudflare A record `hermes` → droplet IP (DNS-only) before TLS is issued.
- **Test expectation:** none -- infrastructure provisioning.
- **Verification:** `https://moggr.example.com` serves a Caddy placeholder with a valid certificate; only 22/80/443 are reachable.

### U2. Install and configure Hermes Agent

- **Goal:** Run Hermes as a systemd service with the decided model routing and the API server on loopback.
- **Requirements:** R1, R3, R4
- **Dependencies:** U1
- **Files:** `deploy/systemd/hermes-gateway.service`, `deploy/hermes/config.yaml.example`
- **Approach:** Install via the official installer as the `hermes` user. Set the following in `config.yaml`:
  - `model.provider: anthropic`, `model.default: claude-haiku-5-5`
  - `delegation` set to Sonnet 5.5
  - `fallback_providers` set to deepseek-flash
  - `cron.model` set to Haiku
  - `gateway.api_server` with `host: 127.0.0.1` and a 32+ char key
  
  `ANTHROPIC_API_KEY` and `DEEPSEEK_API_KEY` go in `~/.hermes/.env` (0600), collected via the secure secret prompt. Enable prompt caching if Hermes exposes a toggle.
- **Test expectation:** none -- configuration. Behavior is checked in Verification.
- **Verification:**
  - `GET 127.0.0.1:8642/health` returns ok.
  - An authenticated chat-completions call answers with Haiku.
  - Temporarily breaking the Anthropic key makes the next turn answer via DeepSeek.
  - Hermes restarts after a droplet reboot.

### Phase 1 — Deck shell and Spotify

### U3. moggr-server skeleton: auth, events, Hermes proxy

- **Goal:** Backend that serves the deck, enforces device auth, streams events, and relays chat to Hermes.
- **Requirements:** R2, R4, R10
- **Dependencies:** U2
- **Files:** `server/pyproject.toml`, `server/moggr/app.py`, `server/moggr/auth.py`, `server/moggr/events.py`, `server/moggr/hermes.py`, `deploy/systemd/moggr-server.service`, `server/tests/test_auth.py`, `server/tests/test_hermes.py`, `server/tests/test_events.py`
- **Approach:**
  - **Auth:** `/pair?code=` swaps a single-use code (from env or CLI) for a signed device token cookie.
  - **Events:** `/events` is an SSE stream fed by an in-process pub/sub.
  - **Chat:** `/chat` posts text to Hermes `/v1/responses` with `conversation=desk` and `X-Hermes-Session-Key: desk`. It streams deltas out as SSE `transcript.*` events.
  - **Deployment:** serves the built deck as static files on 127.0.0.1:8000, with Caddy reverse-proxying to it.
- **Patterns to follow:** Hermes API server docs (Responses + SSE `: keepalive` lines must be skipped).
- **Test scenarios:**
  - **Pairing:**
    - A valid pairing code sets the cookie, and reusing the same code fails with 401.
    - Any `/api/*`, `/events`, or `/voice` request without a cookie returns 401. `/pair` and the health check remain public.
    - A tampered cookie signature returns 401.
  - **Chat relay:**
    - `/chat` with a mocked Hermes stream emits ordered `transcript.assistant` deltas and a final `done` event.
    - SSE parsing ignores `: keepalive` comment lines.
    - Hermes 5xx or a timeout emits a `transcript.error` event, and the server stays up.
  - **Event fan-out:** two SSE subscribers both receive a published event.
- **Verification:** After pairing, the phone browser can type a message and see Hermes' streamed answer.

### U4. Deck PWA shell with clock, weather, transcript

- **Goal:** Landscape fullscreen deck with the base panels and a text input fallback.
- **Requirements:** R5, R6, R10
- **Dependencies:** U3
- **Files:**
  - `deck/index.html`, `deck/public/manifest.webmanifest`
  - `deck/src/main.ts`, `deck/src/api.ts`, `deck/src/panels.ts`
  - `server/moggr/weather.py`
  - `deck/src/__tests__/panels.test.ts`, `server/tests/test_weather.py`
- **Approach:**
  - **Manifest:** `display: fullscreen`, `orientation: landscape`.
  - **Screen and connection:** a Screen Wake Lock is re-acquired on visibility change. EventSource reconnects with backoff.
  - **Layout:** a grid of panels: clock, weather, calendar placeholder, Spotify placeholder, transcript, notifications.
  - **Weather:** `weather.py` fetches Open-Meteo for configured lat/lon, cached for 10 minutes.
  - **Styling:** dark, high-contrast, and legible from about 1 m.
- **Test scenarios:**
  - **Clock:** renders local time and updates on the minute boundary.
  - **Weather:**
    - The panel shows a stale indicator when data is older than 30 minutes.
    - `weather.py` maps an Open-Meteo response to the panel shape.
    - An upstream failure returns the last cached value rather than an error.
  - **Transcript:** appends user and assistant events in order and caps history at 50 entries.
- **Verification:** Installed as a PWA on the phone, the deck opens fullscreen in landscape with live clock and weather.

### U5. Spotify integration (deck + agent tools)

- **Goal:** Deck controls and Hermes tools that drive Spotify playback on the Mac.
- **Requirements:** R7, R11
- **Dependencies:** U3, U4
- **Files:** `server/moggr/spotify.py`, `server/moggr/mcp_tools.py`, `deck/src/panels.ts`, `server/tests/test_spotify.py`, `server/tests/test_mcp_tools.py`
- **Approach:**
  - **Auth:** the user creates a Spotify developer app with redirect `https://moggr.example.com/spotify/callback`. Authorization Code flow with scopes for playback state, modify, and read. The refresh token is persisted server-side (0600 file) and access tokens auto-refresh.
  - **Device targeting:** resolve the target device by configured name (the Mac). If it is inactive, transfer playback to it before playing.
  - **Deck:** polls now-playing every 5 s while visible and shows playlist buttons from a configured list.
  - **MCP:** mounts at `/mcp` (Streamable HTTP, bearer token) with `spotify_search_play(query, type)`, `spotify_control(action)`, `spotify_now_playing()`. Register it in Hermes `mcp_servers` as `moggr` with `url: http://127.0.0.1:8000/mcp`.
- **Test scenarios:**
  - **Token refresh:** an expired access token triggers a refresh and retries once. A refresh failure surfaces a "reconnect Spotify" state instead of looping.
  - **Device targeting:** `play` with the Mac device inactive calls transfer-playback first, then play. With no Mac device listed, the tool returns a clear error message ("open Spotify on the Mac").
  - **Search and play:** `spotify_search_play("lo-fi beats", playlist)` picks the top playlist result and starts it on the Mac device.
  - **Error mapping:** 429 respects Retry-After, and a 403 for a non-Premium action is mapped to a readable error.
  - **MCP auth:** an MCP request without the bearer token is rejected.
- **Verification:**
  - Tapping next on the deck changes the song on the Mac speakers.
  - Typing "play some lo-fi" to Hermes starts a lo-fi playlist on the Mac.

### Phase 2 — Voice

### U6. Server STT and TTS

- **Goal:** Transcribe uploaded utterances and synthesize replies on the droplet.
- **Requirements:** R9
- **Dependencies:** U3
- **Files:** `server/moggr/voice.py`, `server/moggr/app.py`, `server/tests/test_voice.py`
- **Approach:**
  - **Models:** load faster-whisper `large-v3-turbo` (int8, language auto with an English bias) and Kokoro once at startup.
  - **`/voice`:**
    - Accepts webm/opus or wav up to 20 s.
    - Transcribes the audio.
    - Publishes `transcript.user`.
    - Runs the same Hermes relay as `/chat`.
    - Synthesizes the final text to an audio file served from a short-lived URL.
  - **Concurrency:** serialize STT with a lock so 8 cores aren't contended. Log per-stage timings.
- **Test scenarios:**
  - **Happy path:** a fixture wav of "what time is it" yields text containing "time", and the response includes a playable audio URL.
  - **Empty or silent audio:** returns `no_speech` without calling Hermes.
  - **Upload validation:** a payload over the size or duration limit is rejected with 413.
  - **TTS failure:** a TTS exception still returns the text reply, with `audio: null`.
  - **Timing log:** each turn logs the STT, LLM, and TTS durations.
- **Verification:** Measured STT time for a 5 s clip is recorded. If it exceeds 2.5 s, switch the model per KTD and re-measure.

### U7. Deck wake word, VAD, and playback

- **Goal:** Hands-free voice loop in the browser.
- **Requirements:** R8, R9, R10
- **Dependencies:** U4, U6
- **Files:** `deck/src/wake.ts`, `deck/src/voice.ts`, `deck/src/main.ts`, `deck/src/__tests__/voice-state.test.ts`
- **Approach:**
  - **Libraries and assets:** openWakeWord WASM with the bundled `hey_jarvis` model and Silero VAD. Model and ONNX/WASM assets are self-hosted from `deck/public/`.
  - **Audio:** the mic stream is shared between the two libraries.
  - **States:** follow the state diagram. Listening caps at 15 s, and no speech within 5 s returns to idle.
  - **Feedback:** on wake, play a short chime and show the listening state.
  - **Echo protection:** wake detection is suspended during playback.
  - **Sensitivity:** threshold is configurable from the deck settings.
- **Execution note:** Implement the voice state machine as a pure reducer test-first; the audio libraries wrap around it.
- **Test scenarios:**
  - **Idle → Listening:** Idle + wake event → Listening, and recording starts.
  - **End of speech:** Listening + VAD end → Thinking, and the upload is sent.
  - **No speech:** Listening + 5 s without speech → Idle, and no upload is sent.
  - **Wake suppressed:** a wake event in Speaking or Thinking is ignored.
  - **Error recovery:** Thinking + error → Idle with an error toast, and wake listening resumes.
  - **Mic permission denied:** the deck shows a persistent "mic blocked" banner and keeps text input working.
- **Verification:** From about 1.5 m away, "hey jarvis, what's the weather" gets a spoken answer on the phone without touching it. False wakes over a 1-hour idle period with music playing are noted.

### Phase 3 — Mac control

### U8. Mac bridge on the server

- **Goal:** Accept the Mac companion's connection and expose its actions to the deck and Hermes.
- **Requirements:** R11, R12
- **Dependencies:** U3, U5
- **Files:** `server/moggr/mac_bridge.py`, `server/moggr/mcp_tools.py`, `server/tests/test_mac_bridge.py`
- **Approach:**
  - **Connection:** `/mac` WebSocket with token auth. A single active companion is allowed, and a newer connection replaces the old one.
  - **Commands:** sent with an id; the bridge awaits the ack with a 5 s timeout.
  - **Allowlist:** shared with the companion; `mac_control(action, args)` validates against it.
  - **Status:** the deck gets a `mac.status` event (online/offline).
- **Test scenarios:**
  - **Happy path:** a valid action is forwarded and the ack result is returned to the caller.
  - **Validation:** an action not in the allowlist is rejected server-side before sending.
  - **Offline:** with the companion offline, `mac_control` returns "Mac is offline" quickly.
  - **Timeout:** no ack within 5 s returns a timeout error, and a late ack is ignored.
  - **Auth:** a wrong token is closed with policy violation.
  - **Reconnect:** a second connection replaces the first, and pending commands on the old one fail cleanly.
- **Verification:** With a fake companion, the deck shows Mac online/offline and Hermes tool calls round-trip.

### U9. Mac companion daemon

- **Goal:** launchd agent on the Mac that executes allowlisted actions.
- **Requirements:** R12
- **Dependencies:** U8
- **Files:** `mac/moggr_mac/companion.py`, `mac/moggr_mac/actions.py`, `mac/com.moggr.companion.plist`, `mac/tests/test_actions.py`
- **Approach:**
  - **Connection:** outbound WSS with reconnect backoff (1 s → 60 s).
  - **Actions:**
    - `volume_set`, `volume_step`, `mute_toggle`
    - `media` (play/pause/next/prev via Spotify AppleScript)
    - `open_app` (from a configured app allowlist)
    - `lock_screen`, `display_sleep`
    - `run_shortcut` (from a configured shortcut allowlist, e.g. "Focus On", "Focus Off")
  - **Execution safety:** each action maps to a fixed argv for `osascript` or `shortcuts`; arguments are never interpolated into a shell. The token lives in `~/.config/moggr/env` (0600).
- **Test scenarios:**
  - **Argument mapping:** `volume_set(150)` clamps to 100, and `volume_set("x")` is rejected.
  - **App allowlist:** `open_app("Terminal")` is rejected when it isn't in the allowlist, and `open_app("Spotify")` produces the expected fixed argv.
  - **Injection safety:** `run_shortcut` with a name containing quotes or `;` is rejected unless it exactly matches the allowlist.
  - **Unknown actions:** an unknown action returns an error ack, not an exception.
  - **Reconnect:** a dropped socket reconnects with increasing delay.
- **Verification:**
  - "hey jarvis, turn volume to 30" changes the Mac volume.
  - The deck's Mac buttons work.
  - The companion survives logout/login via launchd.

### U10. Mac control panel on the deck

- **Goal:** Stream-Deck-style buttons for Mac actions.
- **Requirements:** R11
- **Dependencies:** U8
- **Files:** `deck/src/panels.ts`, `deck/src/__tests__/panels.test.ts`
- **Approach:** A grid of large buttons from a server-provided config (label, icon, action, args). Buttons are disabled while the Mac is offline. A brief pressed/ok/error state shows per button.
- **Test scenarios:**
  - **Offline:** buttons render disabled when `mac.status` is offline.
  - **Ack feedback:** a press shows a pending state, then ok or error from the ack.
- **Verification:** Every configured button triggers its Mac action from the phone.

### Phase 4 — Proactive

### U11. Calendar feed and deck notifications

- **Goal:** Show upcoming events and give Hermes a channel to push to the deck.
- **Requirements:** R6, R11, R13
- **Dependencies:** U5
- **Files:** `server/moggr/calendar_feed.py`, `server/moggr/mcp_tools.py`, `deck/src/panels.ts`, `server/tests/test_calendar.py`, `server/tests/test_notify.py`
- **Approach:**
  - **Calendar:** fetch the Google Calendar secret iCal URL every 5 minutes and expand recurring events for the next 48 h. The deck panel shows the next 3 events.
  - **MCP tools:**
    - `calendar_upcoming(hours)`
    - `weather_now()`
    - `notify_deck(title, body, speak)`, which publishes a `notification` SSE event, and the deck speaks it via TTS when `speak` is true and not in quiet hours.
- **Test scenarios:**
  - **Recurrence:** a recurring weekly event expands into the 48 h window correctly across a timezone/DST boundary.
  - **All-day events:** shown as all-day and not as midnight.
  - **Feed failure:** an unreachable iCal URL keeps the last good data and flags it stale.
  - **Notifications:**
    - `notify_deck` with `speak=true` emits an event carrying an audio URL.
    - During quiet hours, the event is emitted without audio.
    - Notifications persist the last 20 so a reconnecting deck can backfill.
- **Verification:**
  - The calendar panel matches Google Calendar.
  - Asking Hermes "notify me 'test'" pops a spoken toast on the deck.

### U12. Cron jobs: morning briefing and reminders

- **Goal:** Proactive, spoken briefings and natural-language reminders.
- **Requirements:** R13
- **Dependencies:** U11
- **Files:** `deploy/hermes/config.yaml.example`, `deploy/README.md`
- **Approach:**
  - **Morning briefing:** a Hermes cron job on weekdays at a user-chosen time, `deliver: local`. Its prompt tells the agent to gather weather and calendar via tools and call `mcp_moggr_notify_deck(speak=true)`.
  - **Reminders:** a standing instruction in the desk persona (Hermes context/persona file) says reminders must be created as cron jobs whose prompt calls `notify_deck`.
- **Test expectation:** none -- Hermes configuration and prompting. Behavior is checked in Verification.
- **Verification:**
  - "Hey jarvis, remind me in 2 minutes to stretch" produces a spoken deck notification about 2 minutes later.
  - The briefing fires at the scheduled time.

### Phase 5 — Polish

### U13. Phone kiosk setup

- **Goal:** Make the phone a dependable always-on appliance.
- **Requirements:** R5
- **Dependencies:** U4
- **Files:** `deploy/phone-setup.md`
- **Approach:**
  - **Display:** via adb, set `stay_on_while_plugged_in` and a long screen timeout.
  - **Battery:** exempt Chrome from battery optimization.
  - **Kiosk:** install the PWA, enable screen pinning, and grant the site a persistent mic permission.
  - **Charging:** consider a battery-protect charge limit if the Moto firmware offers one, since the phone is always on charge.
  - Document the steps so they're repeatable after a reset.
- **Test expectation:** none -- device configuration.
- **Verification:** The deck runs 24 h untouched with the screen on and reconnects by itself after a Wi-Fi drop.

### U14. Custom wake word and optional Telegram

- **Goal:** Replace "hey jarvis" with a custom phrase and, optionally, reach Hermes away from the desk.
- **Requirements:** R8
- **Dependencies:** U7
- **Files:** `deck/public/models/`, `deck/src/wake.ts`, `deploy/README.md`
- **Approach:**
  - **Wake word:** train "hey hermes" (or another phrase the user chooses) with the openWakeWord training notebook, export ONNX, and swap the model behind a config flag.
  - **Telegram:** enable the Hermes Telegram gateway only if the user wants it.
- **Test scenarios:** the wake module loads the configured model file and falls back to `hey_jarvis` if the file is missing.
- **Verification:** The custom phrase triggers reliably from desk distance, with false wakes no worse than in U7.

---

## System-Wide Impact

- **Security surface:** Hermes has terminal access on the droplet. Only `moggr-server` holds its key, and Hermes runs as an unprivileged `hermes` user. The deck cookie, MCP bearer token, and Mac token are separate secrets so each can be rotated on its own.
- **Spend:** the droplet uses about $168/mo of Hatch credit (~$600 through Feb 2027). Haiku turns are fractions of a cent, so expect under $10/mo against the $199 Devesh-org Claude credits. Monitor in the Console.
- **Mac:** the companion can lock the screen and open apps but nothing outside the allowlist.

---

## Risks & Dependencies

| Risk | Mitigation |
|---|---|
| CPU STT too slow for a natural turn | Measure in U6; step down to distil/small model; streaming TTS is deferred work |
| Wake-word false triggers from music on Mac speakers | Tunable threshold; suppress during playback; custom phrase in U14 |
| Chrome suspends mic if deck backgrounds or screen sleeps | Kiosk pinning, wake lock, stay-on (U13); screen-off listening is out of scope |
| Spotify dev-mode limits or policy changes | Single-user app; app owner is Premium; map 403s to clear errors |
| Hermes API or config keys differ from docs used here | Verify against installed version in U2 before wiring U3 |
| Cron jobs created via API session can't use delivery | Design routes notifications through the `notify_deck` tool, not delivery |
| Hatch credits expire 2027-02-27 | Decide before then: snapshot and resize down, or move billing |
| LoveGPT org auto-reload charges card | Use only the Devesh-org key |

**External dependencies the user provides:** Cloudflare A record, Claude API key (Devesh org), DeepSeek key, Spotify developer app (client ID/secret), Google Calendar secret iCal URL, home lat/lon for weather.

---

## Open Questions

### Deferred to Implementation

- Exact Hermes persona/context file location for standing instructions; confirm on the installed version.
- Whether Hermes exposes an explicit prompt-caching toggle for Anthropic or caches by default.
- Kokoro voice choice; pick by ear during U6.

---

## Sources & Research

- Hermes API server (endpoints, `/v1/responses`, session headers, auth, CORS): https://hermes-agent.nousresearch.com/docs/user-guide/features/api-server
- Hermes cron (delivery targets, no HTTP delivery, api_server limitation): https://hermes-agent.nousresearch.com/docs/user-guide/features/cron
- Hermes MCP config (`mcp_servers`, `url`/`headers`, tool naming): https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp
- Hermes fallback providers and `delegation`/`cron` model keys: https://hermes-agent.nousresearch.com/docs/user-guide/features/fallback-providers
- Hermes on Termux lacks voice extras (why the agent is not on the phone): https://hermes-agent.nousresearch.com/docs/getting-started/termux
- openWakeWord in the browser: https://deepcorelabs.com/open-wake-word-on-the-web
- DeepSeek V4 Flash pricing and peak/off-peak: https://www.nxcode.io/resources/news/deepseek-api-pricing-complete-guide-2026
- DO Hatch credit exclusions (GPU, inference): https://guptadeepak.com/startup-offers/programs/digitalocean-hatch
