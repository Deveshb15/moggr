---
title: "feat: Mac helper — Zoro plays and sees music on the Mac without the Spotify Web API"
type: feat
status: completed
date: 2026-11-14
---

# feat: Mac helper for music

## Summary

Add a small helper on Devesh's Mac. It has no window and starts at login.
- **Connection:** it connects out to moggr-server with a token.
- **Now playing:** it reports what's playing on the Mac (Spotify, a YouTube tab, Netflix) the moment it changes.
- **Commands:** it runs a short allow-list of playback commands.

The server sends playback through the Mac whenever the helper is online. The Spotify Web API remains only for search, plus slow fallback polling when the Mac is offline. That ends the rate-limit blocks, lets Zoro open Spotify on the Mac, and lets the desk show any Mac player.

---

## Problem Frame

On 2026-11-14 Spotify blocked the app for 17,064 s (HTTP 429). The server polls `/me/player` every 2 s while a deck watches: about 10,000 calls that day.

Two checks on the Mac (macOS 26.7.2) passed:
- **Our own reader:** `mac/nowplaying`, a MediaRemote reader loaded into `/usr/bin/perl`, reads now playing for any app. Its play, pause, next and previous worked on Spotify once each command was flushed with a round-trip query.
- **Spotify's scripting:** it plays a specific track URI and starts Spotify from closed in about 6 s.

---

## Requirements

- R1. While the helper is online, "play X", pause, resume, next, previous, volume and ducking act on the Mac with no Spotify Web API call. "Play X" makes exactly one search call.
- R2. The desk shows what's playing on the Mac within about 2 s of a change, including non-Spotify apps, which are labelled with their app.
- R3. With Spotify closed, "play X" opens it on the Mac and plays.
- R4. While the Mac is offline or asleep, playback falls back to the Web API, polling at most every 10 s while playing and every 60 s otherwise. The deck still works.
- R5. The helper only connects out with a secret token and runs only allow-listed commands. Nothing on the Mac accepts incoming connections.
- R6. Install is one script. It starts at login and restarts itself if it crashes.

---

## Scope Boundaries

