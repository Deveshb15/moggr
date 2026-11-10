---
title: "feat: moggr — CarPlay-style desk OS with a Hermes agent"
type: feat
status: active
date: 2026-11-10
---

# feat: moggr — CarPlay-style desk OS with a Hermes agent

## Summary

Turn a spare Moto g40 fusion into a dedicated, always-on landscape "desk OS": a native Android launcher that replaces the home screen with a CarPlay-style grid of full-screen apps (Music, Clock, Hermes, Dashboard, Weather, Calendar, Mac) plus a dock that can also open real Android apps. A Hermes Agent on a DigitalOcean droplet powers voice, Spotify control on the Mac, briefings and Mac actions. Delivery is phased so each phase is usable on its own.

## Problem Frame

The user wants an extra screen on the desk that feels like CarPlay: a home grid, big touch targets, apps opened full-screen, a wake word that works anywhere, and Spotify playing on the Mac speakers. A browser tab can't be the home screen, gets killed by Android, and loses the mic when another app is open, so the shell must be a native launcher. The agent can't run on the phone (no Android Whisper wheels, background killing). DO Hatch credits ($4,546, expire 2027-02-27) cover CPU droplets but not GPUs or DO inference, and model spend must stay low.

---

## Requirements

**Platform**
- R1. Hermes Agent runs 24/7 on droplet `hermes-desk` and survives reboots.
- R2. Everything is served over HTTPS at `moggr.example.com`; nothing that can run tools is reachable without auth.
- R3. Primary model is Claude Haiku 5.5, delegated/hard work uses Claude Sonnet 5.5, and DeepSeek Flash is the automatic fallback.
- R4. Secrets live only in droplet/Mac env files with 0600 perms, never in the repo.

**Desk OS (launcher)**
- R5. The phone boots straight into moggr as its default Home, in landscape, immersive, with the screen kept on while charging.
- R14. A home grid shows the moggr apps (Music, Clock, Zoro, Dashboard, Weather, World Clock, Focus, Apps) as large tiles; each opens full-screen and returns home via the dock, a swipe, or Android back.
- R15. A persistent left dock shows the time, the now-playing app, Hermes, and Home, like the CarPlay dock.
- R16. The dock and an "Apps" tile can launch installed Android apps (e.g. Spotify, YouTube); pressing Home returns to moggr.
- R17. If the droplet is unreachable, the launcher still shows a working clock and a retry state, never a browser error page.
- R18. Visual language is minimal: black background, light text, a single orange accent.

**Apps**
- R6. Dashboard shows time, Spotify, weather and the agent's last reply on one screen (the current deck).
- R7. Music shows full-screen Now Playing with play/pause, next/prev, volume and the user's playlists, acting on the Mac's Spotify Connect device.
- R19. Clock shows full-screen desk-clock skins (Mono, Noir, Sand, Digital, Dots) changed by swiping; World Clock shows Mumbai, New York, London and Dubai like the macOS widget.
- R20. Weather shows Bangalore and Mumbai with the next hours. Calendar and Mac screens were dropped by the user; Focus (Pomodoro) replaced them.

**Voice and agent**
- R8. Saying the agent's name, "Zoro", starts listening from any screen, including while another Android app is open.
- R9. Speech is transcribed on the droplet, answered by Hermes, and the reply is spoken on the phone.
- R10. The Hermes app shows a transcript of what was heard and answered, with a text input fallback.
- R11. Hermes can search and play Spotify, read the calendar and weather, control the Mac, and post to the desk.

**Mac and proactive**
- R12. The Mac companion executes only allowlisted actions and connects outbound only; the Mac app exposes them as big buttons.
- R13. Hermes cron jobs (morning briefing, user-created reminders) surface on the desk and are spoken aloud.

---

## Scope Boundaries

- No device-owner lock-task mode; the phone keeps its Google account, and being the default Home is enough.
- moggr does not embed or redraw other Android apps' UI. It launches them, like CarPlay launching a third-party app.
- No self-hosted LLM and no GPU droplet.
- No arbitrary shell from the Mac companion.
- Calendar is read-only.

### Deferred to Follow-Up Work

- Telegram gateway for away-from-desk use.
- Streaming sentence-by-sentence TTS and barge-in.
- Calendar write access.
- Play Store distribution or auto-update of the APK (sideloaded over adb for now).
- Custom wake word training (U14).

---

## Key Technical Decisions

