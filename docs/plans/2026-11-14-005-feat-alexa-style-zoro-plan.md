---
title: "feat: Alexa-style Zoro: Hermes first, instant feedback, code routing, complete memory, barge-in"
type: feat
status: active
date: 2026-11-14
---

# feat: Alexa-style Zoro

## Summary

Zoro should behave like Alexa, with Hermes doing most of the work.
- **Routing:** code routes each request first. Commands run instantly; anything about the owner, "now", or an action goes to Hermes. A small fast model answers only harmless general chat.
- **While Hermes works:** Zoro plays one short pre-recorded line ("Checking the AQI."), then the answer.
- **Short speech:** code cuts spoken answers to two sentences.
- **Complete memory:** every turn Hermes didn't answer reaches Hermes, durably.
- **Barge-in:** "stop Zoro" works while Zoro is talking, and "Hey Zoro" or a tap stops it and listens again.

---

## Problem Frame

Today every request outside the fast lane waits on Hermes. A reply starts about 4.8–5.6 s after the owner stops talking, longer when tools run, with silence until then. A trial "live mode", where a realtime model heard the room and answered, was removed the same day. It misheard Indian English (it heard "What's the AQI right now?" as "Truly right now."), chatted, reacted to TV audio and gave goodbye speeches.

Two research reports set the direction:
- `assistant-sol/REPORT.md`: measured on the droplet with 10 synthetic utterances.
- `assistant-opus/REPORT.md`: Alexa+, OpenAI and Gemini practice, plus memory patterns.

Their conclusions:
- Only gpt-transcribe hears the room.
- Code routes first, and the default is Hermes.
- Acknowledgements are fixed, pre-recorded lines.
- Code enforces brevity.
- Hermes stays the only memory.

The owner added barge-in. Today the mic is closed while Zoro speaks, because the Moto's echo canceller is unreliable. The consequences:
- "Stop Zoro" can't be heard.
- A tap while Zoro speaks ends the conversation instead of listening.
- A "Hey Zoro" mid-answer is lost: the deck's `talk()` treats it as a stop, and the new question's recording is discarded.

Already shipped (uncommitted) this session:
- 400 ms end-of-speech silence on the deck and the phone;
- first-clause TTS;
- an instant tick at end of speech;
- `VOICE_RULES` appended to spoken Hermes turns;
- a per-turn voice log in `data/voice/*.jsonl`.

---

## Requirements

- R1. **Speed:** a request routed to Hermes plays its contextual acknowledgement about 1 s after end of speech, then the answer. A request the fast model answers itself starts speaking within about 2.5–3.5 s, the measured median being 3.45 s (an estimate for our pipeline). Commands keep today's speed.
- R2. **Routing:** code decides before any model. These go to Hermes:
  - anything about the owner (my, remember, notes, reminders, calendar, meetings, messages);
  - current information (now, today, latest, news, weather, AQI, prices, scores);
  - any action.

  Fast-lane commands run in code. The fast model may only answer greetings, thanks, general knowledge, maths and conversions, or ignore background speech. When unsure, Hermes answers.
- R3. **Brevity, enforced in code:**
  - Spoken output is at most two sentences, and the rest stays on screen.
  - Greetings, use of the owner's name, "Sure!", "Got it" openers, "Anything else?" offers and sign-offs are removed.
  - At most one acknowledgement per turn.
- R4. **Hearing:** STT keeps gpt-transcribe, with hints extended (AQI, Bengaluru, Hermes, Kesariya-style song names), and "set a timer for N minutes" reaches the fast lane.
- R5. **Memory:** every exchange Hermes didn't answer is stored durably on the server. It reaches Hermes with the next Hermes turn, or by an idle flush within a few minutes if none comes. An entry counts as delivered only after Hermes finishes the turn successfully, and nothing is lost on a server restart. Hermes stays the only memory.
- R6. **Barge-in:** while Zoro is speaking or thinking:
  - "stop Zoro" stops speech and ends the conversation;
  - "Hey Zoro" stops speech and starts the new question from the phone's recording;
  - a tap stops speech and listens for a follow-up;
  - a tap while listening still cancels.
