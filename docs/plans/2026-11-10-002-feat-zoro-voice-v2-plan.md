---
title: "feat: Zoro voice v2 — reliable interrupts, instant commands, faster turns"
type: feat
status: active
date: 2026-11-10
origin: docs/plans/2026-11-10-001-feat-moggr-desk-assistant-plan.md
---

# feat: Zoro voice v2 — reliable interrupts, instant commands, faster turns

## Summary

Make Zoro feel like a voice assistant instead of a slow walkie-talkie:
- Talking over Zoro, or saying "stop", reliably cuts it off.
- Clear commands act in about a second, without waiting on Hermes.
- Hermes can drive every deck app.
- Answers start speaking while Hermes is still writing.

Hermes stays the brain for anything open-ended.

---

## Problem Frame

On the live system (commit 868d420), Devesh reports three problems:

1. **Zoro doesn't hear him while it speaks.** Barge-in only fired with a loud Mac `say` test rig, never with his real voice.
2. **Every request is slow.** A turn costs about 6–10 s:
   - ~1.1 s of end-of-speech silence;
   - ~1.7 s of local Whisper;
   - 3–6 s of Hermes, which re-reads ~32k tokens and makes two model calls when it uses a tool;
   - 1–2 s of TTS before the first word.
3. **Zoro can't run the deck.** Hermes only has Spotify tools. "Open dashboard", "start focus" and "stop" have no direct path.

He wants "stop" to stop the voice instantly, and wants "play X", weather, focus and "open dashboard" to just work: "it should just be able to do everything".

---

## Requirements

- R1. While Zoro is speaking **or thinking**, speech at normal desk volume interrupts it within about 0.5 s, and Zoro never interrupts itself.
- R2. "Stop" (and "cancel", "never mind", "that's all", "be quiet") ends the conversation silently, with no Hermes round-trip and no spoken reply.
- R3. Clear commands are handled by moggr directly. Zoro acts or answers about 1 s after you stop talking:
  - music: play X, pause, resume, next, previous, louder/quieter, volume N;
  - open any deck app;
  - focus start/pause/stop, with optional minutes;
  - weather;
  - time (local and deck world-clock cities).
- R4. Anything else, including mixed requests ("play something chill and open music"), goes to Hermes.
- R5. Hermes can drive the deck with the same actions as R3: open an app, control focus, read desk weather.
- R6. Hermes answers start speaking as soon as the first sentence is written, not after the whole reply.
- R7. Speech-to-text uses Groq `whisper-large-v3-turbo`, falling back to local faster-whisper when Groq fails or times out (user choice).
- R8. Fewer tokens per Hermes turn: the API server gets only the tools the desk needs.

**Success criteria**
- Barge-in: "Stop" at normal volume from the user's seat interrupts at least 9 times out of 10. No self-interrupts across three long answers.
- A fast-lane command takes effect within about 1.2 s of the end of speech.
- A Hermes answer is audible within about 3.5 s of the end of speech (today: 6–10 s).

---

## Scope Boundaries

- Wake-word recall ("Hey Zoro" needing repeats) is out of scope. The follow-up window already reduces how often it's needed. Training a custom wake-word model stays in the master plan, U14.
- No non-Hermes brain or realtime speech-to-speech model.
- The fast lane does not try to understand free-form language: unmatched or compound utterances go to Hermes (R4).

### Deferred to Follow-Up Work

- Adopting the `kortexa-ai/hermes-realtime` plugin (WebRTC + Silero VAD). Revisit if U1's tuned approach can't meet R1.
- Desk notifications and reminders pushed by Hermes cron: master plan U11/U12.
- Teaching Hermes about fast-lane turns it never saw (see Risks).

---

## Key Technical Decisions

