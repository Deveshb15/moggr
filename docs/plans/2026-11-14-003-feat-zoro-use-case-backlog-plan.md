---
title: "feat: Zoro use-case backlog (camera, song ID, air quality, notes, calendar, scheduled jobs)"
type: feat
status: completed
date: 2026-11-14
origin: docs/research/reports/Zoro use cases to build.md
---

# feat: Zoro use-case backlog

## Summary

Build the recommended items from the use-case research in one pass.
- **New code:** "Zoro, what's this?" with the front camera, "what's this song?", air quality, voice notes, and a calendar reminder that turns on once Google is connected.
- **Hermes configuration (no new code):** a morning briefing, a daily digest, nightly memory upkeep, a personal-mail digest, and rules for remember-by-voice, photo → reminder, change-watchers, release-moment nudges and voice-built routines.
- **Left for Devesh:** anything that needs a sign-in, a key, hardware or IT approval becomes a checklist.

---

## Problem Frame

The research (see origin) ranked about 30 features. Devesh asked to build all of them except ringing the phone and a spending limit, without being asked questions. Two checks changed the plan:
- Hermes v0.23.1 already ships most of the scheduling machinery: cron with `script`, `monitor_script` / `monitor_url` change-checks, `[SILENT]` runs, blueprints, and the `product-price-monitor` skill. Many items are therefore configuration, not code.
- The phone is the only device with a camera and a mic in the room. Anything that sees or hears goes through the deck.

---

## Requirements

- R1. "Zoro, what's this?" opens the front camera. A countdown runs, a photo is taken, and Zoro answers aloud. Follow-up questions can refer to the photo.
- R2. "What's this song?" names the song. If the desk's own Spotify is playing, Zoro answers from what's playing. Otherwise it listens for about 10 seconds, identifies the song and plays it on Spotify.
- R3. The weather answer and the weather app include Bangalore's air quality.
- R4. "Note that …" saves a note, and Zoro can search notes later. A weekly summary goes to Telegram.
- R5. Once Google is connected, the next meeting shows on the deck, and Zoro says "meeting in 5 minutes" and sends it on Telegram. Until then, nothing changes.
- R6. A morning briefing (spoken short, full on Telegram), a daily digest that stays silent when there's nothing good, nightly memory upkeep, and a personal-mail digest that starts working once mail arrives.
- R7. Zoro knows how to remember facts by voice, turn a Telegram photo into a reminder, watch a page or price, fire a one-shot nudge at a release time, and build a routine from a spoken schedule.
- R8. Items blocked on Devesh are listed with exact steps. Nothing is built for them speculatively.
- R9. The camera turns on only after an explicit request. Photos and recordings are not stored.

---

## Scope Boundaries

- Not built: ringing the phone (Pushover, Twilio, iCloud), a daily spending limit, and the follow-up window (already shipped in `b4fdb6d`).
- Blocked on Devesh, checklist only:
  - Google sign-in, the calendar share and personal Gmail filters
  - a GitHub token for dev alerts
  - a cricketdata.org key for a live cricket face
  - a Swiggy MCP invite
  - which wearable
  - Kite Connect
  - smart-home hardware
  - IT approval for meeting titles and links
  - a Hinglish voice test
- Deferred, with reasons:
  - Presence detection: an always-on camera conflicts with the phone's battery and heat limits.
  - Photo-frame face: low value.

### Deferred to Follow-Up Work

- A live cricket score face, once there is a key. Until then the briefing names the day's India match, and Zoro can look up scores on the web.
- Dev alerts, once there is a GitHub token.

---

## Key Technical Decisions

- **Camera and song reuse the voice turn.** The fast lane recognises "what's this" and "what's this song" and returns a short spoken prompt plus an `action`. The deck's next turn captures differently and posts to the same `/api/voice`:
  - **look:** a JPEG photo, sent with its image type.
  - **song:** about 10 s of audio, sent with a song-mode header.

  The server branches on that request type: a photo goes to Hermes with the question, audio goes to AudD. The reply streams back the same way as any turn, so speaking, captions and interrupting all keep working.
