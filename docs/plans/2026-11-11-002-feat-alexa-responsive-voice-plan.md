---
title: "feat: Alexa-responsive voice — hear normal speech, answer fast"
type: feat
status: active
date: 2026-11-11
---

# feat: Alexa-responsive voice — hear normal speech, answer fast

## Summary

Make "Hey Zoro" and the question after it work at normal speaking volume from across the desk, and cut the time from the end of your question to Zoro's first word. The plan has four steps. First, add logging, so one session with the phone shows where the audio and the time go. Then fix the three places that drop quiet speech. Then remove the waits after you stop talking. Finally, let the phone keep recording straight from "Hey Zoro" into the question. Live transcription is a conditional last phase. Training a custom wake-word model is deferred.

---

## Problem Frame

The owner has to shout for Zoro to respond, and answers feel slow. Opus 5.5 and GPT 6.1 Sol each audited the pipeline on its own. They agree on these causes:

- **The wake-word silence gate drops quiet speech.** The battery gate in `WakeWordService` (fixed RMS 40, about −58 dBFS) discards audio before the spotter sees it. Normal speech from 1.5–2 m arrives at about that level. Its only level log runs on a hit, so misses leave no trace.
- **The question recorder is stricter than the wake word.** `openMic()` asks for phone-call echo cancellation and noise suppression. On the Moto that is call-mode processing, which treats distant speech as noise. The recorder also has a hard cutoff, `VAD.minLevel 0.012` (about −38 dBFS, roughly 20 dB above the wake gate), so quiet speech gets "Didn't hear anything" after 6 s or is cut off mid-sentence.
- **Nothing records for 0.7–1.5 s after "Hey Zoro".** The service releases the mic on a hit. The page then has to open its own mic (about 0.4 s) and play the 260 ms chime before recording. "Hey Zoro, what's the weather" in one breath loses its first words.
- **The waits pile up after you stop talking.** A fixed 800 ms wait for silence. The whole recording is uploaded before STT starts (about 1 s). The first spoken piece is synthesized in full before playback, up to 4 s when a long opener has no comma. The only measurements, in `deploy/README.md`, are about 3 s for fast-lane answers and 4.5 s for Hermes answers, counted from the end of speech.
- **Server timings are invisible.** The service has no `logging.basicConfig`, so the `moggr.*` INFO lines (the stt and tts timings) are probably being dropped.

---

## Requirements

**Hearing**
- R1. "Hey Zoro" at normal speaking volume wakes the deck from 1–2 m, without more false wakes per hour than today.
- R2. A question at normal volume is recorded in full: not cut off mid-sentence and not answered with "Didn't hear anything".
- R3. "Hey Zoro, <question>" said in one breath works, with no words lost after the wake word.

**Speed**
- R4. From the end of the question to Zoro's first audio: about 1.5 s or less for fast-lane commands, and about 2.5 s or less to the first sentence of a Hermes answer. These are measured targets, not guarantees.

**Evidence**
- R5. One logged session on the phone gives, for every turn, the time spent in each stage and the speech levels, including the attempts that missed.

**No regressions**
- R6. Tap to talk, follow-ups without the wake word, tap to stop Zoro, notices, Sleep, and the wake-from-screen-off flow keep working.
- R7. The wake word still skips the model in a truly silent room, so the battery work stays in place.

---

## Key Technical Decisions