- **A rule-based fast lane before Hermes, not an LLM classifier.** Anchored phrase patterns match whole utterances only. A miss costs nothing, because Hermes still gets the text. A false match is the real risk, so patterns stay narrow (anything with "and"/"then" goes to Hermes).
  - The user chose this over routing everything through Hermes, which keeps simple commands at 3–6 s.
- **One deck-command channel for both callers.** Fast-lane intents and Hermes MCP tools publish the same `deck.command` event on the existing SSE hub (`server/moggr/events.py`), and the deck executes it.
  - Spotify and weather stay server-side calls, as today.
  - This keeps a single implementation of "open app" and "focus", and also works for typed chat and future cron jobs.
- **"Stop" depends on context.**
  - Interrupting Zoro already silences it instantly, on the client.
  - After that, a transcript of "stop" ends the conversation with no reply.
  - Bare "stop" as the *first* turn (wake, then "stop") pauses music if it's playing.
  - The deck sends a `followUp` flag so the server knows which case applies.
- **Fast-lane actions confirm with an earcon, not speech.** Speech is used only where the answer is information:
  - spoken: weather, time, "playing <name>";
  - earcon only: open app, pause, next, focus, volume.
  - This makes commands feel instant and saves a TTS round-trip.
- **`/api/voice` streams NDJSON events.** The order is: `heard` (transcript) → `say` (one per sentence, as it completes) → `done`, or `end`/`error`. The deck keeps fetching `/api/speak` per sentence. The existing prefetch pattern keeps working, and the TTS endpoint is unchanged.
  - A streaming sentence splitter replaces the batch `chunks()`. It keeps the same rules: the first sentence alone, then groups of up to 160 chars, run through `speakable()`, with a 700-char total cap.
- **The mic stays open from the end of your speech until the conversation ends.** Today Zoro is deaf during "thinking". With the mic open, interrupting while Zoro thinks aborts the `/api/voice` request. The server must then release `chat_lock` and drop the Hermes stream when the client disconnects.
- **Barge-in is fixed by measurement before any rewrite (U1).** We know:
  - the WebView's echo cancellation removes Zoro's voice (≈0 residual);
  - but its double-talk processing crushes the user's voice too.

  Tuning comes first: speaking-phase mic constraints (echo cancellation on, noise suppression and AGC off), thresholds set from measured levels, and calibration that starts when audio actually plays.

  A native fallback (U1 option B) is used only if the tuned WebView path misses R1's bar.
- **Groq first, local Whisper as the fallback.**
  - Groq: OpenAI-compatible `audio/transcriptions`, `whisper-large-v3-turbo`, accepts webm, `language=en`, the same vocabulary `prompt`, a ~2 s timeout.
  - Groq free/dev limits are 20 requests/min and 2,000/day, which is ample for one desk.
  - Each request is billed as at least 10 s of audio.
  - The phantom-"thank you" filter applies to both engines.
- **Slim the Hermes API-server toolset with `platform_toolsets.api_server`.** This is Hermes's supported per-platform setting, not a fork.
  - Keep `web`, `memory`, `cronjob`, `todo` and the `moggr` MCP tools.
  - Drop terminal, file, browser, vision, image generation, skills and the rest.
  - The exact list is settled at implementation from the token measurement.

---

## High-Level Technical Design

Conversation states with interrupts (the deck, `deck/lib/voice.js`):

```mermaid
stateDiagram-v2
  [*] --> Idle
  Idle --> Listening: wake word / tap (chime, duck music)
  Listening --> Thinking: end of speech (~0.7 s silence)
  Listening --> Idle: no speech (first turn) / silent follow-up
  Thinking --> Speaking: first "say" sentence arrives
  Thinking --> Idle: "end" (stop intent) / earcon-only command done
  Thinking --> Listening: you talk (abort request, record on open mic)
  Speaking --> Listening: you talk (barge-in) / finished (follow-up window)
  Speaking --> Idle: tap stop
```

One voice turn, end to end:

```mermaid
sequenceDiagram
  participant D as Deck (WebView)
  participant S as moggr-server
  participant G as Groq STT
  participant H as Hermes
  D->>S: POST /api/voice (opus, followUp flag)
  S->>G: transcribe (2 s timeout, local Whisper on failure)
  S-->>D: {heard}
  alt fast-lane match
    S->>S: act (Spotify / weather / time) or publish deck.command
    S-->>D: {say?} then {done} or {end}
  else Hermes
    S->>H: /v1/responses stream (slim toolset)
    H-->>S: deltas (+ MCP deck tools -> deck.command via SSE)
    S-->>D: {say} per completed sentence ... {done}
  end
  D->>S: POST /api/speak per sentence (prefetch next)
```

---

## Implementation Units

### U1. Measure and fix barge-in on the real phone

**Goal:** Talking over Zoro meets R1's bar with a normal speaking voice.

**Requirements:** R1

**Dependencies:** none

**Files:** `deck/lib/voice.js`, `deck/app.test.mjs`. Option B only: `android/app/src/main/java/dev/moggr/launcher/WakeWordService.kt`, `android/app/src/main/java/dev/moggr/launcher/Bridge.kt`, `android/app/src/test/java/dev/moggr/launcher/BridgeTest.kt`

**Approach:**
- Rig: the phone plays a long Zoro answer. The Mac plays a recorded human-level "stop"/"wait, what about Dubai" at the user's seat distance and normal volume (calibrate the volume with a phone SPL reading or by ear against Devesh's voice). Mic levels are logged in the WebView over CDP.
- Measure the user-to-echo level ratio for three mic configurations:
  - a. today's constraints;
  - b. echo cancellation only (noise suppression and AGC off);
  - c. option b plus playback volume lowered ~20%.
- Set `BARGE` thresholds from the data, so the trigger level sits between the worst-case echo residual and the quietest real "stop".
- Start the echo-floor calibration when the first audio actually starts playing. Today it starts at `speak()` entry, during the TTS fetch.
- **Option B (only if a–c fail):** keep the native `:wake` keyword spotter running during speech, with a "STOP"/"ZORO" keyword set. It calls `window.moggr.interrupt()` on a hit. Check first that Android 12 lets the `:wake` process capture at the same time as the WebView's getUserMedia.

**Patterns to follow:** the pure `bargeStep`/`smooth` helpers and their tests in `deck/app.test.mjs`.

**Test scenarios:**
- Happy path: a level series of echo residual followed by a sustained voice at the measured "quiet stop" level → `bargeStep` returns barge within `holdMs`.
- Edge case: echo-only series at the measured worst-case residual for 10 s → never barges.
- Edge case: calibration runs before playback starts → the floor is learned only from samples after the play event (pure helper takes a `playingSince` input).

**Verification:** a rig run of 10 "stop"s gives 9 or more interrupts and 0 self-interrupts over three long answers. A short manual check with Devesh's voice confirms it.

---

### U2. Fast-lane intents

**Goal:** Clear commands skip Hermes.

**Requirements:** R2, R3, R4

**Dependencies:** U3, for the deck-command publisher.

**Files:** `server/moggr/intents.py` (new), `server/moggr/app.py`, `server/moggr/spotify.py`, `server/tests/test_intents.py` (new), `server/tests/test_voice.py`

**Approach:**
- A pure `match(text, follow_up) -> Intent | None` normalizes the text: lowercase, strip punctuation, drop a leading "hey zoro"/"zoro"/"please". It then tries anchored patterns:
  - stop/cancel → `end`;
  - pause/resume/next/previous/skip;
  - louder/quieter/volume N;
  - `play|put on <q>`;
  - `open|go to|show <app>`, using `APP_NAMES` aliases (dashboard → dash, world clock → world, …);
  - focus start/pause/stop, with "for N minutes";
  - weather (optional city);
  - "what time is it" / "time in <city>".