- R7. Zoro's own voice must not trigger barge-in, judged by measuring false triggers during playback before turning it on by default.
- R8. Turns are logged: what was heard, the route, the acknowledgement, what was said, and timings. This extends the existing voice log.

---

## Key Technical Decisions

- KTD1. **One routing pipeline in `voice_events`, in this order:**
  1. dismissal and fast lane (existing `intents`);
  2. code guard (regex) straight to Hermes, with an acknowledgement key;
  3. the router model for what is left.

  The router outputs one line: `IGNORE`, `UNCLEAR`, `HERMES <ack_key>` or `SELF <category> <reply>`, where the category is one of greeting, thanks, maths, conversion or general.
  - A `general` reply with a digit or a date word goes to Hermes.
  - A maths or conversion reply may contain digits only when the question did.
  - Any parse failure goes to Hermes.
  - In follow-up turns, a guard hit also goes through the router, which may only veto it with `IGNORE`. This stops TV commentary full of "score" and "now" from reaching Hermes.

  Sol measured both fast-model routers at 10/10 on the test set. Opus found that every vendor's model-only routing failed on current and personal questions.
- KTD2. **The router is `claude-haiku-5-5`** called directly, with thinking off, about 60 output tokens and a cached system prompt. It is fed:
  - Hermes's memory files (USER.md and MEMORY.md, read-only);
  - the last few desk turns.

  It never writes memory. It needs `ANTHROPIC_API_KEY` in the moggr server env, copied from Hermes's env on the droplet. We have Anthropic access, and its time to first token was measured at 0.6–0.76 s.
- KTD3. **Acknowledgements are pre-recorded Kokoro clips, chosen by key.** The clips cover AQI and weather, calendar, music, search and news, notes, reminders, memory and a generic "Checking."
  - They are synthesized at startup through the existing `ACKS`/`warm_acks`/`ready` cache.
  - They are emitted as the first `say` piece the moment the route is known, before `converse` starts.
  - Hermes gets the hint "[The desk already said '…'. Start with the answer.]".
  - Fast-lane and `SELF` turns get no acknowledgement.
- KTD4. **Brevity lives in `Sentences`.** The voice path caps spoken output at two sentences, about 220 characters, instead of `MAX_SPOKEN` 700. A small filter strips filler openers and closers from pieces. The full reply still goes to the deck as `reply`, so the screen shows everything.
- KTD5. **The desk journal replaces `aside`.** It is a JSONL file under `MOGGR_DATA` holding desk-only exchanges, with their delivery recorded per entry: `delivered: [ids]` records appended to the same file.
  - `converse` prepends the newest 30 undelivered entries and marks those ids delivered only after the Hermes stream completes without error. Today `aside` is deleted on the first delta.
  - **Idle flush:**
    - When entries are waiting and no voice or chat turn of any kind has run for about 3 minutes, one quiet Hermes turn goes to the current desk session with every undelivered entry. It says "[Desk log, answered without you; save anything worth remembering. Reply only OK.]".
    - Nothing from it is spoken or published to the hub.
    - It can be cancelled: a voice or chat request arriving during it cancels it before checking `chat_lock`, so the owner never gets "still answering". A cancelled or failed flush leaves its entries undelivered. A failure doubles the retry wait, up to 30 minutes.
  - Delivery is at least once: a duplicate line in Hermes's history is harmless. No exactly-once ingestion protocol is built (Sol's stricter design is deferred).
- KTD6. **Barge-in uses the native wake-word engine, not the web mic.**
  - While the deck is busy, only `STOP_ZORO`, `HEY_ZORO` and the owner model count. The bare `ZORO` keyword is ignored, because Zoro's own voice says its name. The deck passes "busy" to the phone through `listen`.
  - The deck keeps the phone's wake-word listener on during `speaking` and `thinking`. Today it is on only at `idle`.
  - A new keyword, "stop Zoro", is spelled from the model's tokens like "Hey Zoro".
  - A "stop Zoro" hit skips the chime and capture and sends a stop to the deck.
  - A "Hey Zoro" hit behaves as today: chime, capture, wake. The deck turns a wake during speech into "stop, then start the new turn" instead of "stop".
  - This avoids the echo-cancellation problem: the owner-trained model and the keyword spotter need a loud, specific phrase, not general speech.