**Shell**
- **Thin native launcher + web OS shell.** A small Kotlin app declares the `HOME` intent, runs immersive landscape with keep-screen-on, and hosts one WebView that loads `https://moggr.example.com`. All app screens are web views served by moggr-server. UI updates ship by redeploying the droplet, with no APK reinstall, and the existing deck code is reused.
- **Native code only for OS-level jobs.** These are: being Home, launching/listing Android apps, back/home handling, the wake-word mic service, and the offline fallback. Everything visual stays in the web shell.
- **Origin-locked JS bridge.** The WebView exposes a `moggr` bridge (launch app, list apps, haptic, voice state) only when the top-level URL's origin is `https://moggr.example.com`. Navigation to any other origin opens in an external browser instead of the WebView.
- **Hash router in the web shell, no framework.** Routes are `#/home`, `#/music`, `#/clock`, `#/hermes`, `#/dash`, `#/weather`, `#/calendar`, `#/mac`. Android back maps to router back, and back on `#/home` is ignored, so the launcher can't be exited.
- **Device auth unchanged.** The WebView keeps the paired cookie via `CookieManager` (persisted). The native voice service reads the same cookie for `/voice` uploads, so there's one identity per device.

**Agent and models**
- **Hermes stays stock; moggr extends it through MCP.** Spotify, Mac, calendar, weather and `notify_deck` tools are served by moggr-server's MCP endpoint (`mcp_moggr_*`). The endpoint is loopback-only, bearer-protected, and blocked at Caddy.
- **The browser never talks to Hermes directly.** Only moggr-server holds `API_SERVER_KEY` and calls `/v1/responses` with `conversation=desk`.
- **Model routing uses Hermes config.** `model.default: claude-haiku-5-5` (anthropic), `delegation.model: claude-sonnet-5-5`, `fallback_providers: deepseek-flash`, prompt cache TTL 1h. Calls use the "Devesh" Console org key only.
- **Cron notifications go through the `notify_deck` tool, not cron delivery.** Hermes cron has no HTTP delivery target.