- Utterances containing "and", "then" or "also" never match (R4).
- `run(intent)` does the action and returns what to send: `say` text, an earcon, or `end`.
  - Music goes through `Spotify`.
  - Weather goes through `Weather.get()`.
  - Time uses `zoneinfo`, with the city→zone table mirroring `deck/lib/world.js`.
  - Open and focus go through U3's publisher.
- The same handler runs for `/api/chat`, so typed commands are fast too. It publishes `transcript.user`/`transcript.done` so the transcript shows the result.
- `play <q>`: one Spotify search over `track,playlist`. Play the track when its name closely matches the query; otherwise play the top playlist (moods like "lo-fi").

**Patterns to follow:** `voice.clean_transcript` (pure + tested); `Spotify.search_play`.

**Test scenarios:**
- "Stop." with follow_up → `end`.
- "Hey Zoro, stop" with first turn and music playing → pause.
- "Play lo-fi beats" → play with query "lo-fi beats".
- "Put on Blinding Lights by The Weeknd" → play with the full query.
- "Open the dashboard" / "show world clock" → open dash / world.
- "Start focus for 50 minutes" → focus start 50.
- "Stop focus" → focus stop, not conversation end.
- "Volume 30" → volume 30; "louder" → +15, capped at 100.
- "What's the weather in Mumbai" → weather Mumbai. "Time in Dubai" → spoken time in Asia/Dubai.
- R4 cases that must return `None` (go to Hermes):
  - "Play something chill and open music";
  - "why did you stop";
  - "can you tell me about focus techniques";
  - an empty string.
- Error path: Spotify not connected on "next" → spoken "Spotify isn't connected", no crash.
- Integration: `/api/voice` with a fake transcriber returning "open dashboard" → the stream has `heard` then `done`, a `deck.command` open-dash event is published, and the fake Hermes is never called.

**Verification:** every R3 phrase in the tests acts without a Hermes call. Hermes still answers everything else.

---

### U3. Deck command channel and focus control

**Goal:** The server can open deck apps and drive the focus timer.

**Requirements:** R3, R5

**Dependencies:** none

**Files:** `server/moggr/app.py`, `deck/store.js`, `deck/app.js`, `deck/apps/focus.js`, `deck/app.test.mjs`, `server/tests/test_chat.py`

**Approach:**
- `hub.publish("deck.command", action=..., ...)` with these actions:
  - `open {app}`;
  - `focus {op: start|pause|stop, minutes?}`;
  - `earcon`.
- `connectEvents` routes `deck.command` to a handler:
  - `open` sets `location.hash` after validating against `APP_NAMES`;
  - `focus` calls a module-level focus controller.
- Move `pick`/`toggle`/reset out of `mount()` in `focus.js` into exported `control(op, minutes)`. The timer state is already module-level. Starting focus also opens the focus app.
- Custom minutes create an ad-hoc "Focus" preset length without adding chips.

**Patterns to follow:** existing `transcript.*` handling in `deck/store.js`; the module-level `timer` in `focus.js`.

**Test scenarios:**
- Focus control:
  - `control("start", 50)` from idle → running, 50 min total.
  - `control("pause")` freezes `remaining`.
  - `control("stop")` resets to the preset length.
- An unknown app name in an `open` command is ignored, with no hash change.
- Server: `publish` of a `deck.command` reaches a subscribed `/events` stream as one SSE message.

**Verification:** an SSE command opens the dashboard and starts focus on the phone.

---

### U4. Hermes deck tools

**Goal:** Hermes can do anything the deck can, for requests the fast lane leaves to it.

**Requirements:** R5

**Dependencies:** U3

**Files:** `server/moggr/mcp_tools.py`, `server/moggr/app.py`, `server/tests/test_auth.py` (tool list assertion), `deploy/hermes/SOUL.md` notes in `deploy/README.md`

**Approach:**
- Add three MCP tools:
  - `deck_open(app)` (enum of app names);
  - `deck_focus(action, minutes)`;
  - `desk_weather(city?)`.