- KTD7. **Measure first** (U1). On the phone, with Zoro reading a long answer, the owner says "Hey Zoro" and "stop Zoro" 10 times each. Record:
  - hits and misses;
  - false hits from Zoro's own voice over about 10 minutes of playback;
  - with and without Android's `AcousticEchoCanceler` attached to the wake-word recorder.

  Barge-in by voice is on by default only if Zoro's own voice causes no false stops and the hit rate is close to the idle wake rate. Tap barge-in ships regardless.
- KTD8. **What a tap means:** a tap during `speaking` or `thinking` stops Zoro and listens for a follow-up. A tap during `listening` cancels, as today. "stop Zoro" ends the conversation. This matches Alexa: interrupting means "listen to me", and "stop" means stop.

---

## High-Level Technical Design

```mermaid
flowchart TD
    A[End of speech: tick] --> B[gpt-transcribe + hints]
    B --> C{dismissal / fast-lane intent?}
    C -- yes --> F[run command in code: earcon or short line]
    C -- no --> D{code guard: my / now / action / memory words?}
    D -- yes --> H[play ack clip by key, e.g. 'Checking the AQI.']
    D -- no --> R[Haiku router: IGNORE / UNCLEAR / HERMES key / SELF reply]
    R -- IGNORE --> X[say nothing]
    R -- UNCLEAR --> U["'Sorry?' once"]
    R -- SELF --> V{code check: digits, dates, guard words?}
    V -- clean --> S[speak reply, max 2 sentences] --> J[(desk journal)]
    V -- suspicious --> H
    R -- HERMES / parse error --> H
    H --> M[Hermes turn: journal prepended, 'desk already said …' hint]
    M --> P[speak answer, max 2 sentences; full text on screen]
    F --> J
    J -. idle flush ~3 min / next Hermes turn .-> M
```

Barge-in during `speaking` or `thinking`:

```mermaid
stateDiagram-v2
    speaking --> idle: "stop Zoro" (keyword) — stop audio, end
    speaking --> listening: tap — stop audio, follow-up turn
    speaking --> wakeTurn: "Hey Zoro" — stop audio, new turn from the phone's recording
    thinking --> idle: "stop Zoro"
    thinking --> listening: tap
    thinking --> wakeTurn: "Hey Zoro"
    listening --> idle: tap (cancel, as today)
```

---

## Implementation Units

### U1. Barge-in measurement on the phone

**Goal:** know whether the phone's wake-word listener hears the owner over Zoro's own playback, and whether Zoro's voice falsely triggers it, before relying on it.

**Requirements:** R6, R7.

**Dependencies:** none.

**Files:** `android/app/src/main/java/dev/moggr/launcher/WakeWordService.kt` (temporary debug flag only), session scratchpad for results.

**Approach:**
- **A temporary debug flag in `WakeWordService`.** While it is set, the service:
  - ignores `listen(false)`;
  - logs every hit (keyword name, owner score, peak) without chiming, capturing or waking the deck.

  Playback then continues across trials. A console `listen(true)` would not work for this: the deck re-sends listen on every caption update.
- **Keyword.** Add "stop Zoro" through the existing `kws tune` keyword override.
- **Trials.** "Hey Zoro" and "stop Zoro", 20 each, at the owner's usual distance and volume. Run them both from idle and right after a web-mic follow-up turn, which may leave the phone in call audio mode. Record which detector fired each time (`STOP_ZORO`, `HEY_ZORO`, `ZORO` or `OWNER`); a stop that fires a wake keyword counts as a miss.
- **"Hey Zoro, what time is it" said mid-answer.** Five times with the real capture, checking that the phone's recording transcribes to the question, not to Zoro's speech.
- **False triggers.** At least 30 minutes of Kokoro playback.
- **Echo canceller.** Repeat once with an `AcousticEchoCanceler` attached to the recorder's session, if available.
- **Clean-up.** Delete the debug clips afterwards: they record the room.

