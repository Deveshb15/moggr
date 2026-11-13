---
title: "fix: Battery optimization for the desk deck"
type: fix
status: active
date: 2026-11-11
---

# fix: Battery optimization for the desk deck

## Summary

Cut moggr's battery and energy use without a custom ROM and without changing how the app looks or behaves: same brightness, same animations, same Spotify responsiveness. Only the code gets cheaper. The one new behavior is the Sleep button the owner asked for. The phone stays a normal phone, and the "Hey Zoro" wake word keeps working. Two independent audits (Opus 5.5 and GPT 6.1 Sol) found the drains. This plan fixes the ones both rank as worth the code.

---

## Problem Frame

moggr turns the phone into an always-on desk device. Today:
- The screen never rests, day or night.
- The web deck redraws every frame because of idle animations.
- The deck polls Spotify every 2 s.
- The wake-word model decodes every 100 ms of audio, even in silence.

There's no sleep mode. And with the screen off, the wake word can't turn it back on.

---

## Requirements

- R1. The screen can sleep. A Sleep button blacks out the deck at once and lets the phone's normal screen timeout turn the panel off.
- R2. "Hey Zoro" wakes the screen and starts a voice turn, even when the screen is off or the phone is locked.
- R3. No low-power behavior: no idle dimming, no night-time screen-off, no slower Spotify updates. The screen stays on at the phone's brightness until you press Sleep.
- R4. Animations look the same, but run on the GPU compositor (transform/opacity) where they can, instead of re-laying out the page every frame.
- R5. Spotify is still polled every 2 s while you can see the deck, and not at all while the deck is hidden.
- R6. The wake-word loop skips inference in silence without missing the start of "Hey Zoro".
- R7. Work done while the deck is hidden or the activity is stopped is minimal.
- R8. The current features keep working: spoken notices, the Focus chime, Spotify controls, the end-of-track refresh and pairing.

---

## Key Technical Decisions

- **Native code owns the screen.** HomeActivity decides `FLAG_KEEP_SCREEN_ON` and window brightness from the Sleep state, whether a voice turn is running and whether the phone is locked. The JS `navigator.wakeLock` is removed, because it would keep the screen on no matter what native code decides.
- **Sleep doesn't force the screen off.** Turning the screen off directly needs device-admin `lockNow`, which is heavy and affects the normal phone. Instead, Sleep sets brightness to 0, shows a black overlay and clears keep-screen-on, so the phone's own timeout powers the panel off.
- **The wake word turns the screen on only for that turn.** `setTurnScreenOn(true)` and `setShowWhenLocked(true)` are set when `ACTION_WAKE` arrives and cleared in `onStop`. A normal power-button wake still shows the lock screen as usual.
- **`WebView.onPause()`/`onResume()` in `onStop`/`onStart`, without `pauseTimers()`.** Pausing all timers would stop the event stream, so spoken notices and the Focus chime would be lost while you're in another app. `onPause` hides the page (`document.hidden`, throttled timers, no rendering), and the JS skips work when hidden.
- **The energy gate keeps a pre-roll buffer.** It keeps about 0.4 s of audio from before the sound starts, feeds it in when the sound starts, and keeps decoding for about 1.5 s after the last loud chunk. The threshold is deliberately low (it is on-device calibration) and sits in one constant.
- **Spotify polling reschedules itself** through one timer (2 s, 60 s when no account is linked, stopped while hidden), with a guard so a slow old answer can't overwrite a newer one.

---

## Implementation Units

### U1. Screen policy: sleep, night, idle dim, and wake-word screen-on

**Goal:** R1, R2, R3, R8.

> Revised 2026-11-11 after owner feedback: idle dimming and quiet-hours screen-off were removed (they changed behavior). The policy is now only Sleep, voice turn and lock state.
**Files:** `android/app/src/main/java/dev/moggr/launcher/HomeActivity.kt`, `android/app/src/main/java/dev/moggr/launcher/Bridge.kt`, `deck/app.js`, `deck/store.js`, `deck/style.css`, `android/app/src/test/java/dev/moggr/launcher/BridgeTest.kt` (or a new `ScreenPolicyTest.kt`).
**Approach:**
- Add a pure function that decides keep-on and brightness from `(asleep, hour, idleMs)`. HomeActivity calls it from the activity lifecycle, from `onUserInteraction`, and from a 1-minute main-thread tick that runs only while started.
- Add a Bridge method `screen(mode)` with the modes `sleep` and `awake`. JS calls `awake` when a notice arrives and when a voice turn starts.
- In the dock, add a moon button that calls `native.screen('sleep')` and shows a black overlay. Tapping the overlay wakes the screen.
- On `ACTION_WAKE`: set the turn-screen-on and show-when-locked flags, clear sleep, then run the existing JS wake.
- Remove `wakeLock()`.

**Test scenarios:**
- Policy at 14:00, awake, idle 1 min: keep on, normal brightness.
- 14:00, awake, idle 6 min: keep on, dimmed.
- 23:30, awake: keep-on is off.
- 07:59 still counts as quiet hours; 08:00 doesn't.
- Asleep at any hour: keep-on off, brightness 0.

**Verification:** on the device, Sleep blacks the screen and the panel turns off after the system timeout. "Hey Zoro" with the screen off turns it on and starts listening.