- `build()` takes the hub and weather alongside spotify.
- Update the MCP server instructions and the SOUL.md persona line: Zoro is a desk OS and should use deck tools for on-screen actions. Keep spoken replies to one or two short sentences.

**Patterns to follow:** existing `spotify_*` tools (errors returned as text, not raised).

**Test scenarios:**
- The MCP `tools/list` includes `deck_open`, `deck_focus` and `desk_weather`.
- Calling `deck_open` with "dash" publishes the open command. Calling it with "bogus" returns an error string and publishes nothing.

**Verification:** a typed "put on something chill and show me the music app" makes Hermes play music and open Music.

---

### U5. Streaming voice turns and interrupt-while-thinking

**Goal:** Zoro speaks as Hermes writes, and can be interrupted at any point after you finish talking.

**Requirements:** R1, R2, R6

**Dependencies:** U2

**Files:** `server/moggr/app.py`, `server/moggr/voice.py`, `deck/lib/voice.js`, `server/tests/test_voice.py`, `server/tests/test_chat.py`, `deck/app.test.mjs`

**Approach:**
- Server side:
  - `/api/voice` becomes a `StreamingResponse` of NDJSON.
  - An incremental splitter (replacing `chunks()` for streaming) buffers Hermes deltas and emits finished sentences under the existing chunk rules.
  - On client disconnect, the generator stops, closes the Hermes stream and releases `chat_lock`.
- Deck side:
  - `turn()` reads the stream and feeds `say` pieces into a queue.
  - `speak()` consumes the queue, prefetching the next piece as today.
  - The mic opens right after recording ends and stays open through thinking and speaking. During thinking there is no echo, so the plain `isLoud` check plus `holdMs` triggers the interrupt, which aborts the fetch (AbortController).
  - `end` → idle silently.
  - `earcon` → play the chime, then go straight to the follow-up window.
- Trim fixed waits:
  - end-of-speech silence 1100 → ~700 ms (tuned during U1);
  - duck in parallel with the chime instead of awaiting it.

**Patterns to follow:** `hermes.stream_reply`, `voice.speakable`, the existing `speak()` prefetch loop.

**Test scenarios:**
- Splitter:
  - deltas "Hi", " there.", " It is", " 24 degrees." → emits "Hi there." alone first, then the rest.
  - Abbreviations/decimals ("3.5 degrees") don't split.
  - A markdown link is spoken as its text.
  - Total output stops at 700 chars.
- `/api/voice` stream order: with a fake Hermes yielding two sentences → `heard`, `say`, `say`, `done`.
- `/api/voice` failure paths:
  - Hermes error → `heard` then `error`.
  - Empty audio → a single `end`/no-speech event.
- Lock released: a client abort mid-stream (simulated by closing the generator) frees `chat_lock` for the next request, so no 409.
- Deck: the NDJSON line parser handles a chunk boundary in the middle of a line.

**Verification:** first audio arrives ~1 sentence after Hermes starts writing. Saying something while Zoro is thinking cancels and listens.

---

### U6. Groq speech-to-text with local fallback

**Goal:** Cut STT from ~1.7 s to ~0.4 s.

**Requirements:** R7

**Dependencies:** none

**Files:** `server/moggr/voice.py`, `server/moggr/app.py`, `server/tests/test_voice.py`, `deploy/env.example`

**Approach:**
- `Voice.transcribe` tries Groq first when `GROQ_API_KEY` is set:
  - model `whisper-large-v3-turbo`, `language=en`, the existing vocabulary `prompt`;
  - a ~2 s timeout, using the shared httpx client (async; transcription moves off the thread pool for this path).
- It falls back to local faster-whisper on any error, timeout or 429.
- `clean_transcript` is applied to both engines.
- The key is collected with `request_secret` and stored only in the droplet's 0600 `.env`.