**Test scenarios:** Test expectation: none, this is a measurement spike. Its output is a results table:
- hits per phrase and detector, from idle and after a follow-up;
- false hits per 30 minutes;
- whether the mid-answer question transcribed intact;
- the same with and without the echo canceller.

**Verification:** a results table exists, and the default-on decision for voice barge-in is recorded in the U2 commit message.

### U2. Barge-in: "stop Zoro", "Hey Zoro" and tap while Zoro is busy

**Goal:** interrupting Zoro works the way the owner expects (KTD6, KTD8).

**Requirements:** R6, R7.

**Dependencies:** U1 (for the default; the tap part does not depend on it).

**Files:**
- `android/app/src/main/java/dev/moggr/launcher/WakeWordService.kt`: stop keyword and stop action.
- `android/app/src/main/assets/kws/keywords.txt`
- `android/app/src/main/java/dev/moggr/launcher/HomeActivity.kt`: deliver the stop to the page.
- `deck/store.js`: wake listener on during speaking/thinking.
- `deck/lib/voice.js`: wake-during-speech, stop, tap semantics.
- `deck/app.js`: `window.moggr.stop`.
- Tests: `android/app/src/test/java/dev/moggr/launcher/BridgeTest.kt` (or a new small test) and `deck/app.test.mjs`.

**Approach:**
- **Native.** A `STOP_ZORO` hit sends an intent action to the activity and doesn't chime or capture. The `HEY_ZORO` and owner-model path is unchanged.
- **Wake listener.** The listener runs when the deck state is `idle`, `speaking` or `thinking`, never while the web mic records.
- **Deck.**
  - `talk({wakeAt})` arriving while not idle stops the current speech and queues the new wake turn, which starts as soon as the current loop unwinds. The phone's recording is picked up through the existing `turnAudio`/`nativeRecord` flow.
  - A tap in `speaking`/`thinking` returns a follow-up turn (listen) instead of ending.
  - `moggr.stop()` ends the conversation silently.
- **Self-trigger guard.** Ignore any hit while the playing piece, or the one before it, contains "Zoro".
- **Clean capture of a mid-answer question.** On a "Hey Zoro" during playback, the native capture resets its end-of-speech detector and drops the pre-roll once the deck confirms playback stopped. Otherwise Zoro's voice would be recorded as the question.
- **Announcements.** A wake during `announce()` starts the queued wake turn from `announce()`'s cleanup, so the phone's recording isn't discarded.
- **Interrupting a pending Hermes turn.** Before enabling wake-during-thinking, confirm what Hermes does with a run whose client disconnected, and with two requests on one session. If the old turn can't be cancelled, a new turn waits briefly for `chat_lock` instead of returning 409.

**Patterns to follow:** existing `ACTION_WAKE` and `turnAudio` plumbing in `HomeActivity.kt`; `talk()`/`turn()` interrupt handling (`stopSpeech`, `interrupt`); the `native.listen` call in `deck/store.js`.

**Test scenarios:**
- Deck: a wake during `speaking` stops playback and starts a new conversation with `nativeCapture`. The old conversation ends without a "Didn't hear anything" caption.
- Deck: a tap during `speaking` produces a follow-up listening turn. A tap during `listening` cancels as today.
- Deck: `moggr.stop()` during `thinking` aborts the turn's request and ends with no speech.
- Deck: the wake listener is requested on for `speaking`/`thinking`/`idle` and off for `listening`.
- Deck: a hit while the playing piece contains "Zoro" is ignored. A hit during a piece without it is not.
- Deck: a wake during `announce()` stops the readout and starts a native-capture turn that receives the phone's recording.
- Deck: while busy, the listen call carries the busy flag. Native: a bare `ZORO` hit while busy is ignored; a `HEY_ZORO` hit is not.
- Native: a keyword line with `STOP_ZORO` passes `keywordLineOk`. A hit with keyword `STOP_ZORO` routes to the stop action, not to capture.