- **Measure first, then tune.** Every threshold change (the wake gate, the recorder's speech cutoff, the end-of-speech wait, the mic processing) needs calibration on the device. So the logging lands first, as its own unit, and the tuning units ship with conservative defaults plus a runtime override for calibration.
- **One turn ID across phone, deck and server.** The wake hit's `elapsedRealtime` is already sent as `EXTRA_AT`; it becomes the turn ID. It travels as `window.moggr.wake(turn)`, then `voice.talk({ turn })`, then an `X-Moggr-Turn` header on `/api/voice` and `/api/speak`. Taps use `tap-<ms>`. Log lines carry durations, not raw clock times, because the phone, WebView and server clocks differ.
- **Web logs reach logcat through a trusted `Bridge.log`.** It follows the existing `trusted` guard pattern in `Bridge.kt`. A `console.info` fallback keeps it working in a desktop browser. One `adb logcat -s moggr` then shows the whole turn.
- **The wake gate adapts instead of using a fixed level.** It learns the room's noise floor from quiet chunks and opens a fixed margin above it, with a low absolute minimum. The room's own noise still keeps it closed (R7), and normal speech now opens it. Gate-open time is logged, so the battery cost can be seen.
- **Questions are recorded without phone-call processing.** Echo cancellation and noise suppression turn off while voice barge-in is off (`BARGE.voice = false`). The mic is already closed whenever Zoro speaks, so the echo canceller never had anything to remove. AGC stays on unless the calibration session shows it hurts. Re-enabling voice barge-in later must switch echo cancellation back on, and the code gets a comment saying so.
- **The noise floor comes from the last measured value, not the first 300 ms of each turn.** The recorder keeps the last quiet floor it measured, so speech in the first 300 ms counts as speech, not as noise.
- **The first spoken piece is capped by length as well as by punctuation.** If no comma, colon or dash falls within about 60 characters, the first piece splits at the last space before that. The rest of the answer keeps whole sentences.
- **The server starts synthesizing as soon as it sends a "say".** It starts the first pieces of a turn early and keeps them in a short-lived cache keyed by turn and text. `/api/speak` then awaits the cached result. The API is unchanged, and the TTS lock still keeps synthesis in order.
- **The phone records the whole wake turn itself (the no-gap handoff).** After a hit, `WakeWordService` keeps its recorder running instead of releasing it. The pre-roll ring covers the hit delay. It finds the end of speech natively with the same RMS rules as the web recorder and writes a 16 kHz WAV to the app's cache. The page then reads that WAV through the bridge and posts it to `/api/voice`. Tap-to-talk and follow-ups stay on the web recorder, because they don't have the gap.
- **The wake chime plays on top of the recording.** It's a 0.2 s two-tone beep, and STT ignores it. The native endpointer ignores the chime window when deciding that speech has started, but keeps that audio in the clip, so words spoken during the chime survive.
- **Live transcription is conditional.** It runs only if the logs show STT is still a top-two cost after the earlier units. When it runs, it uses OpenAI live transcription with the existing key, and keeps the batch path as the fallback.

---

## High-Level Technical Design

### Wake turn: today vs. after U7

```mermaid
sequenceDiagram
    participant You
    participant WW as WakeWordService (:wake)
    participant Act as HomeActivity
    participant Page as Deck (WebView)
    participant Srv as Server

    Note over You,Srv: Today
    You->>WW: "Hey Zoro, what's the weather"
    WW->>WW: hit → release mic
    WW->>Act: ACTION_WAKE
    Act->>Page: moggr.wake()
    Page->>Page: open mic (~0.4 s) ∥ chime (0.26 s)
    Note over You,Page: "what's the" lost here
    Page->>Page: record → wait 800 ms of silence
    Page->>Srv: POST /api/voice (webm)

    Note over You,Srv: After U7
    You->>WW: "Hey Zoro, what's the weather"
    WW->>WW: hit → keep recording from pre-roll
    WW->>Act: ACTION_WAKE (turn id)
    Act->>Page: moggr.wake(turn) → listening UI + chime
    WW->>WW: native endpoint → turn.wav in cache
    WW->>Act: ACTION_TURN_AUDIO (turn id)
    Act->>Page: moggr.turnAudio(turn)
    Page->>Page: Bridge.readTurn(turn) → bytes
    Page->>Srv: POST /api/voice (wav)
```

### Latency budget: where the time goes, and which unit targets it

| Stage | Today (estimate) | Unit | Target |
|---|---|---|---|
| Wake hit → recording | 0.7–1.5 s, with words lost | U7 | 0, nothing lost |
| End of speech detected | 800–850 ms fixed | U5 | ~500–600 ms, calibrated |
| Upload + STT | ~1.1–1.3 s | U8 (conditional) | ~0.3 s after speech ends |
| First "say" → first audio | 1–1.5 s, outliers 4 s | U6 | ~0.5–0.8 s |
| STT cloud failure → local | up to ~4.7 s | U6 | bounded, ~3.5 s |

---

## Implementation Units

### Phase A — Evidence

### U1. Turn ID and correlated timing logs (phone, deck, server)

**Goal:** One `adb logcat -s moggr` session plus the server journal explains each turn stage by stage, including missed wake attempts.
**Requirements:** R5.
**Dependencies:** none.
**Files:** `android/app/src/main/java/dev/moggr/launcher/WakeWordService.kt`, `android/app/src/main/java/dev/moggr/launcher/HomeActivity.kt`, `android/app/src/main/java/dev/moggr/launcher/Bridge.kt`, `deck/app.js`, `deck/store.js`, `deck/lib/voice.js`, `server/moggr/app.py`, `server/moggr/voice.py`, `android/app/src/test/java/dev/moggr/launcher/BridgeTest.kt`, `server/tests/test_voice.py`, `deck/app.test.mjs`.
**Approach:**
- **Native wake logs**, all under tag `moggr`:
  - The capture setup: source, rate, whether AGC, NS and AEC are available, and whether unprocessed capture is supported.
  - Every 60 s: noise-floor percentiles, the share of time the gate was open, and decode time.
  - Each time the gate opens and closes: peak, mean and duration, plus whether a hit came. The rows without a hit are the misses.
  - The hit itself: keyword, turn ID and peak level.
- **Native handoff logs:** wake received, page ready, and JS dispatched, each with its delay and whether the screen was off or the phone locked.
- **Web logs:** mic open with the actual `getSettings()`, recorder start with the floor, speech start, and speech end with the reason and the RMS percentiles from the existing 50 ms tick. Then request sent, "heard", first "say", first TTS received, and first `playing`. The turn ends with a one-line summary.
- **Server logs:** turn the `moggr.*` INFO logs on in `main()`. Log per-turn body received, STT duration and backend (cloud or local), lane (fast or Hermes), first Hermes text, each "say", and done. For `/api/speak`, log the wait for the TTS lock separately from synthesis time.
- **Turn ID:** passed as described in Key Technical Decisions. A missing header logs as `turn=-` and doesn't block anything.
- **Privacy:** no audio, credentials or full transcripts in the routine logs. The "heard" line is cut to 40 characters.

**Patterns to follow:** the `trusted` guard on existing `@JavascriptInterface` methods in `Bridge.kt`, and the existing `log.info("stt cloud …")` style in `server/moggr/voice.py`.
**Test scenarios:**
- `Bridge.log` from an untrusted page writes nothing; from a trusted page it writes one line with the `web` prefix.
- `/api/voice` with an `X-Moggr-Turn` header puts that ID in its log records (captured with pytest `caplog`); without the header the turn logs as `-`.
- `/api/speak` logs the lock wait and the synthesis time as separate fields.
- The deck's turn summary helper, a pure function, computes each stage's duration from a list of timestamped events, and leaves a field empty when its event is missing (for example, a turn that never spoke).

**Verification:** a tap turn and a wake turn on the phone each produce a full set of correlated lines on the phone and the server, and a missed "Hey Zoro" shows up as a gate-open line with no hit.

### U2. Calibration overrides

**Goal:** Let the calibration session try different thresholds and mic settings without rebuilding the app.
**Requirements:** R1, R2, R5.
**Dependencies:** U1.
**Files:** `deck/lib/voice.js`, `android/app/src/main/java/dev/moggr/launcher/WakeWordService.kt`, `android/app/src/main/java/dev/moggr/launcher/Bridge.kt`, `deck/app.test.mjs`.
**Approach:**
- **Deck:** reads a JSON override from `localStorage` (`moggr.voiceTune`) on top of the `VAD` constants and the mic constraints. It's set from Chrome remote debugging. Reads are in try/catch, and the built-in defaults apply when nothing is set.
- **Wake service:** reads the gate's margin and minimum from a small shared-preferences file. A trusted bridge call sets them, so the page can pass them on.
- Every override that's in effect gets logged once, at the start of the turn.
- These are debugging aids, not user settings; there's no UI.

**Test scenarios:**
- With no override, the effective `VAD` equals the built-in constants.
- A partial override, such as only `endSilence`, changes that field and keeps the others.
- A malformed override is ignored, falls back to the defaults, and doesn't throw.

**Verification:** changing an override and starting a new turn shows the new value in that turn's logs.

### Phase B — Hear normal speech

### U3. Adaptive wake-word gate

**Goal:** The spotter hears normal speech from across the desk, and still sleeps in a quiet room.
**Requirements:** R1, R7.
**Dependencies:** U1.
**Files:** `android/app/src/main/java/dev/moggr/launcher/WakeWordService.kt`, `android/app/src/test/java/dev/moggr/launcher/BatteryTest.kt`.
**Approach:**
- `EnergyGate` keeps a slow-moving estimate of the noise floor, updated only from chunks below the opening level. It opens at the higher of an absolute minimum and the floor times a margin. The defaults are a minimum of about 12 and a margin of about 3× (+10 dB). Both get calibrated in the session.
- The pre-roll, the hang time and the feed-the-pre-roll-on-open behavior stay as they are.
- The gate, the ring buffer and the unfed count reset whenever the recorder is recreated, so a new recorder can't inherit stale pre-roll (a GPT finding).
- Keyword boost and threshold (`keywords.txt`) stay unchanged in this unit. Both audits say not to loosen them until the logs show the audio actually reaches the spotter.

**Patterns to follow:** the existing pure `EnergyGate` and its tests.
**Test scenarios:**
- Steady quiet at RMS 8 never opens the gate, and the floor settles near 8.
- Once the floor has settled at 8, a chunk at 30 opens the gate, though the old fixed level of 40 would not.
- In a loud room (floor about 60), a chunk at 90 doesn't open it, and one at 200 does.
- Loud chunks don't pull the floor up: after a 2 s burst of speech, the floor stays near the earlier quiet level.
- The absolute minimum holds: in a near-silent room (floor about 1), a chunk at 5 doesn't open it.
- The hang time and the pre-roll behave as in the existing tests.

**Verification:** in the calibration session, normal-voice "Hey Zoro" at 1–2 m opens the gate every time, and the logged gate-open share in a quiet room stays low.

### U4. Question recording that hears quiet speech

**Goal:** Normal-volume questions are recorded in full, and a short command said immediately still counts.
**Requirements:** R2, R6.
**Dependencies:** U1, U2.
**Files:** `deck/lib/voice.js`, `deck/app.test.mjs`.
**Approach:**
- **Mic processing:** `openMic()` asks for no echo cancellation and no noise suppression while `BARGE.voice` is false. AGC stays on by default; U2 can override it.
- **Noise floor:** the first 300 ms is no longer a deaf calibration window. The recorder starts from the floor measured in the previous turn, or a stored default on the first turn, and keeps updating it from quiet frames.
- **Speech cutoff:** `VAD.minLevel` is lowered to a value matched to the unprocessed signal, and calibrated in the session. Follow-ups stay stricter than wake turns, so room noise doesn't open a turn.
- **Size check:** the fixed 2 KB minimum is replaced with "speech was detected, or a short clip had a loud peak". A real "stop" or "pause" is no longer dropped because the encoded file is small.

**Patterns to follow:** the pure `vadStep`, `isLoud` and `bargeStep` functions and their tests from recorded phone traces in `deck/app.test.mjs`.
**Test scenarios:**
- Speech at RMS 0.006 with a floor of 0.001 counts as speech for a wake turn. Under today's rules it was rejected.
- Speech beginning in the first 100 ms of the recording counts as speech; no calibration window swallows it.
- A follow-up still needs several loud frames in a row, so a single click at 0.05 doesn't open it.
- A pause between syllables shorter than `endSilence` doesn't end the recording at the lower level.
- A one-word command whose clip is under 2 KB but had a clear peak is sent, and an equally small silent clip is not.
- Replaying the existing phone traces in `deck/app.test.mjs` gives the same results, other than the documented level change.

**Verification:** in the calibration session, a normal-voice question from 1–2 m comes back with the right "heard" text 9 times out of 10, and a quiet room doesn't trigger follow-ups.

### Phase C — Answer faster

### U5. Shorter end-of-speech wait

**Goal:** Stop recording sooner once you finish talking.
**Requirements:** R4.
**Dependencies:** U1, U4.
**Files:** `deck/lib/voice.js`, `deck/app.test.mjs`.
**Approach:**
- Set `VAD.endSilence` from the pauses logged inside sentences in the calibration session. The target is about 500–600 ms, but not so short that natural pauses get cut.
- Follow-ups and wake turns share the value unless the data says otherwise.

**Test scenarios:**
- 550 ms of silence after speech stops the recording at the new setting.
- A 400 ms pause inside a sentence doesn't stop it.

**Verification:** the logged end-of-speech delay drops by the expected amount, and no logged turn is cut off mid-sentence.

### U6. First audio sooner on the server

**Goal:** Zoro starts talking sooner after the answer begins, and an STT outage doesn't add seconds.
**Requirements:** R4.
**Dependencies:** U1.
**Files:** `server/moggr/voice.py`, `server/moggr/app.py`, `server/tests/test_voice.py`, `server/tests/test_chat.py`.
**Approach:**
- **First piece:** in `Sentences._emit`, when the first piece of a turn is longer than about 60 characters and has no comma, colon or dash in its first 60, split it at the last space before 60. Later pieces keep whole sentences.
- **Early synthesis:** when `voice_events` sends a "say", it also starts synthesis in a background thread and caches the result by turn and text. The cache is limited to a few seconds and a few entries, and is cleared when the turn ends or the deck disconnects. `/api/speak` uses the cached result if there is one, or synthesizes as today if not.
- **STT timeout:** the cloud timeout is set from the logged cloud STT p95, with about 2 s as the starting point, so a failure falls back to local Whisper sooner.

**Patterns to follow:** `background()` in `server/moggr/app.py` for task lifetime, and the existing `Sentences` tests.
**Test scenarios:**
- A 120-character first sentence with no punctuation splits at a word boundary before 60 characters, with nothing lost or repeated.
- A long first sentence that has a comma early still splits at the comma, as today.
- The second and later sentences are never split by length.
- A "say" starts synthesis; a later `/api/speak` for the same turn and text returns the cached WAV without synthesizing again (a fake `Voice` counts the calls).
- `/api/speak` with text that isn't in the cache still synthesizes.
- If the turn is cancelled mid-stream, its cache entries are dropped, and a later `/api/speak` synthesizes fresh.
- A failed cached synthesis makes `/api/speak` answer the same way as today's synthesis failure.
- A cloud STT timeout falls back to local Whisper; this is the existing test with the new timeout.

**Verification:** the logged gap from the first "say" to the first `playing` shrinks, and no long-opener outliers above about 1.5 s remain.

### Phase D — No gap after the wake word

### U7. Native wake-turn capture

**Goal:** "Hey Zoro, <question>" in one breath works, and wake turns skip the WebView's mic startup altogether.
**Requirements:** R3, R4, R6.
**Dependencies:** U1, U3, U4 (to match the recorder's endpointing rules), U5.
**Files:** `android/app/src/main/java/dev/moggr/launcher/WakeWordService.kt`, `android/app/src/main/java/dev/moggr/launcher/HomeActivity.kt`, `android/app/src/main/java/dev/moggr/launcher/Bridge.kt`, `deck/lib/voice.js`, `deck/app.js`, `deck/store.js`, `server/moggr/app.py`, `server/moggr/voice.py`, new `android/app/src/test/java/dev/moggr/launcher/TurnCaptureTest.kt`, `deck/app.test.mjs`, `server/tests/test_voice.py`.
**Approach:**
- **Keep recording after a hit.** The service records on from just after the keyword, using the pre-roll ring to cover the hit delay. It runs a pure native endpointer (the same speech, no-speech and max-length rules as `vadStep`) and writes `turn-<id>.wav` into the app's cache directory. That directory is shared by both of the app's processes.
- **Native → page.** When the clip is done, the service sends `ACTION_TURN_AUDIO` with the turn ID. `HomeActivity` calls `window.moggr.turnAudio(id)`. The page then reads the clip with a trusted `Bridge.readTurn(id)`, which returns base64 and deletes the file, and posts it to `/api/voice` as `audio/wav`. Turns with no speech send a "no speech" event instead.
- **The page during a native turn.** It shows "listening" at once and plays the chime without opening its own mic. A tap cancels the turn through a trusted `Bridge.cancelTurn()`. Follow-ups after the answer use the web recorder as today. The wake service resumes listening when the conversation ends, through the existing `Bridge.listen`.
- **Server.** `transcribe_cloud` and local Whisper take the request's real content type and filename instead of a hard-coded webm.
- **Fallback.** If the page can't use a native clip (an old page, an untrusted page, or a read failure), the turn falls back to today's web recorder.

**Technical design (directional):** the native endpointer is a small pure state machine: waiting, then speaking, then done or no-speech. It's fed one RMS value per chunk and a time, so it can be tested the same way as `EnergyGate`. The chime window only stops the chime itself from counting as speech; that audio is still recorded.
**Patterns to follow:** `EnergyGate` (pure and tested), the `ACTION_WAKE` and `pendingWake` handling in `HomeActivity`, the `trusted` bridge guard, and the `turn()` flow in `deck/lib/voice.js`.
**Test scenarios:**
- Endpointer: steady speech, then 550 ms of quiet, ends as done, and the clip covers the whole speech.
- Endpointer: no speech for the no-speech timeout ends as no-speech.
- Endpointer: the chime-sized burst at the start, with no speech after it, ends as no-speech, not done.
- Endpointer: speech that starts during the chime window and continues counts as speech, and is kept in the clip.
- Endpointer: speech longer than the maximum length ends as done at the maximum.
- WAV writer: the header says 16 kHz, mono, 16-bit, and the data length matches the sample count.
- `Bridge.readTurn` from an untrusted page returns nothing and leaves the file; from a trusted page it returns the bytes once and deletes the file, so a second read returns nothing.
- Page: `moggr.turnAudio` for the current turn posts a WAV; one for a stale turn ID is ignored.
- Page: a tap during a native turn calls `cancelTurn` and ends with no request sent.
- Page: a read failure falls back to the web recorder within the same turn.
- Server: `/api/voice` with an `audio/wav` body passes `audio/wav` and a `.wav` filename to cloud STT.

**Verification:** on the phone, "Hey Zoro what time is it" in one breath is heard in full. The logged time from wake to recording is about 0 s, and taps and follow-ups behave as before.

### Phase E — Conditional

### U8. Live transcription (only if the logs justify it)

**Goal:** Remove most of the upload and STT wait by transcribing while you speak.
**Requirements:** R4.
**Dependencies:** U1, U7. **Gate:** after U5–U7, the logs still show STT as one of the two biggest costs in a turn.
**Files:** `server/moggr/app.py`, `server/moggr/voice.py`, `deck/lib/voice.js`, `android/app/src/main/java/dev/moggr/launcher/WakeWordService.kt`, `server/tests/test_voice.py`, `deck/app.test.mjs`.
**Approach:**
- A new authenticated WebSocket route streams the audio to OpenAI live transcription. On the phone the source is native PCM for wake turns and recorder chunks for web turns.
- The provider's end-of-turn signal replaces the client endpointer when it is available.
- The batch `/api/voice` path stays as the fallback, and fast-lane intents run only on the final transcript, never on partial text.

**Test scenarios:**
- The final transcript from a fake provider drives the same "heard → say → done" events as the batch path.
- A provider disconnect partway through falls back to the batch path with the buffered audio.
- A partial transcript never triggers a fast-lane action.
- The route rejects connections without the pairing cookie, like the other `/api/*` routes.

**Verification:** the logged gap from the end of speech to "heard" drops below about 400 ms.

---

## Scope Boundaries

### Deferred to Follow-Up Work
- **A custom "Hey Zoro" wake-word model.** The owner confirmed this comes later. The plan is openWakeWord-style training:
  - Training data: synthetic Kokoro and Piper voices with room, distance and noise augmentation, plus hard negatives ("zero", "sorry", "Zoro" alone).
  - Validation: on the owner's own recordings from U1's logging.
  - Rollout: it runs silently next to sherpa-onnx before taking over.
- **Native echo cancellation with a playback reference**, which is what would let voice barge-in work again.
- **Model and source A/B tests,** to be run only if the logs point at them:
  - fp32 vs. int8 encoder;
  - 100 ms vs. 200 ms wake reads;
  - VOICE_RECOGNITION vs. UNPROCESSED vs. MIC;
  - a fixed digital gain before the spotter.
- **Streaming TTS audio,** meaning playable audio before a piece is fully synthesized.

### Outside scope
- New hardware: a USB mic array or a smart speaker.
- Changing the wake phrase.

---

## Risks & Dependencies

- **False wakes.** A more sensitive gate combined with the already permissive keyword threshold (`#0.02`) could wake on the TV. Mitigation: U1 logs every gate-open period and every hit, and the session counts false wakes per hour before and after U3.
- **Ducked Mac music in the recordings.** With noise suppression off, Mac music bleeds more into questions. Ducking stays as it is. The calibration session includes a run with music playing.
- **Battery.** An adaptive gate opens more often in a noisy room. Mitigation: the share of time the gate is open is logged every minute, and the margin is tuned from that.
- **Two processes.** The wake service runs in its own `:wake` process, so the handoff goes through a file and an intent, not shared memory. Old clips are deleted when read and swept on service start.
- **WebView audio is the device's call.** Which Android audio source WebView picks for each constraint isn't documented. The logged `getSettings()` and RMS levels decide what the defaults should be, not assumptions.

---

## Documentation / Operational Notes

**Calibration session.** This is the owner's part, with the phone connected after U1–U4 ship.
- **The script:** say "Hey Zoro, what time is it" in a normal voice, 10 times each at 0.5 m, 1 m and 2 m. Do it once with the music off and once with the Mac music ducked.
- **Add a few more cases:** tap-to-talk questions, one-breath "Hey Zoro, …" commands, and an hour of normal room noise with the TV on to count false wakes.
- **Reading it:** `adb logcat -v epoch -s moggr` on the phone and `journalctl -u moggr-server` on the droplet, matched by turn ID.
- **Setting the gate and the cutoff:** set the wake gate at about half of the quietest 2 m peak, and keep it above the room's 90th-percentile noise floor. Set the recorder's cutoff and end-of-speech wait from the logged speech levels and the pauses inside sentences.
- **Afterwards:** update `deploy/README.md` with the new measured latencies.

---

## Sources & Research

- **The two audits.** Opus 5.5 and GPT 6.1 Sol each ran a read-only audit with web research on 2026-11-11, both from the same brief.
  - **Both found:** the gate threshold, the recorder's speech cutoff and its first 300 ms of calibration, the call-mode processing in `openMic`, the handoff gap, the 800 ms end-of-speech wait, and splitting the first sentence.
  - **Opus only:** INFO logs being dropped on the server, early TTS synthesis on the server, and the STT fallback timeout.
  - **GPT only:** resetting the gate state when the recorder is recreated, the 2 KB clip filter, and separate TTS lock-wait logging.
- **Android:**
  - The CDD §5.4 on VOICE_RECOGNITION calibration and its "no AGC or NS by default" rule.
  - The `MediaRecorder.AudioSource` and `AutomaticGainControl` references.
- **Wake word:**
  - sherpa-onnx's keyword-spotting docs: keyword boost and threshold syntax, and the defaults of 1.0–1.5 and 0.25.
  - openWakeWord's training approach, for the deferred custom model.
- **Endpointing and streaming:**
  - Amazon's two-pass endpoint detection (arXiv 2401.08916) and the Alexa endpointing blog: endpointing driven by the recognizer, with a hard pause limit.
  - The OpenAI live transcription and realtime VAD docs, for U8.
  - Home Assistant's Assist pipeline: streamed audio and staged events from a weak device.