- **Images go through Hermes, not a direct model call.** Hermes's API server accepts images in requests, and keeping the photo in the desk conversation makes follow-ups ("what's it used for?") work.
- **AudD without a token.** It answered from the droplet with no key. An optional `AUDD_API_TOKEN` raises the limit later. AudD returns the Spotify ID, which plays through the existing `Spotify.play`. If no ID comes back, Zoro falls back to searching Spotify for title and artist.
- **Air quality from Open-Meteo.** It needs no key and the weather already uses Open-Meteo. US AQI and PM2.5 are added to the existing cached fetch.
- **Notes on the moggr server:** a JSON-lines file plus `save_note` and `search_notes` tools. Search reuses the word scoring in `server/moggr/reports.py`. Hermes memory is kept for short facts, not a log.
- **The calendar is read by moggr, not by an LLM job.** A watcher runs the Hermes google-workspace CLI as a subprocess, under the same user and token, every few minutes. It publishes the next meeting to the deck and speaks once at T−5 minutes. With no token file it never starts. This avoids an LLM run every few minutes.
- **Scheduled jobs are Hermes cron jobs** created on the droplet. Data comes from moggr tools (weather and notes) and small scripts in `~/.hermes/scripts` (calendar and mail). Cron jobs can't use the terminal, so scripts are how they read Google.

---

## High-Level Technical Design

```mermaid
sequenceDiagram
  participant You
  participant Deck
  participant Server as moggr server
  participant H as Hermes
  participant A as AudD
  You->>Deck: "Hey Zoro, what's this?"
  Deck->>Server: /api/voice (speech)
  Server-->>Deck: say "Show me." + done{action: look}
  Deck->>Deck: front camera, 3-2-1, snapshot
  Deck->>Server: /api/voice (image/jpeg)
  Server->>H: question + image, desk conversation
  H-->>Server: answer (stream)
  Server-->>Deck: say … done
  Note over Deck,A: song: done{action: song} → record ~10 s → /api/voice (song mode) → AudD → Spotify play → say "That's X by Y"
```

---

## Implementation Units

### U1. Air quality in the weather

**Goal:** Bangalore's AQI appears in `desk_weather`, the weather fast-lane answer and the weather app.

**Requirements:** R3

**Dependencies:** None

**Files:**
- Modify: `server/moggr/weather.py`
- Modify: `deck/apps/weather.js`
- Test: `server/tests/test_weather.py`

**Approach:** One extra Open-Meteo air-quality request per refresh, cached with the weather. Bangalore only. A failed air-quality fetch leaves the weather intact, with no AQI. The display adds a short band label (Good, Moderate, Unhealthy and so on).

**Test scenarios:**
- Shaping a forecast plus an air-quality payload gives Bangalore `aqi` and a band.
- An air-quality failure still returns the weather, with no `aqi`.
- Each band boundary maps correctly (50 → Good, 51 → Moderate).

**Verification:** "What's the weather" mentions air quality, and the weather app shows it.

### U2. Voice notes

**Goal:** "Note that …" saves a note. "What did I note about …" finds it.

**Requirements:** R4

**Dependencies:** None

**Files:**
- Create: `server/moggr/notes.py`
- Modify: `server/moggr/mcp_tools.py`, `server/moggr/app.py`
- Test: `server/tests/test_notes.py`

**Approach:** Notes are appended to `$MOGGR_DATA/notes.jsonl`, each with a timestamp. `search_notes(query)` ranks notes by query words. An empty query returns the latest notes, which the weekly summary uses.

**Test scenarios:**
- A saved note comes back from a search for one of its words.
- An empty query returns the newest notes first, capped.
- A missing file gives no notes.
- Text is trimmed and an empty note is refused.

**Verification:** The tools are listed over MCP and work against the real data folder.

### U3. "What's this song?"

**Goal:** Identify the song in the room and play it.

**Requirements:** R2, R9

**Dependencies:** None

**Files:**
- Create: `server/moggr/songid.py`
- Modify: `server/moggr/intents.py`, `server/moggr/app.py`, `deck/lib/voice.js`
- Test: `server/tests/test_intents.py`, `server/tests/test_songid.py`, `deck/app.test.mjs`

**Approach:**
- The intent covers "what's this song / what song is this / what's playing / name this song".
- If the desk's Spotify is playing, say "This is X by Y" with no recording.
- Otherwise say "Listening." and return `action: song`. The deck records about 10 s with no silence cut-off and posts it in song mode.
- The server calls AudD, then plays the Spotify ID (or searches title and artist) and says "That's X by Y." If nothing matches, it says so.

**Test scenarios:**
- Each phrasing matches; "play a song" does not.
- With Spotify playing, the reply names the track and has no action.
- An AudD result with a Spotify ID plays that ID.
- A result without one falls back to a title-and-artist search.
- AudD returning nothing, or an error, gives a spoken "couldn't tell".
- The deck turn with action `song` records for a fixed time and sends the song-mode header.

**Verification:** Playing a track from another device near the desk gets it named and playing.