**Verification:** on the phone, "stop Zoro" during a long answer ends it within about 1 s. "Hey Zoro, what time is it" mid-answer gets the time. A tap mid-answer listens.

### U3. Hearing hints and the timer phrase

**Goal:** fewer misheard words, and "set a timer for N minutes" reaches the fast lane.

**Requirements:** R4.

**Dependencies:** none.

**Files:** `server/moggr/voice.py` (`KEYWORDS`, `VOCAB`), `server/moggr/intents.py` (`match`), `server/tests/test_intents.py`, `server/tests/test_voice.py`.

**Approach:**
- Add AQI, Bengaluru, Hermes and a few frequent song and artist names to the hints. The prompt field is used only if `gpt-transcribe` accepts it on the REST endpoint; check at implementation.
- Extend the focus pattern for "set a timer for N minutes" and "N minute timer", within existing limits. Note that `HINT_WORDS` treats an all-hint transcript as a phantom, so single-word "AQI" questions must not be dropped.

**Test scenarios:**
- "set a timer for five minutes" gives `("focus", ("start", 5))`. "set a timer for 200 minutes" is clamped to 180.
- "What's the AQI?" survives `clean_transcript`. A lone "AQI." still counts as speech.
- Existing intent tests keep passing.

**Verification:** the voice log shows the timer phrase as `lane=fast`.

### U4. Router, code guard and contextual acknowledgements

**Goal:** route each turn in code first. Hermes turns get an immediate contextual line, and safe chat is answered by the fast model.

**Requirements:** R1, R2, R3, R8.

**Dependencies:** U3.

**Files:** `server/moggr/router.py` (new: guard, ack keys, Haiku call, output validation), `server/moggr/app.py` (`voice_events`, ack warm-up, Hermes hint), `server/tests/test_router.py` (new), `server/tests/test_voice.py`.

**Approach:**
- **Code guard.** A word-boundary regex returns an ack key or None. The keys cover AQI and weather, calendar, music, search and news, notes, reminders and memory. A personal or action word with no topic gets the generic key.
- **Guard words** include time words beyond "now": today, tonight, yesterday, this week, last night, latest, still, won, wickets.
- **Router.** It is called when the fast lane and the guard pass, and also for guard hits in follow-up turns, where it may only veto with `IGNORE`. Its system prompt is short; caching applies only above the model's minimum length.
  - It sees the memory files (`MOGGR_HERMES_HOME/memories/USER.md` and `MEMORY.md`, read-only) and a ring of the last 6 voice turns: what was heard, the route and what was spoken, Hermes turns included. The ring is cleared when a turn arrives with `follow_up=false`.
  - It returns one line. Validation follows KTD1.
  - Timeout (about 2 s) or any error: `HERMES generic`.
- **`IGNORE`.** In follow-up turns it ends the turn silently and logs it. On a first turn it is treated as `UNCLEAR`.
- **`UNCLEAR`.** Says "Sorry?" once. A second `UNCLEAR` in a row ends the conversation silently. The streak is a server-side flag, reset on any other route and on `follow_up=false`.
- **Acknowledgement clips.** They join `ACKS`, so `warm_acks` synthesizes them at startup. They are spoken via `say()` before `converse`. The hint tells Hermes what was already said.
- **Turns Hermes doesn't answer.** `SELF` answers go to the journal (U6) as desk exchanges.

**Patterns to follow:** `fast_lane`, `ACKS`/`ack_pieces`/`warm_acks`/`synth_early`, `converse(text, image, hint)`, `voice_log`.

**Test scenarios:**
- Guard: "what's the AQI right now" maps to `aqi`, "remind me at 6 to call mum" to `reminder`, "what did I tell you about my dog" to `memory`, "play Kesariya" to the fast lane (not the guard), "why is the sky blue" to None.
- Router (mocked Anthropic):
  - `SELF general Shadow.` gives a self answer, with no Hermes call.
  - "what's 12 times 8" with `SELF maths 96.` is answered without Hermes.
  - `SELF general It's 32 degrees.` is rerouted to Hermes (digit).
  - Garbage or a timeout goes to Hermes with the generic acknowledgement.