### U2. Wake-word loop: energy gate, 200 ms reads, buffer reuse, retry backoff

**Goal:** R6.
**Files:** `android/app/src/main/java/dev/moggr/launcher/WakeWordService.kt`, plus a new test `android/app/src/test/java/dev/moggr/launcher/WakeGateTest.kt`.
**Approach:**
- Add a small pure gate class that takes a chunk's RMS and returns which chunks to feed: none, or the pre-roll plus the current chunk.
- The loop reuses one float buffer and reads 200 ms at a time.
- A failed AudioRecord retry backs off from 1 s to 30 s.

**Test scenarios:**
- Silence never opens the gate.
- A loud chunk opens it and the pre-roll chunks come out first.
- The gate stays open for the hang time after the last loud chunk, then closes.
- The pre-roll is capped at its size.

### U3. Deck rendering: idle animations and per-frame transitions

**Goal:** R4.

> Revised 2026-11-11: the idle orb animation, the Focus ring transition and the smooth progress bar are back as before. The progress bar now slides with `transform: scaleX` instead of `width`.
**Files:** `deck/style.css`, `deck/apps/focus.js`, `deck/apps/zoro.js`, `deck/apps/weather.js`, `deck/apps/music.js`, `deck/app.js`.
**Approach:**
- The orb animates only in the busy, listening and speaking states.
- Remove the `.bar span` width transition and the Focus ring's dash-offset transition.
- Focus ticks once a second and swaps its icon only when the state changes.
- Zoro and Weather skip rebuilding when their data hasn't changed.
- The transport row swaps the play/pause icon only when the state changes.
- The dock clock writes its text only when the time changes.

**Test expectation:** none. These are styling and render-guard changes; the existing `deck/app.test.mjs` covers the store logic.

### U4. Network cadence

**Goal:** R5, R7.
**Files:** `deck/store.js`, `deck/sw.js`, `server/moggr/events.py`, `android/app/src/main/assets/offline.html`, `deck/app.test.mjs`.
**Approach:**
- A pure `spotifyDelay(spotify)` helper picks the poll cadence. `refreshSpotify` reschedules itself through one timer and stops while the page is hidden.
- Playlists refresh hourly.
- Delete the empty service-worker fetch handler.
- Raise the event-stream keepalive to 45 s and send `retry: 15000`.
- The offline page probes with a backoff and its dot no longer animates.

**Test scenarios:**
- `spotifyDelay`: playing → 10 s, paused → 30 s, not connected → 60 s, null (not loaded yet) → 30 s.

### U5. WebView lifecycle

**Goal:** R7.
**Files:** `android/app/src/main/java/dev/moggr/launcher/HomeActivity.kt`.
**Approach:** call `web.onPause()` in `onStop` and `web.onResume()` in `onStart`.
**Test expectation:** none. This is lifecycle wiring that needs the device to verify.

### U6. Web mic cleanup and redraws that write the same text again (from the GPT 6.1 Sol audit)

**Goal:** R7.
**Files:** `deck/lib/voice.js`, `deck/lib/skins.js`, `deck/apps/home.js`.
**Approach:**
- `openMic` stops the mic tracks if AudioContext setup throws.
- `record` closes the mic if MediaRecorder creation throws.
- The 50 ms level timer is cleared after a tap-cancel too, not only when the voice check ends.
- The tile clock and the Home date write their text only when it changed. The Home tile clock's hidden date line is skipped.

**Test expectation:** none. These are failure-path cleanups and render guards; the existing voice tests cover normal turns.

---

## Scope Boundaries

### Deferred to Follow-Up Work
- Server-side Spotify polling, with changes pushed over `/events` (both audits suggest it). That removes phone polling entirely, but it's a server feature.
- Sending compressed speech audio instead of WAV from `/api/speak` (GPT #9). It needs an encoder on the droplet and adds latency; it only matters during conversations.
- Waking the paused wake-word worker on a notification instead of checking every 100 ms (GPT #14). The pause only lasts as long as a voice turn.
- Smaller album art and less blur. This mainly matters on OLED panels, and the progress-bar fix removes most of the per-frame cost already.
- Caching the app list until a package changes. It's low impact.
- A cached `Intl.DateTimeFormat` per time zone. It's low impact once nothing re-renders per frame.

### Outside scope
- A custom ROM, or turning the screen off through device-admin `lockNow`.

---

## Risks

- **Energy-gate threshold.** If it's too high, "Hey Zoro" is missed. It sits in one constant set low; tune it on the Moto.
- **Screen wake on Android 12.** `setTurnScreenOn` set from `onNewIntent` must wake the screen. Verify on the device. The fallback is a short `ACQUIRE_CAUSES_WAKEUP` wakelock.

---

## Sources & Research

- Opus 5.5 audit (16 findings) and GPT 6.1 Sol audit (15 findings), both run read-only on 2026-11-11. They agree on the top drains: the screen, Spotify polling, the idle orb animation, the progress-bar transition, WebView lifecycle, SSE pings and re-rendering on every poll.
- Found only by Opus: the wake-word energy gate, the service-worker fetch handler and the Focus tick rate.
- Found only by GPT: mic cleanup on errors, the cancelled level timer, compressed speech audio and redraws on the Home clock.