- **Not in scope:**
  - phone playback (Spotify isn't installed on the phone)
  - Bluetooth keyboard mode
  - artwork for non-Spotify apps
  - controlling the Mac beyond media
- **Search** still needs the Web API. During a block, "play X" for a new song fails with a clear message, while controls and known URIs keep working.

### Deferred to Follow-Up Work

- Retesting MediaRemote commands on browsers. The Brave failure came before the flush fix.
- Phone playback, once Spotify is installed there.

---

## Key Technical Decisions

- **The helper polls the Mac locally and pushes changes; the server never polls the Mac.** Reading now playing every 2 s is a local call with no limits. The helper sends `/mac/state` only when something meaningful changes (track, app, playing, or an elapsed-time jump).
- **Commands use HTTPS long-poll, not a socket.**
  - The helper holds `GET /mac/commands` open for about 25 s and runs whatever comes back.
  - It uses only Python's standard library, so there are no packages to install on the Mac.
  - The server counts the Mac as online when the helper has checked in within the last 40 s.
- **Routing goes through three Spotify methods.**
  - `Spotify.now_playing`, `play` and `control` delegate to the Mac link when it's online.
  - Every caller (intents, MCP tools, deck routes, duck and unduck) follows without changes.
  - Search, playlists, queue and saved tracks stay on the Web API, since they're on-demand and low volume.
- **Each job uses the tool that tested reliable:**
  - **Playback controls** (play, pause, toggle, next, previous) use MediaRemote, so they work for any app.
  - **Playing a URI, opening the app and volume** use Spotify's scripting.
  - **Now playing** comes from MediaRemote, plus Spotify's artwork URL and volume when Spotify is the player. The helper checks Spotify is running first, because addressing Spotify through its scripting would start it.
- **The token works like the MCP bearer.**
  - `MOGGR_MAC_TOKEN` goes in moggr's `.env` and in `~/Library/Application Support/Zoro/config.json` (mode 0600) on the Mac.
  - The middleware checks `/mac/*` the way it checks `/mcp`.
- **Mac state is mapped to the existing `spotify` push shape**, so the deck's music UI works unchanged. A new optional `app` field labels non-Spotify players.

---

## High-Level Technical Design

```mermaid
sequenceDiagram
  participant Deck
  participant Server as moggr-server
  participant Helper as Mac helper
  participant Mac as Spotify / MediaRemote
  loop every 2 s (local)
    Helper->>Mac: read now playing
    Helper->>Server: POST /mac/state (only on change)
    Server->>Deck: spotify event (app, title, playing…)
  end
  Helper->>Server: GET /mac/commands (held ~25 s)
  Deck->>Server: "play Kesariya"
  Server->>Server: Web API search (1 call) → uri
  Server-->>Helper: [{op: play_uri, uri}]
  Helper->>Mac: launch Spotify if needed, play track uri
  Helper->>Server: POST /mac/state (new track)
```

---

## Output Structure

```text
mac/
  nowplaying/nowplaying.m, nowplaying.pl   (exists; MediaRemote reader and controls)
  helper/zoro_mac.py                        (the helper: read loop, command loop)
  helper/test_zoro_mac.py
  helper/install.sh                          (build, copy, write config and LaunchAgent, start)
server/moggr/mac.py                          (MacLink: state, online, command queue)
server/tests/test_mac.py
```

---

## Implementation Units

### U1. Mac helper

**Goal:** A standard-library Python helper that reads now playing, pushes changes and runs allow-listed commands.

**Requirements:** R1, R2, R3, R5

**Dependencies:** None

**Files:**
- Create: `mac/helper/zoro_mac.py`, `mac/helper/test_zoro_mac.py`
- Modify: `mac/nowplaying/nowplaying.m` (already has the send flush)

**Approach:**
- **Two threads.** The reader runs `nowplaying.pl get` every 2 s. When Spotify is the running player, it adds the artwork URL and volume through Spotify's scripting. It POSTs on a meaningful change, and at least every 30 s as a heartbeat. The command loop long-polls the server and runs each command.
- **Allowed commands:**
  - `play`, `pause`, `toggle`, `next`, `previous` go to MediaRemote.
  - `play_uri` accepts only URIs matching `spotify:(track|album|playlist|artist):[A-Za-z0-9]+`. It starts Spotify if needed, waits until it's ready, then plays.
  - `open` starts Spotify.
  - `volume` takes 0–100 and goes to Spotify's scripting.
  - Anything else is refused and logged.
- **Network failures** back off and retry, and never crash the helper.

**Test scenarios:**
- The change check: same track with drifting elapsed time isn't a change. A new title, a play/pause flip or a seek of more than 5 s is.
- The command allow-list: each allowed op maps to the expected command line. An unknown op, a malformed URI or an out-of-range volume is refused, and nothing runs.
- MediaRemote output maps to the server state, including the empty case "nothing playing".

**Verification:** Running locally against a stub server, state arrives on a track change and a queued `pause` pauses Spotify.

### U2. Server Mac link

**Goal:** Endpoints and state for the helper.

**Requirements:** R1, R2, R5

**Dependencies:** None

**Files:**
- Create: `server/moggr/mac.py`, `server/tests/test_mac.py`
- Modify: `server/moggr/app.py`

**Approach:**
- `MacLink` holds the latest state, the last-seen time, `online()` (seen within 40 s) and an asyncio command queue.
- `POST /mac/state` stores the state and publishes the `spotify` event in the existing shape.
- `GET /mac/commands?wait=25` returns the queued commands or `[]`.
- Both endpoints check the bearer token like `/mcp`. Without `MOGGR_MAC_TOKEN` the routes don't exist.

**Test scenarios:**
- A missing or wrong token gives 401.
- Posting state publishes a `spotify` event with title, artist, playing and app.
- A queued command is returned to a waiting long-poll. An empty wait returns `[]` after the timeout.
- `online()` is true right after a poll and false after 40 s (with an injected clock).

**Verification:** Tests pass. A curl with the token round-trips a command on the droplet.

### U3. Route playback to the Mac and slow down fallback polling

**Goal:** Use the Mac when it's online, and never poll the Web API every 2 s again.

**Requirements:** R1, R3, R4

**Dependencies:** U2

**Files:**
- Modify: `server/moggr/spotify.py`, `server/moggr/app.py`
- Test: `server/tests/test_spotify.py`, `server/tests/test_mac.py`

**Approach:**
- `Spotify` takes an optional `MacLink`. With the Mac online:
  - `now_playing` returns the mapped Mac state.
  - `play(uri)` sends `play_uri`, or `toggle`/`play` when there's no URI.
  - `control` sends the matching command.
  - Volume goes to the Mac.
- `play_query` and `search_play` keep their single search call, then call `play(uri)`.
- `spotify_push`:
  - Mac online: no Web API calls. Mac state arrives by push.
  - Mac offline: poll every 10 s while playing, every 60 s otherwise, and honour Retry-After.
  - `/api/spotify` reuses a result younger than 5 s.
  - The deck's two extra refreshes after every Hermes reply are dropped. Music commands already refresh through the push.

**Test scenarios:**
- Mac online: `control("pause")` queues a Mac command and makes no HTTP call to `api.spotify.com`.
- Mac online: `play_query("kesariya")` makes one search call, then queues `play_uri` with the found track.
- Mac offline: `control("pause")` uses the Web API as today.
- The push interval is 10 s while playing, 60 s when idle, and the Retry-After value while rate-limited.
- Two `/api/spotify` calls 1 s apart make one Web API call.

**Verification:** The server log shows no `/me/player` calls while the Mac is online and playing.

### U4. Deck labels non-Spotify players

**Goal:** Home and Music show "YouTube · Brave" style players.

**Requirements:** R2

**Dependencies:** U2

**Files:**
- Modify: `deck/apps/home.js`, `deck/apps/music.js`, `deck/store.js`
- Test: `deck/app.test.mjs`

**Approach:** When `now.app` isn't Spotify, the subtitle shows the artist plus a short app name from a small bundle-ID map (Brave, Chrome, Safari, Netflix, Music, falling back to "Mac"). Transport buttons work the same way. Spotify-only actions (like and queue) are hidden for other apps.

**Test scenarios:**
- The app label maps known bundle IDs and falls back to "Mac".
- The like button is hidden when the app isn't Spotify.

**Verification:** A YouTube video on the Mac shows on Home with its title and "Brave".

### U5. Install and live check

**Goal:** Running on Devesh's Mac and the droplet.

**Requirements:** R6

**Dependencies:** U1–U4

**Files:**
- Create: `mac/helper/install.sh`
- Modify: `deploy/README.md`

**Approach:**
- The install script builds the library, copies the helper and library to `~/Library/Application Support/Zoro/`, and writes `config.json` (0600) with the server URL and token. It installs and loads the LaunchAgent `dev.moggr.zoro-mac` with RunAtLoad and KeepAlive.
- The token is generated on the droplet and written to both `.env` files without being printed.
- Deploy the server and deck. Then live checks with Devesh:
  - "play Kesariya" with Spotify closed opens it and plays.
  - Pause and next work.
  - A YouTube tab shows on the desk.
  - The server log shows no `/me/player` polling.

**Test expectation:** none. This is install and live verification.

**Verification:** The checks above pass, and `launchctl print gui/$UID/dev.moggr.zoro-mac` shows the helper running.

---

## Risks & Dependencies

| Risk | Mitigation |
|---|---|
| A macOS update breaks MediaRemote | Now playing falls back to Spotify's scripting for Spotify only. The Web API fallback still works |
| The Mac sleeps, so the helper is offline | 40 s online window, then Web API fallback with slow polling |
| A leaked token lets someone send playback commands | Allow-list only (no shell), regex-checked URIs, 0600 config, rotate in `.env` |
| The Web API block is still active (until about 11:15 pm IST) | Controls and known URIs work through the Mac. Search fails with a clear message until it lifts |

---

## Sources & Research

- Live tests on 2026-11-14: `mac/nowplaying` reads and controls on Spotify, and Spotify's scripting plays a track URI and starts Spotify cold in about 6 s.
- `server/moggr/spotify.py` (call sites), `app.py` `spotify_push` and `/api/spotify`, and the middleware's `/mcp` bearer check.
- The technique follows ungive/mediaremote-adapter (BSD-3). Our version was written separately.