- Guard: "who won yesterday's match" goes to Hermes without a router call.
- Follow-up: a guard hit like "the score now is 145 for 3" with router `IGNORE` ends silently.
- The recent-turns ring includes a Hermes answer, so "and tomorrow?" after a weather answer is routed with context.
- `voice_events`:
  - A guard hit emits the acknowledgement first, then Hermes's sentences. The Hermes request carries the "desk already said" hint.
  - `IGNORE` in a follow-up emits `end` with no speech.
  - `UNCLEAR` twice in a row: "Sorry?" then a silent end.
- The voice log records the route and acknowledgement key per turn.

**Verification:** on the phone, "what's the AQI" plays "Checking the AQI." about 1 s after the tick, then the answer. "Give me a cat name" is answered without Hermes.

### U5. Brevity in code

**Goal:** spoken output is never long or chatty, whoever wrote it.

**Requirements:** R3.

**Dependencies:** none.

**Files:** `server/moggr/voice.py` (`Sentences`, `speakable`), `server/moggr/app.py` (voice path uses the capped splitter), `server/tests/test_voice.py`.

**Approach:**
- `Sentences` takes a sentence cap (default unlimited, 2 on the voice path).
- A filler filter strips a leading greeting, the owner's name with a comma, and openers ("Sure!", "Got it.", "Great question."). It also drops trailing offers from an explicit list only ("Anything else?", "Let me know if…", "Want me to do anything else?") and sign-offs.
- If the reply ends with any other question, that question is always spoken, dropping a middle sentence if needed to stay within two.
- When the cap drops content, a pre-recorded "More on screen." clip plays last.
- The `reply` sent to the deck stays complete.

**Test scenarios:**
- "Hey Devesh, it's 32 degrees. Humidity is high. Anything else?" is spoken as "It's 32 degrees. Humidity is high."
- "Found two Priyas. Sharma messaged yesterday. Which one?" is spoken as "Found two Priyas. Which one?"
- "Draft ready. Want me to send it?" keeps the question.
- "Sure! Done, reminder set for 6." is spoken as "Done, reminder set for 6."
- A four-sentence answer speaks two, then "More on screen.", and keeps four in `reply`.
- First-clause streaming still works with the cap.

**Verification:** the voice log shows no spoken turn over two sentences.

### U6. Desk journal: complete memory

**Goal:** no desk exchange is lost before Hermes sees it.

**Requirements:** R5.

**Dependencies:** U4 (`SELF` turns write to it).

**Files:** `server/moggr/journal.py` (new: append, pending, mark-delivered, file-backed), `server/moggr/app.py` (`remember` writes the journal; `converse` reads pending and marks delivered on success; the idle flush task), `server/tests/test_journal.py` (new), `server/tests/test_voice.py`.

**Approach:**
- **Storage.** An append-only JSONL with entry ids and `delivered` records (KTD5). Pending means not yet marked delivered.
- **`converse`.** It prepends the newest 30 pending entries and marks those delivered after the stream finishes without `HermesError`. A disconnect mid-stream (the owner interrupted) leaves them pending.
- **Idle flush.**
  - A background task checks every minute. It sends the flush turn when entries are pending and no voice or chat turn has run for 3 minutes.
  - The flush takes a quiet path: `hermes.stream_reply` on the desk session, with no hub publishing.
  - It is cancelled by any incoming voice or chat request before that request checks `chat_lock`.
  - A failure doubles the retry wait, up to 30 minutes.
- **Restart.** The journal survives restarts and replaces the in-memory `aside`.

**Patterns to follow:** `remember`/`aside` semantics in `converse`; `background()`; JSON-lines writing in `voice_log`.