### U4. "Zoro, what's this?" with the camera

**Goal:** Zoro sees what you hold up and answers.

**Requirements:** R1, R9

**Dependencies:** None

**Files:**
- Modify: `server/moggr/intents.py`, `server/moggr/app.py`, `server/moggr/hermes.py`
- Modify: `deck/lib/voice.js`, `deck/style.css`
- Modify: `android/app/src/main/AndroidManifest.xml`, `android/app/src/main/java/dev/moggr/launcher/HomeActivity.kt`
- Test: `server/tests/test_intents.py`, `server/tests/test_chat.py`, `deck/app.test.mjs`

**Approach:**
- The intent covers "what's this / what is this / look at this / what am I holding" and similar. It says "Show me." and returns `action: look`.
- The deck shows a full-screen front-camera preview with a 3-2-1 countdown, takes a frame at most 1024 px wide as JPEG, stops the camera and posts the image.
- The server sends "What is this? Answer in one or two spoken sentences." plus the image to the desk conversation.
- On Android: add the CAMERA permission, request it with the mic at start-up, and grant video capture to the deck's own address only.
- A refused or missing camera says "Camera is blocked".

**Test scenarios:**
- The phrases match; "what's the time" does not.
- An image body skips speech-to-text and calls Hermes with an image part.
- An oversized image is refused.
- `stream_reply` with an image sends a text part plus an image part.
- The deck turn with action `look` posts an `image/jpeg` blob. A camera error ends the turn with the blocked message.

**Verification:** Holding up an object at the desk gets a correct spoken answer, and a follow-up works.

### U5. Calendar watcher and next-meeting line

**Goal:** Meeting reminders and a next-meeting line, active once Google is connected.

**Requirements:** R5, R8

**Dependencies:** None

**Files:**
- Create: `server/moggr/calendar.py`
- Modify: `server/moggr/app.py`, `deck/apps/home.js` (or the clock face that carries status lines)
- Test: `server/tests/test_calendar.py`

**Approach:**
- The watcher starts only when `MOGGR_HERMES_HOME` is set and `google_token.json` exists there.
- Every 3 minutes it runs the google-workspace CLI's `calendar list` for the next 12 hours, for each calendar in `MOGGR_CALENDARS` (default `primary`, comma-separated). It merges the results and drops all-day events.
- It publishes `calendar.next` (title, or "Busy" for free/busy events, plus start) to the deck.
- At 5 minutes before a start, once per event ID, it speaks via `notify` and sends Telegram the way pages do.

**Test scenarios:**
- Parsing CLI JSON gives the next timed event and skips all-day events.
- An event 4 minutes out triggers one reminder, and a second tick does not repeat it.
- A CLI failure or bad JSON keeps the last known state and doesn't crash.
- There's no watcher when the token file is missing.

**Verification:** With a fake CLI, the reminder fires once. In the real setup it stays inert until the token exists.

### U6. Hermes jobs and Zoro's rules

**Goal:** The configuration-only features.

**Requirements:** R4, R6, R7

**Dependencies:** U1, U2 (the briefing uses AQI and notes)

**Files:**
- Create: `deploy/hermes/SOUL-routines.md`
- Create: `deploy/hermes/scripts/today_calendar.py`, `deploy/hermes/scripts/new_mail.py`
- Modify: `deploy/README.md`

**Approach:**
- Add the routines sentences to the droplet's `SOUL.md` after a backup.
- Copy the scripts to `~/.hermes/scripts`. Each prints nothing useful when Google isn't connected.
- Create these cron jobs:

  | Job | When (IST) | Source and delivery |
  |---|---|---|
  | `morning briefing` | 09:30 daily | Calendar script, weather and notes tools, web for news and cricket. Short spoken summary via `notify_deck`, full text on Telegram |
  | `daily digest` | 18:00 | Web, filtered to Devesh's interests in memory. `[SILENT]` when nothing is worth it |
  | `memory upkeep` | 03:00 | Session search plus memory, always `[SILENT]` |
  | `weekly notes` | Sunday 19:00 | Notes tool, sent to Telegram |
  | `personal mail digest` | 20:00 | `new_mail.py` as a monitor script, so it only runs when there is new mail |

**Test expectation:** none. These are prompts and config, checked by running each job once.

**Verification:** `hermes cron list` shows the jobs. One manual run of the briefing reaches the deck and Telegram, and the digest goes silent or sends a short list.

### U7. Deploy, docs and checklist

**Goal:** Ship it, and leave Devesh a short checklist for the blocked items.

**Requirements:** R8