**Patterns to follow:** `server/moggr/weather.py` and `spotify.py` httpx usage. The tests use `httpx.MockTransport`, as the existing Spotify tests do.

**Test scenarios:**
- Groq returns `{"text": " What's the time in Mumbai?"}` → that text is returned, and local Whisper is not called.
- Groq returns 429 or times out → the local transcriber's result is returned.
- No key configured → local only, with no network call.
- Groq returns "Thank you." → the cleaned result is empty (no_speech).

**Verification:** server logs show the Groq path at ~0.3–0.6 s per turn on the droplet.

---

### U7. Slim Hermes for the desk

**Goal:** Fewer tokens per Hermes turn, so it replies faster.

**Requirements:** R8

**Dependencies:** U4 (the MCP tools must stay enabled)

**Files:** `deploy/hermes/config.yaml.example`, `deploy/README.md`

**Approach:**
- Measure the input tokens of a "what's playing" turn before the change (Hermes logs / Anthropic usage).
- Set `platform_toolsets.api_server` to the desk set, then restart the gateway and re-measure.
- Keep `prompt_caching` at 1 h. Confirm the `desk` conversation history isn't growing unbounded; if it is, cap the history Hermes sends via its session settings.
- Record before/after numbers in the README.

**Test expectation:** none, since this is config only. The verification is the token measurement.

**Verification:**
- Input tokens per turn drop substantially from ~32k.
- `mcp_moggr_*` tools still appear in a Hermes turn.
- Web search still works ("what's the news").

---

## System-Wide Impact

- **`/api/voice` response contract changes** from one JSON object to NDJSON. The deck is the only client, and both ship together. The deploy must update deck and server in the same step; the no-cache headers make the WebView pick up the new deck immediately.
- **Every moggr-server restart** must be followed by `hermes gateway restart`, or the MCP tools go missing for up to 5 min (project memory).
- **Hermes context:** fast-lane turns never reach Hermes, so its conversation won't contain them.

---

## Risks & Dependencies

| Risk | Mitigation |
|---|---|
| WebView double-talk suppression can't be tuned enough | U1 option B (native keyword spotter during speech), then hermes-realtime as a follow-up |
| A fast-lane false match does the wrong thing ("play" inside a question) | Anchored whole-utterance patterns, a conjunction veto, and a negative test list |
| Hermes keeps running after the client aborts, and the next turn hits a busy session | Verify in U5 that a disconnect ends the Hermes run. If not, the next turn waits briefly for the lock instead of returning 409 |
| Groq outage or limits | Automatic local fallback; the 2,000/day limit is far above desk use |
| Hermes loses fast-lane context ("make it louder" after a fast-lane play) | Most follow-ups also hit the fast lane. Accepted for now (deferred) |
| A slimmer toolset breaks a Hermes skill the user relies on | Start from the desk set and add toolsets back if a request fails |

---

## Open Questions

**Deferred to implementation**
- The exact `BARGE` thresholds and end-of-speech silence: set from U1 measurements.
- The final `platform_toolsets.api_server` list: from U7's token measurement.
- Whether the Starlette disconnect also cancels the in-flight Hermes run server-side: checked in U5.

---

## Sources & Research

- Hermes `platform_toolsets` per-platform toolsets and the `hermes-api-server` bundle: droplet `~/.hermes/config.yaml` and `hermes-agent/toolsets.py` (v0.23.1).
- Groq speech-to-text: https://console.groq.com/docs/speech-to-text (endpoint, webm support, `prompt`, 10 s minimum billed length). Limits: https://console.groq.com/docs/rate-limits (20 RPM, 2,000 RPD, 7.2k audio seconds/hour).
- Prior voice research and the hermes-realtime / Hermes PR #69511 findings: the master plan's Sources section and session notes.
- Measured on the phone: WebView AEC leaves ≈0 echo residual but suppresses near-end speech during double-talk.