**Test scenarios:**
- Two fast-lane exchanges then a Hermes turn: both are prepended once. After success they are not prepended again.
- Hermes fails mid-stream: the entries stay pending and are prepended next time.
- After a restart (new app instance, same data dir), pending entries are still prepended.
- Idle flush: entries pending and no turn for 3 minutes give exactly one quiet Hermes request containing them, and nothing is published to the hub. With no entries pending, no request.
- A voice turn arriving during a flush is answered, not given 409. The flush's entries stay pending.
- 40 pending entries: `converse` sends the newest 30 and marks only those. The flush sends and marks the other 10.
- Hermes fails twice: the second flush attempt waits twice as long as the first.
- A disconnect (generator closed) after the first delta leaves the entries pending.

**Verification:** after a session of fast-lane commands and no Hermes question, Hermes's session shows the flush turn with those exchanges within about 4 minutes.

---

## Scope Boundaries

- No realtime or speech-to-speech model, no streaming STT, no new STT vendor, no wake-word training for a bare "Zoro".
- Hermes's own config, tools and persona are unchanged, apart from per-turn hints.

### Deferred to Follow-Up Work

- Exactly-once memory ingestion with gateway acknowledgements (Sol's stricter design), if duplicates or gaps show up in practice.
- Dynamic STT hints from the owner's Spotify artists and today's meeting titles.
- Fewer Hermes model calls on tool turns (merging tools): the biggest remaining latency lever per Alexa+.
- A realtime voice as the TTS for long answers, if Kokoro's speed on long text becomes the bottleneck.

---

## Risks & Dependencies

| Risk | Mitigation |
|---|---|
| Wake word misses the owner over Zoro's playback, or Zoro's voice triggers it | U1 measures first. Voice barge-in defaults on only if clean. Tap barge-in always works. |
| Router answers a personal or current question itself | Code guard first, validation of SELF text, Hermes on any doubt. Logged per turn for review. |
| Router adds latency to Hermes-bound turns the guard misses | About 0.65–0.8 s, measured. Then the acknowledgement plays at once. The guard catches the common cases with no model call. |
| 400 ms end-of-speech cuts mid-sentence pauses | Voice log shows truncated "heard" text. The deck tune can raise it; native needs a rebuild. |
| Idle flush blocks a voice turn | The flush can be cancelled: any voice or chat request cancels it first. Its entries stay pending. |
| A new turn right after a barge-in hits a still-held `chat_lock` | The new turn waits briefly for the lock instead of returning 409. |
| The wake-word gate's noise floor drifts up during long playback, making the owner harder to hear | U1's 30-minute run shows it. Production answers are two sentences. |
| Acknowledgement plus Hermes's opener repeats ("Checking… Let me check…") | The hint tells Hermes what was said. The filler filter strips "Let me check" openers. |

---

## Open Questions

### Deferred to Implementation

- Whether `gpt-transcribe` on the REST endpoint accepts a `prompt` field alongside `keywords[]`.
- The exact keyword tokens for "stop Zoro" (`▁ST O P ▁ Z OR O` is the expected spelling), checked against the model's token list by `keywordLineOk`.
- Whether `AcousticEchoCanceler` attaches to the wake recorder's session on the Moto, and whether it helps (U1).
- How Hermes's API server treats a run whose client disconnected, and two requests on one session key (U2, before wake-during-thinking).

---

## Sources & Research

- Document review, 2026-11-14 (feasibility and adversarial), shaped:
  - the cancellable flush and per-entry delivery;
  - SELF categories and the follow-up IGNORE veto;
  - the recent-turns ring;
  - question-preserving brevity;
  - the busy-only keywords and clean mid-answer capture;
  - the U1 protocol.
- Session scratchpad:
  - `assistant-sol/REPORT.md`: measured routing (fast models 10/10, existing matcher 7/10), stage latencies, first-audio comparison of Kokoro vs realtime, and the memory gaps in `aside`.
  - `assistant-opus/REPORT.md`: Alexa+ (re:Invent 2025 AMZ305), OpenAI voice and GPT-Live prompting and delegation docs, Gemini Live tool modes, Talker-Reasoner, Letta sleep-time memory, turn-taking timing.
  - `latency-sol/REPORT.md`: today's pipeline stage medians.
- Live-mode failure transcripts and diagnosis, 2026-11-14 (removed code backed up in scratchpad `live-backup/`).