**Dependencies:** U1–U6

**Files:**
- Modify: `deploy/README.md`, `docs/research/reports/Zoro use cases to build.md`

**Approach:**
- Deploy in the usual order: tests, server rsync and restart, APK build and install over adb, then the droplet SOUL and cron changes.
- Run a live check of the camera and song ID on the phone.
- Then `/ponytail-review`, commit and push.

**Test expectation:** none. This is deploy and docs.

**Verification:** `/health` is ok, the app has camera permission, and the live checks pass.

### U8. Sitting-down detection (charging only)

**Goal:** Dim the screen when Devesh is away and nudge after 90 minutes of sitting, without draining the battery.

**Requirements:** backlog #21

**Dependencies:** U4 (camera permission)

**Files:**
- Create: `deck/lib/presence.js`
- Modify: `deck/app.js`, `deck/lib/voice.js`, `deck/style.css`
- Test: `deck/app.test.mjs`

**Approach:**
- Runs only while the phone is charging, the deck is visible and awake, and Zoro is idle. It stops the camera at once otherwise; the "what's this" photo pauses it.
- Takes a 32×24 grey frame about once a second from a low-resolution front-camera stream. Motion is the mean pixel change against the last frame. No frames leave the phone.
- 5 minutes without motion dims the screen, and motion undims it. 90 minutes of presence without a 5-minute break gives one spoken "time to stretch" notice.
- The logic is pure functions with tests. The camera wrapper is thin.

**Test scenarios:**
- Identical frames score 0 and a changed frame scores above the threshold.
- The step goes away after 5 minutes of stillness, comes back on motion, and nudges once at 90 minutes, then resets after a break.

### U9. Live cricket

**Goal:** India matches on the desk without a key.

**Requirements:** backlog #16

**Files:**
- Create: `server/moggr/cricket.py`
- Modify: `server/moggr/app.py`, `server/moggr/intents.py`, `deck/store.js`, `deck/apps/home.js`
- Test: `server/tests/test_cricket.py`, `server/tests/test_intents.py`

**Approach:**
- Poll the Cricinfo live-scores RSS every 2 minutes, keeping the first item that mentions India.
- Publish `cricket` (score line, or none) to the deck, where Home shows it.
- When either side's wickets go up, say "Wicket. <score>".
- "What's the score" answers in the fast lane.

**Test scenarios:**
- RSS with an India match gives its title.
- "No Match in progress" gives none.
- A wickets increase triggers one spoken notice, and the same score doesn't repeat it.
- A fetch error keeps the last state.
- The score phrases match.

### U10. Dev alerts (public repos, no token on the droplet)

**Goal:** Telegram tells Devesh when a GitHub Actions run fails on his public repos.

**Requirements:** backlog #14

**Files:**
- Create: `deploy/hermes/scripts/ci_failures.py`

**Approach:**
- A `--no-agent` hourly cron script. It uses the unauthenticated GitHub API (60 calls an hour, about 11 per run) to check repos pushed in the last 7 days.
- New failures since the last run become "repo: workflow on branch, link". It stays silent otherwise.
- Private repos need a token, which stays on Devesh's list.

**Test expectation:** none. It's checked by one live run.

### U11. Hinglish speech check

**Goal:** Find out whether the current speech-to-text understands Hinglish.

**Requirements:** backlog #28

**Approach:**
- Synthesise two Hinglish sentences with a Hindi system voice, then send them through the server's own speech-to-text path on the droplet.
- Record the result in the README. Change the speech setup only if the result is unusable.

**Test expectation:** none. This is a measurement.

---

## Risks & Dependencies

| Risk | Mitigation |
|---|---|
| AudD's keyless limit is low | Optional `AUDD_API_TOKEN`, and a spoken message when the limit is hit |
| The WebView mic and the native wake-word mic clash during the song recording | Follow-ups already record from the web mic, so the song recording reuses that path |
| Haiku misidentifies objects | Ask for a short answer that admits uncertainty. Follow-ups can correct it |
| A free/busy-only share returns events without titles | Show "Busy" when there is no title |
| Cron spend (no cap, by Devesh's choice) | Jobs are few and mostly silent, and change-checks wake the model only on change |

---

## Sources & Research

- `docs/research/reports/Zoro use cases to build.md` and its notes folder
- Hermes source on the droplet: `cron/jobs.py`, `cron/blueprint_catalog.py`, `gateway/platforms/api_server.py`, and `skills/productivity/google-workspace`
- Live probes from the droplet: AudD keyless OK, Open-Meteo air quality OK, ESPNcricinfo 403