**Voice**
- **Tap-to-talk lives in the web shell.** The dock orb records via `getUserMedia` (the launcher grants the mic to moggr's own origin only), ends on silence, posts raw opus to `/api/voice`, and plays the reply sentence by sentence from `/api/speak`.
- **Spotify ducks while Zoro listens and speaks.** Music drops to 20% and is restored afterwards unless the volume changed mid-turn; without this, music from the Mac speakers drowns out speech.
- **Wake word is Picovoice Porcupine with a custom "Zoro" keyword, running natively.** On detection the launcher releases the mic and calls `window.moggr.wake()`, reusing the same voice path. Chosen over openWakeWord for accuracy and zero training; needs the user's free AccessKey and `.ppn` file.
- **STT and TTS stay on the droplet.** Measured on `c-4`: `large-v3-turbo` took 7 s for a 5 s clip, so STT uses `small.en` (≈1.8 s) with a vocabulary prompt; Kokoro (≈2.4x real time) synthesizes the first sentence first.

**Integrations**
- **Spotify uses the Web API with the server as a confidential client.** It targets the Mac's Connect device, and Spotify-owned editorial playlists are skipped in search.
- **The Mac companion dials out over WebSocket.** It uses a strict allowlist with fixed argv and no shell.
- **Calendar comes from Google's secret iCal URL; weather comes from Open-Meteo.** Neither needs OAuth or keys.

---

## High-Level Technical Design

### Components

```mermaid
flowchart LR
  subgraph Phone["Moto g40 — moggr launcher (default Home)"]
    Act[HomeActivity: immersive, keep-on]
    WV[WebView: web OS shell]
    Bridge[JS bridge: launch/list apps, back, haptic]
    Wake[VoiceService: wake word + VAD + playback]
    Off[offline.html fallback]
    Act --> WV --> Bridge
    Act --> Off
  end
  Other[Android apps: Spotify, YouTube]
  subgraph Droplet["hermes-desk"]
    Caddy[Caddy TLS]
    MS[moggr-server]
    STT[faster-whisper]
    TTS[Kokoro]
    Hermes[Hermes :8642 loopback]
  end
  subgraph Mac
    Comp[moggr-mac companion]
    Spot[Spotify = Connect device]
  end
  Bridge -- startActivity --> Other
  WV -- HTTPS + cookie + SSE --> Caddy --> MS
  Wake -- POST /voice + cookie --> Caddy
  MS --> STT & TTS
  MS -- Bearer --> Hermes -- MCP --> MS
  Comp -- outbound WSS --> Caddy
  MS -- Spotify Web API --> Spot
```

### Web OS shell navigation

```mermaid
stateDiagram-v2
  [*] --> Home
  Home --> App: tap tile / dock icon
  App --> Home: dock Home / swipe right / Android back
  Home --> Home: Android back (ignored)
  Home --> AndroidApp: dock or Apps tile → bridge.launch(pkg)
  AndroidApp --> Home: Android Home button (moggr is Home)
  App --> Hermes: wake word (any screen)
  AndroidApp --> Hermes: wake word brings moggr to front
```

### Voice turn

```mermaid
sequenceDiagram
  participant V as VoiceService (native)
  participant W as Web shell
  participant S as moggr-server
  participant H as Hermes
  V->>V: wake word → chime, record until VAD silence
  V->>W: voice state "listening" (bridge event)
  V->>S: POST /voice (audio, device cookie)
  S->>S: faster-whisper → text
  S-->>W: SSE transcript.user
  S->>H: /v1/responses (conversation=desk)
  H-->>S: streamed text (+ MCP tool calls)
  S-->>W: SSE transcript.delta / done
  S-->>V: {text, audio_url}
  V->>V: pause wake, play audio, resume
```

### Home layout (directional)

```text
┌────┬──────────────────────────────────────────────┐
│12:42│   ╭─────╮  ╭─────╮  ╭─────╮  ╭─────╮        │
│    │   │  ♫  │  │  ◷  │  │  ✦  │  │  ▦  │        │
│ ♫  │   │Music│  │Clock│  │Hermes│ │Dash │        │
│ ✦  │   ╰─────╯  ╰─────╯  ╰─────╯  ╰─────╯        │
│ ▶  │   ╭─────╮  ╭─────╮  ╭─────╮  ╭─────╮        │
│    │   │  ☁  │  │  ▤  │  │  ⌘  │  │  ⋯  │        │
│ ⌂  │   │Wthr │  │ Cal │  │ Mac │  │Apps │        │
└────┴──────────────────────────────────────────────┘
dock: time · now-playing · Hermes · pinned Android app · Home
```

---

## Output Structure

```text
moggr/
  server/                 # FastAPI backend (shipped in Phase 1)
  deck/                   # web OS shell, served by moggr-server
    index.html  style.css  app.js        # shell + router + dock
    apps/{home,music,clock,hermes,dash,weather,calendar,mac}.js
    app.test.mjs
  android/                # native launcher (Kotlin, Gradle wrapper)
    settings.gradle.kts  build.gradle.kts  gradlew
    app/src/main/
      AndroidManifest.xml
      java/fun/devesh/moggr/{HomeActivity,Bridge,VoiceService,WakeWord}.kt
      assets/{offline.html, models/*.onnx}
    app/src/test/java/fun/devesh/moggr/*Test.kt
  mac/                    # companion daemon (Phase 3)
  deploy/
  docs/plans/
```

---

## Implementation Units

### Phase 0 — Droplet and agent (done)

### U1. Provision droplet and base hardening

- **Goal:** Create `hermes-desk` and make it a safe host for Hermes and moggr.
- **Requirements:** R1, R2, R4
- **Dependencies:** none
- **Files:** `deploy/cloud-init.yaml`, `deploy/Caddyfile`, `deploy/README.md`
- **Approach:** `c-4` in blr1 (`c-8` isn't offered there), non-root `hermes` user, ufw 22/80/443, Caddy, swap.
- **Test expectation:** none -- infrastructure provisioning.
- **Verification:** `https://moggr.example.com` serves over valid TLS.

### U2. Install and configure Hermes Agent

- **Goal:** Hermes as a service with the decided model routing and a loopback API.
- **Requirements:** R1, R3, R4
- **Dependencies:** U1
- **Files:** `deploy/hermes/config.yaml.example`, `deploy/README.md`
- **Approach:** Official installer, `hermes gateway install` (user unit, linger), `hermes config set` for models, `fallback_providers` YAML, API key in `~/.hermes/.env`.
- **Test expectation:** none -- configuration.
- **Verification:** Haiku answers; the fallback to DeepSeek works; an unauthenticated request gets 401.

### Phase 1 — Backend, Dashboard, Spotify (shipped)

### U3. moggr-server skeleton: auth, events, Hermes proxy

- **Goal:** A backend that serves the shell, enforces device auth, streams events, and relays chat to Hermes.
- **Requirements:** R2, R4, R10
- **Dependencies:** U2
- **Files:** `server/moggr/app.py`, `server/moggr/auth.py`, `server/moggr/events.py`, `server/moggr/hermes.py`, `server/moggr/pair.py`, `deploy/systemd/moggr-server.service`, `server/tests/test_auth.py`, `server/tests/test_chat.py`
- **Approach:** Single-use 15-minute pairing links, an HMAC device cookie, SSE hub, and `/api/chat` → `/v1/responses` streaming.
- **Test scenarios:** Shipped. Covers pairing single-use and expiry, unpaired 401s, tampered cookie, chat relay order, Hermes failure → `transcript.error`, and the hub fan-out.
- **Verification:** Shipped in commit f8fa414.

### U4. Dashboard app (current deck) with clock, weather, transcript

- **Goal:** The all-in-one screen, kept as the Dashboard app inside the shell.
- **Requirements:** R6, R18, R19, R20
- **Dependencies:** U3
- **Files:** `deck/index.html`, `deck/style.css`, `deck/app.js`, `server/moggr/weather.py`, `deck/app.test.mjs`, `server/tests/test_weather.py`
- **Approach:** Shipped as a single page; U16 moves it under `#/dash`.
- **Test scenarios:** Shipped. Covers zone offsets incl. DST and half-hours, IST-relative labels, weather shaping, cache, and stale-on-failure.
- **Verification:** Shipped in commit f8fa414.

### U5. Spotify integration (deck + agent tools)

- **Goal:** Deck controls and Hermes tools that drive Spotify on the Mac.
- **Requirements:** R7, R11
- **Dependencies:** U3
- **Files:** `server/moggr/spotify.py`, `server/moggr/mcp_tools.py`, `server/tests/test_spotify.py`
- **Approach:** Shipped. Authorization Code flow, device targeting with transfer, and MCP tools registered in Hermes.
- **Test scenarios:** Shipped. Covers 401 refresh-and-retry, transfer-before-play, track vs context URI, no device, editorial-playlist filter, 429, volume clamp, and forged callback state.
- **Verification:** Hermes calls `spotify_now_playing` over MCP. Live playback is pending the user connecting Spotify.

### Phase 2 — Desk OS shell and launcher

### U15. Android toolchain and launcher skeleton

- **Goal:** Install the build toolchain and ship a launcher APK that becomes the phone's Home and loads the web shell.
- **Requirements:** R5, R17, R18
- **Dependencies:** U3
- **Files:**
  - `android/settings.gradle.kts`, `android/build.gradle.kts`, `android/app/build.gradle.kts`, `android/gradle/wrapper/*`
  - `android/app/src/main/AndroidManifest.xml`
  - `android/app/src/main/java/fun/devesh/moggr/HomeActivity.kt`
  - `android/app/src/main/assets/offline.html`
  - `android/README.md`
- **Approach:**
  - **Toolchain:** install JDK 21 (Temurin) and Android cmdline-tools via Homebrew. Use sdkmanager for `platforms;android-35` and `build-tools;35.0.0`, and pin the Gradle wrapper. minSdk 31 (the phone runs Android 12).
  - **Manifest:** `HomeActivity` declares the MAIN/HOME/DEFAULT intent filter, `screenOrientation=sensorLandscape`, `singleTask`, and `stateNotNeeded`.
  - **Activity:** `FLAG_KEEP_SCREEN_ON`, immersive sticky mode, a black window background.
  - **WebView:** JS, DOM storage, and cookies persisted via `CookieManager`.
  - **Offline:** when the main frame fails to load, show `offline.html` (a bundled clock + "reconnecting"), and retry with backoff when connectivity returns.
  - **Install:** `adb install` and set as default Home through the role prompt. Keep stay-awake on via `adb shell settings put global stay_on_while_plugged_in`.
  - **System-wide landscape:** turn off auto-rotate and set a landscape `user_rotation` via adb, so launched Android apps open in landscape too.
- **Test scenarios:**
  - **Home intent:** the manifest declares MAIN/HOME/DEFAULT on `HomeActivity`, checked by a unit test that parses the merged manifest.
  - **Offline fallback:** with the droplet unreachable (airplane mode), the launcher shows the offline clock instead of a WebView error page, then recovers by itself when the network returns.
  - **Rotation:** rotation and process death restore to the shell without a white flash.
- **Verification:**
  - After a reboot the phone lands on moggr, and the Home button always returns to it.
  - The screen stays on while charging.
  - The deck appears with the existing paired cookie (or the pairing page).

### U16. Web OS shell: router, home grid, dock, app frames

- **Goal:** CarPlay-style navigation in the web layer, with the existing deck moved into the Dashboard app.
- **Requirements:** R14, R15, R18, R6
- **Dependencies:** U15
- **Files:** `deck/index.html`, `deck/style.css`, `deck/app.js`, `deck/apps/home.js`, `deck/apps/dash.js`, `deck/app.test.mjs`
- **Approach:**
  - **Router:** a hash router mounts one app view at a time; each app module exports `mount(el)` and `unmount()` so its timers and polls stop when hidden.
  - **Dock:** fixed left, about 72 px wide. It shows the time, the now-playing art (tap → Music), Hermes, one pinned Android app, and Home.
  - **Home grid:** tiles laid out as in the HTD sketch.
  - **Navigation:** a swipe right from the left edge goes Home.
  - **Shared data:** Spotify and weather polling move into one shared store so the dock and apps don't double-poll.
  - **Dashboard:** keeps today's layout, minus its own bottom strip where the dock already covers it.
- **Test scenarios:**
  - **Route mounting:** `#/music` mounts Music and unmounts the previous app. An unknown hash falls back to Home.
  - **Back:** at Home, back returns "handled" so the launcher doesn't exit. In an app, back returns Home.
  - **Shared store:** two subscribers (dock and Music) cause only one Spotify poll per interval.
  - **Polling lifecycle:** unmounting an app clears its intervals (no timers left after 20 route changes).
- **Verification:** On the phone every tile opens full-screen, the dock is always visible, and navigation feels instant (no full page reloads).

### U17. JS bridge: launch and list Android apps, back, haptics

- **Goal:** Let the web shell open real Android apps and hand back/home to the router.
- **Requirements:** R16, R14
- **Dependencies:** U15, U16
- **Files:** `android/app/src/main/java/fun/devesh/moggr/Bridge.kt`, `android/app/src/test/java/fun/devesh/moggr/BridgeTest.kt`, `deck/apps/home.js`
- **Approach:**
  - **Bridge methods:** `launch(pkg)` uses `getLaunchIntentForPackage`; `apps()` returns launchable packages with labels and icons as data URLs, cached; `haptic()`.
  - **Origin lock:** the bridge checks the WebView's current URL origin before every call.
  - **Back:** native back calls `window.moggr.back()` and only falls through if JS reports it unhandled.
  - **Package visibility:** the manifest declares `<queries>` for launcher intents (Android 11+).
  - **Apps tile:** opens a grid built from `apps()`, and pinned packages are stored in localStorage.
- **Test scenarios:**
  - **Launch:** a known package returns true and starts its activity; an unknown package returns false, and the shell shows a toast.
  - **Origin lock:** a call made while the WebView is on another origin is refused.
  - **App list:** `apps()` excludes moggr itself and sorts by label.
- **Verification:** Tapping Spotify in the dock opens the Spotify Android app, and pressing Home comes back to moggr's home grid.

### U19. Music, Clock, Weather and Calendar apps

- **Goal:** The full-screen apps from the v1 set.
- **Requirements:** R7, R19, R20
- **Dependencies:** U16; Calendar data needs U11
- **Files:** `deck/apps/music.js`, `deck/apps/clock.js`, `deck/apps/weather.js`, `deck/apps/calendar.js`, `deck/style.css`, `deck/app.test.mjs`
- **Approach:**
  - **Music:** large art, title, artist, a scrubbable progress bar, big transport controls, volume, and playlists as a horizontal shelf, all reusing the U5 endpoints.
  - **Clock:** two faces, swiped between. One is a large analog face with the orange second hand; the other is the 4-city world clock in the macOS widget style (day/night faces). Mumbai, New York, London and Dubai are config, not hard-coded in the view.
  - **Weather:** Bangalore and Mumbai side by side with current conditions, hi/lo, and the next hours from Open-Meteo `hourly`.
  - **Calendar:** today and tomorrow from `calendar_upcoming`.
- **Test scenarios:**
  - **Clock:** world-clock labels reuse the tested offset math; a face for a city between 18:00 and 06:00 renders as night.
  - **Music:** with nothing playing, it shows the idle state and the playlist shelf still works; with Spotify not connected, it shows the Connect action.
  - **Weather:** a stale response dims the view and shows "updated N min ago".
- **Verification:** Each app looks right on the phone at arm's length, and all controls act on the Mac's Spotify.

### Phase 3 — Voice

### U6. Server STT and TTS

- **Goal:** Transcribe uploaded utterances and synthesize replies on the droplet.
- **Requirements:** R9
- **Dependencies:** U3
- **Files:** `server/moggr/voice.py`, `server/moggr/app.py`, `server/tests/test_voice.py`
- **Approach:**
  - **Models:** faster-whisper `large-v3-turbo` int8 and Kokoro, both loaded once.
  - **`/voice`:** accepts audio up to 20 s, transcribes it, runs the same Hermes relay as `/chat`, and returns `{text, reply, audio_url}`.
  - **Concurrency:** STT is serialized, and per-stage timings are logged.
- **Test scenarios:**
  - **Happy path:** a fixture wav of "what time is it" yields text containing "time", and the response has an audio URL.
  - **Silent audio:** returns `no_speech` without calling Hermes.
  - **Size limit:** an oversize upload gets 413.
  - **TTS failure:** the reply text is still returned, with `audio_url: null`.
- **Verification:** The measured STT time for a 5 s clip is recorded, and the KTD threshold is applied.

### U18. Native wake word and voice service

- **Goal:** Hands-free voice from any screen, including while other Android apps are open.
- **Requirements:** R8, R9, R10
- **Dependencies:** U6, U14, U15
- **Files:**
  - `android/app/src/main/java/fun/devesh/moggr/VoiceService.kt`
  - `android/app/src/main/java/fun/devesh/moggr/WakeWord.kt`
  - `android/app/src/main/assets/models/`
  - `android/app/src/test/java/fun/devesh/moggr/VoiceStateTest.kt`
- **Approach:**
  - **Service:** a foreground service (`microphone` type, persistent low-key notification), started by `HomeActivity` while it's visible, as Android requires for mic services.
  - **Wake detection:** `AudioRecord` at 16 kHz feeds openWakeWord's pipeline on onnxruntime-android. The threshold is configurable.
  - **On wake:** play a chime, bring `HomeActivity` to front on the Hermes app, and record until Silero VAD silence or 15 s.
  - **Upload and playback:** POST to `/voice` with the WebView's cookie, then play `audio_url` with wake detection suspended during playback.
  - **UI state:** voice state changes are pushed to the shell through the bridge.
- **Execution note:** Implement the voice state machine as a pure Kotlin class test-first; audio and ONNX wrap around it.
- **Test scenarios:**
  - **Listening:** Idle + wake → Listening, and recording starts.
  - **Thinking:** Listening + VAD end → Thinking, and one upload is sent.
  - **Timeout:** Listening + 5 s with no speech → Idle, and no upload.
  - **Ignored wake:** a wake during Thinking or Speaking is ignored.
  - **Error:** Thinking + error → Idle; the shell shows an error and wake resumes.
  - **Mic permission denied:** the shell shows a persistent "mic blocked" state and the text input still works.
- **Verification:**
  - With YouTube open on the phone, "hey jarvis, next song" skips the track on the Mac and is answered aloud.
  - False wakes over 1 hour of music are noted, and the threshold is tuned.

### Phase 4 — Mac control

### U8. Mac bridge on the server

- **Goal:** Accept the Mac companion's connection and expose its actions to the shell and Hermes.
- **Requirements:** R11, R12
- **Dependencies:** U3
- **Files:** `server/moggr/mac_bridge.py`, `server/moggr/mcp_tools.py`, `server/tests/test_mac_bridge.py`
- **Approach:**
  - **Connection:** `/mac` WebSocket with its own token, a single active companion, and id-tagged commands with a 5 s ack timeout.
  - **Allowlist and status:** the allowlist is shared with the companion, and a `mac.status` event goes out over SSE.
- **Test scenarios:**
  - **Happy path:** a valid action is forwarded and the ack is returned.
  - **Rejection:** a non-allowlisted action is rejected before it's sent.
  - **Offline:** with the Mac offline, the caller gets a fast "Mac is offline".
  - **Timeout:** an ack after 5 s → error, and a late ack is ignored.
  - **Auth:** a wrong token gets a policy-violation close.
  - **Reconnect:** a second connection replaces the first, and its pending commands fail cleanly.
- **Verification:** With a fake companion, Hermes tool calls round-trip and the shell shows online/offline.

### U9. Mac companion daemon

- **Goal:** A launchd agent on the Mac that executes allowlisted actions.
- **Requirements:** R12
- **Dependencies:** U8
- **Files:** `mac/moggr_mac/companion.py`, `mac/moggr_mac/actions.py`, `mac/com.moggr.companion.plist`, `mac/tests/test_actions.py`
- **Approach:**
  - **Connection:** outbound WSS with 1 s → 60 s backoff.
  - **Actions:** volume, mute, media keys, open app (allowlist), lock and display sleep, and `shortcuts run` (allowlist).
  - **Safety:** fixed argv for every action, and the token lives in a 0600 file.
- **Test scenarios:**
  - **Volume:** `volume_set(150)` clamps to 100; a non-number is rejected.
  - **Open app:** an app not in the allowlist is rejected; an allowed one produces the expected argv.
  - **Shortcut injection:** a shortcut name containing quotes or `;` that doesn't exactly match the allowlist is rejected.
  - **Unknown action:** returns an error ack.
  - **Reconnect:** a dropped socket reconnects with increasing delay.
- **Verification:** "hey jarvis, volume 30" changes the Mac volume, and the companion survives logout.

### U10. Mac app in the shell

- **Goal:** Stream-Deck-style buttons for Mac actions.
- **Requirements:** R12
- **Dependencies:** U8, U16
- **Files:** `deck/apps/mac.js`, `deck/app.test.mjs`
- **Approach:** A grid of large buttons from server config; buttons are disabled while the Mac is offline, and each shows pending/ok/error from its ack.
- **Test scenarios:**
  - **Offline:** buttons render disabled.
  - **Feedback:** a press shows pending, then ok or error.
- **Verification:** Every configured button triggers its Mac action from the phone.

### Phase 5 — Proactive

### U11. Calendar feed and desk notifications

- **Goal:** Upcoming events, and a channel for Hermes to push to the desk.
- **Requirements:** R11, R13, R20
- **Dependencies:** U5
- **Files:** `server/moggr/calendar_feed.py`, `server/moggr/mcp_tools.py`, `server/tests/test_calendar.py`, `server/tests/test_notify.py`
- **Approach:**
  - **Calendar:** the secret iCal URL is refetched every 5 minutes, with recurring events expanded for the next 48 h.
  - **MCP tools:** `calendar_upcoming`, `weather_now`, and `notify_deck(title, body, speak)`. Notifications appear as a banner over any app, and the native service speaks them when `speak` is set and it's outside quiet hours.
- **Test scenarios:**
  - **Recurring events:** a weekly event expands across a DST boundary.
  - **All-day events:** shown as all-day.
  - **Feed failure:** an unreachable feed keeps the last data and marks it stale.
  - **Speaking:** `notify_deck(speak=true)` emits audio, but not during quiet hours.
  - **Backfill:** the last 20 notifications are backfilled when a client reconnects.
- **Verification:** The Calendar app matches Google Calendar, and "notify me 'test'" shows a spoken banner.

### U12. Cron jobs: morning briefing and reminders

- **Goal:** Proactive, spoken briefings and natural-language reminders.
- **Requirements:** R13
- **Dependencies:** U11
- **Files:** `deploy/hermes/config.yaml.example`, `deploy/README.md`
- **Approach:**
  - **Morning briefing:** a weekday cron job whose prompt gathers weather and calendar and calls `notify_deck(speak=true)`.
  - **Reminders:** a standing persona instruction says reminders become cron jobs that call `notify_deck`.
- **Test expectation:** none -- Hermes configuration and prompting.
- **Verification:** "remind me in 2 minutes to stretch" produces a spoken banner about 2 minutes later.

### Phase 6 — Polish

### U20. Optional dedicated device mode

- **Goal:** Turn the phone into a locked desk appliance without flashing a ROM.
- **Requirements:** R5
- **Dependencies:** U15, U17, U18 working on the normal phone first
- **Files:** `android/app/src/main/java/fun/devesh/moggr/AdminReceiver.kt`, `android/app/src/main/res/xml/device_admin.xml`, `android/README.md`
- **Approach:**
  - **Device owner:** after a factory reset and before any Google account is added, make moggr device owner with `adb shell dpm set-device-owner`.
  - **Lock task:** enter lock task mode with moggr and its allowlisted apps; hide the status bar and the notification shade.
  - **Permissions:** auto-grant mic and notification permissions.
  - **Apps:** sideload the Spotify and YouTube APKs.
  - **Decision:** the user decides whether to do this after Phase 3.
- **Test expectation:** none -- device provisioning.
- **Verification:**
  - Home, recents and the shade can't leave moggr.
  - A reboot lands back in lock task.
  - The wake word works without permission prompts.

### U14. Train the "Zoro" wake word

- **Goal:** A custom openWakeWord model for "Zoro" (plus "hey Zoro" as a lower-false-alarm option), needed before U18 ships.
- **Requirements:** R8
- **Dependencies:** none (Colab training run)
- **Files:** `android/app/src/main/assets/models/`, `android/app/src/main/java/fun/devesh/moggr/WakeWord.kt`, `deploy/README.md`
- **Approach:** Train "hey hermes" with the openWakeWord notebook, export ONNX, and swap it in behind a setting. Turn on Telegram only if wanted.
- **Test scenarios:** the configured model loads, and a missing file falls back to `hey_jarvis`.
- **Verification:** The custom phrase triggers reliably from the desk, with false wakes no worse than U18.

---

## System-Wide Impact

- **Security surface:** The launcher's JS bridge can start any installed app, so it's origin-locked. Hermes has terminal access on the droplet, and only moggr-server holds its key. The device cookie, MCP token and Mac token are separate secrets.
- **Spend:** The `c-4` droplet costs about $84/mo of Hatch credit, roughly $300 through Feb 2027. Haiku turns cost fractions of a cent, so the Claude bill should stay well under $10/mo.
- **Phone:** moggr becomes the default Home. The stock launcher stays installed and can be restored from Settings → Default apps.

---

## Risks & Dependencies

| Risk | Mitigation |
|---|---|
| Android may kill the mic foreground service, or block starting it from background | Start it from `HomeActivity` while visible, use the `microphone` FGS type, and exempt moggr from battery optimization via adb |
| openWakeWord preprocessing differs between Python and our Kotlin port | Use the exported melspectrogram + embedding ONNX models as-is and compare scores against a recorded fixture |
| CPU STT too slow on `c-4` | Measure in U6, then resize the droplet or drop to a smaller model |
| Toolchain install on this Mac (JDK, SDK licences) | U15 does it first, with a pinned Gradle wrapper and sdkmanager packages |
| WebView mixed with app launching opens a non-moggr page with bridge access | Origin check on every bridge call, and external origins open outside the WebView |
| Spotify dev-mode limits | Single-user app, Premium owner, clear errors |
| Hatch credits expire 2027-02-27 | Decide before then: snapshot and downsize, or move billing |

**User-provided:** Google Calendar secret iCal URL, Mac companion install, and a one-time "set moggr as default Home" tap on the phone.

---

## Open Questions

### Deferred to Implementation

- The exact openWakeWord ONNX model files and versions to bundle, and their total APK size.
- Whether the WebView needs a `WebViewAssetLoader` for `offline.html`, or `file:///android_asset` is enough.
- Kokoro voice choice; pick by ear in U6.

---

## Sources & Research

- Hermes API server (`/v1/responses`, session headers, auth): https://hermes-agent.nousresearch.com/docs/user-guide/features/api-server
- Hermes cron (no HTTP delivery; api_server sessions can't receive delivery): https://hermes-agent.nousresearch.com/docs/user-guide/features/cron
- Hermes MCP config (`mcp_servers`, tool filters, `mcp_<server>_<tool>` naming): https://hermes-agent.nousresearch.com/docs/user-guide/features/mcp
- Hermes fallback, delegation and cron model keys: https://hermes-agent.nousresearch.com/docs/user-guide/features/fallback-providers
- Hermes on Termux lacks voice extras: https://hermes-agent.nousresearch.com/docs/getting-started/termux
- openWakeWord in the browser (model pipeline reference): https://deepcorelabs.com/open-wake-word-on-the-web
- DeepSeek V4 Flash pricing: https://www.nxcode.io/resources/news/deepseek-api-pricing-complete-guide-2026
- DO Hatch credit exclusions: https://guptadeepak.com/startup-offers/programs/digitalocean-hatch
- Shipped Phase 1 code: `server/moggr/`, `deck/` (commit f8fa414)
