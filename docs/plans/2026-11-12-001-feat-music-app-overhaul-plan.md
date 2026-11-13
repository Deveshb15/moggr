---
title: "feat: Music app overhaul — search, up next, honest states, arm's-length controls"
type: feat
status: active
date: 2026-11-12
---

# feat: Music app overhaul — search, up next, honest states, arm's-length controls

## Summary

Make the deck's Music app something you can drive fully from the desk:
- Fix the playlist shelf so hiding it sticks, and add a visible button to bring it back.
- Show honest states (reconnect, offline, no device, Spotify busy) instead of a false "Nothing playing".
- Keep playback on the speaker you were last using.
- Add search, plus an Up next panel showing the real queue and, where Spotify allows, the whole playlist or album.
- Show the next song on the player.
- Enlarge controls for arm's length, and add seek, repeat, a speaker picker and Like.
- Stop every caller from hitting Spotify while it is rate-limiting the account.

Podcasts are out of scope, at the user's request.

---

## Problem Frame

GPT 6.1 Sol and Opus 5.5 each reviewed the Music app independently on 2026-11-12. Their findings below were checked against the code.

- **A hidden shelf comes back half-done.**
  - The `shelfHidden` flag in `deck/apps/music.js` survives navigation. On remount, the first placement measures the shelf before the playlist cards are inserted, so it gets only the heading's height. The song block re-centres only partway, and the hide animation replays on every entry.
  - The flag lives in memory, so any page reload forgets it.
  - Once the shelf is hidden, nothing on screen shows how to bring it back.
- **Every failure looks like "Nothing playing".**
  - `/api/spotify` returns `{connected, error}` with no `now`. The Music view treats any missing title as idle, so an expired login, a rate limit or no device all show "Nothing playing — pick a playlist".
  - With no device active, Spotify answers `GET /me/player` with 204. That becomes `now: null` with no error, so "no device" can't be detected at all today.
  - Failed polls are swallowed without a re-render, so when the deck goes offline it keeps showing the last song forever.
  - The Home card says "press play to pick up where you left off" in all of these cases.
- **Play moves music to the Mac.** `Spotify.target_device` prefers the configured device, then any Computer, and only then the active device. Pausing on a speaker and pressing play on the deck transfers playback to the Mac.
- **No search, no queue, no playlist contents.**
  - Search exists only inside voice (`play_query`, `search_play`), and it plays the first match.
  - `now_playing` drops the track URI and the playback context, so the deck can't show what's next.
- **Controls are hard to hit at arm's length.**
  - The progress bar is 3 px and can't be touched.
  - The volume slider is the browser default at 32 px.
  - Several labels are 11–12 px.
  - There is no repeat, no speaker choice and no Like. The device line is plain text.
- **Rate limits are ignored everywhere.**
  - The deck polls every 2 s, about 43k Spotify calls a day.
  - A 429's `Retry-After` is turned into text and then ignored, while voice, MCP tools and `/api/duck` keep calling Spotify.
  - Since July 2026, development-mode quota is counted per developer account.

---

## Requirements

**Fixes**
- R1. A hidden shelf stays hidden across leaving Music, coming back and reloading the page. It reappears centred with no animation, and a visible control toggles it.
- R2. Music and Home tell these states apart: nothing playing, not connected, login expired, Spotify busy (rate limited), no device, and offline. Offline shows the last update time and freezes the progress bar.
- R3. Play, resume and playlist taps go to the device that is playing, or the one last seen playing. The configured device or the Mac is used only when neither is available.
- R4. While Spotify rate-limits the account, nothing in moggr calls Spotify until the period it asks for is over. That covers deck polls, taps, voice and MCP. Normal 2 s polling is otherwise unchanged.

**Features**
- R5. Search finds songs, albums, artists and playlists from the Music app, on both the player and idle views. Each result can be played, and a song can be added to the queue.
- R6. A song started from search plays inside its album, so playback continues after it ends.
- R7. Up next shows:
  - Spotify's real queue first, including songs you queued and the shuffle order.
  - Then, for your own playlists and albums, the context's song list from the current song onward. Tapping a row there jumps to that song.
- R8. The player shows "Next: title — artist" from Spotify's queue.
- R9. You can seek by tapping or dragging a 48 px progress area. The volume thumb is sized for arm's length.
- R10. Repeat cycles Off → All → One and shows its state.
- R11. Tapping the device chip lists available speakers, and choosing one moves playback there.
- R12. A Like button saves or unsaves the current song and shows whether it's saved. Without the new Spotify permissions, it shows a lasting reconnect path.

**Constraints**
- R13. No new 2 s polling loop. The queue is fetched on each track change, about once per song. Devices and the context song list are fetched when their panel opens. Like state is fetched on track change.
- R14. Every touch target is at least 44 px, and primary actions are 48 px. Text you need to read at arm's length is 13 px or larger. Icon buttons have accessible names.
- R15. Existing features keep working: the Home card, "Zoro, play X" by voice, ducking, the MCP Spotify tools and the shelf swipe.

---

## Key Technical Decisions

- **Device priority: active, then last seen playing, then configured, then any Computer.**
  - The server remembers the last device it saw `is_active` in `now_playing`. Spotify drops a speaker's active flag after a long pause, and this keeps the speaker as the target.
  - The speaker picker covers deliberate moves.
  - This intentionally changes `test_play_transfers_to_inactive_mac_first`: an active phone now keeps playback. A new case keeps "nothing active and nothing remembered → Mac".
- **One structured error kind, decided in the Spotify client.**
  - `SpotifyError` gains `kind` (`expired`, `rate_limited`, `no_device`, `forbidden`, `scope`, `other`) and an optional `retry_after`. `api()` and `_token_request` set it.
  - A 403 whose body mentions scope becomes `scope`; any other 403 becomes `forbidden`.
  - In `_token_request`, only 400 and 401 (invalid grant) become `expired`, 429 becomes `rate_limited`, and anything else becomes `other`. A brief outage of Spotify's accounts service must not show "Reconnect".
  - Routes return `kind` and `retry_after` alongside today's human-readable `error` text, which voice and MCP keep using.
- **The rate-limit gate lives on the server.**
  - `Spotify.api()` records a rate-limited-until time on any 429.
  - Until then, every call raises `rate_limited` with the remaining seconds, without contacting Spotify. That one gate covers the deck, voice, MCP and duck.
  - The deck schedules its next poll at `retry_after`, bounded to about 5 minutes. During an hours-long `QUOTA_EXCEEDED`, polls are answered locally by the gate.
  - `refreshSpotify` also skips calls while the deck knows the window is open, saving a round trip.
- **"No device" comes from one device check when idle.** When `GET /me/player` returns 204, `/api/spotify` makes one `GET /me/player/devices` call. If the list is empty, it returns `kind: no_device`. The answer is cached for about 30 s, so idle polling doesn't double Spotify calls.
- **Offline is measured from real answers only.**
  - A new `state.spotifyOkAt` is set only when a server answer arrives. Optimistic taps don't touch it.
  - A failed poll increments a failure counter and re-renders.
  - The existing 1 s tick in Music and Home re-evaluates the display state, so offline appears at about 10 s even between polls.
  - Rate limits and other error kinds are checked before age, so a long back-off shows "Spotify busy", not "Offline".
- **While an error is showing, the last known song stays on screen (frozen) with its controls.** The state appears as a banner instead of replacing the player, because music may still be playing on the speaker.
- **Shelf state is saved in localStorage, applied after the cards are inserted, and re-applied when the contents change.**
  - Storage access is wrapped in try/catch, like `dismissedIds` in `deck/store.js`.
  - The `dragging` class suppresses the transition during placement.
  - A 44 px "Playlists ▴/▾" toggle does the same as the swipe, and the swipe keeps working.
- **One shared panel for Search, Up next and Speakers.**
  - It replaces the right-hand column only: the album art and a slim mini-transport (previous, play/pause, next) stay.
  - The panel owns:
    - a pinned header with Back and a title, and a scrolling body;
    - a state banner from the display-state helper;
    - loading, empty and error states;
    - focus moving into the panel on open and back to the opener on close.
  - Android back goes to the mounted app first: `deck/app.js` calls an optional `back()` exported by the app, and only navigates Home when that returns false. Music's `back()` closes an open panel.
- **Search runs on submit, not on every keystroke.** Submitting blurs the input, so the landscape keyboard closes and the results show. Results are grouped into Songs, Albums, Artists and Playlists, at most 10 per type from Spotify, with Spotify-owned playlists filtered out. There are no filter chips and no mic button; voice search stays "Zoro, play X". The query and results are kept for the life of the Music view.
- **Playback starts inside a context.**
  - `play()` gains an optional offset track. Search plays a song as its album context, starting at that song.
  - Up next context rows play the current context from the tapped row.
  - Queue rows are display only: Spotify has no "jump to a queued song", and pressing skip repeatedly is not acceptable.
- **Up next combines the queue and the context.** `/api/spotify/upnext` returns:
  - Spotify's queue (`GET /me/player/queue`), always.
  - For an album context: the album's tracks. `GET /albums/{id}` returns them together with the cover.
  - For a playlist context: playlist items, paged until the current song is found (at most about 5 pages, 500 rows). It returns a window starting at the current song.
  - On a 403, the playlist part is replaced by a note: "Spotify only lists songs in playlists you own". On a 429, the whole response is `rate_limited`, not a fallback.
  - Context rows are cached by context URI for about 10 minutes, so edits to your playlists show up soon.
  - The deck fetches the queue part on each track change, which feeds the "Next:" line, and the full response when the panel opens.
- **`now_playing` gains `uri`, `context` (`{type, uri}`) and `repeat`.** The API values for `repeat` are `off`, `context` and `track`; the UI labels them Off, All and One. These are additive fields.
- **New server actions.**
  - `ACTIONS` gains `seek`, `repeat` and `transfer`.
  - The MCP `spotify_control` value is widened to accept a string.
  - Its docstring documents `seek` and `repeat`. `transfer` is left undocumented there, because the agent has no device list.
- **New POST routes are registered before the existing `/api/spotify/{action}` catch-all**, so it doesn't swallow them.
- **Like uses the new library endpoints and needs new permissions.**
  - Endpoints: `GET /me/library/contains`, `PUT /me/library` and `DELETE /me/library`.
  - Scopes: `user-library-read` and `user-library-modify`.
  - The server records the granted `scope` string from token responses. Library calls return `kind: scope` without contacting Spotify when those scopes are missing; a real 403 from those endpoints stays `forbidden`.
  - When the scopes are missing, the heart shows a disabled state with a reconnect badge. Tapping it opens a 48 px "Reconnect Spotify" action that stays on screen, not a toast that disappears.
- **Icons are hand-written** in the existing dooicons style (24 px, 2 px round stroke) and placed next to `prev`/`next` in `deck/lib/icons.js`. They are: search, list, repeat, repeat-one, heart, heart-filled, speaker and chevron.

---

## High-Level Technical Design

### Music screen layout (937×411 landscape)

```
┌──────────────┬──────────────────────────────────────────────┐
│              │ [▸ Living Room ▾]        [♥] [⌕] [≣ Up next]  │ 44  chips: speakers, like, search, up next
│   album art  │ Song title (1 line; 2 lines when shelf hidden) │ 40
│   (≤330px)   │ Artist                                         │ 22
│              │ Next: Song — Artist                            │ 18  from queue[0]; space reserved
│              │ ━━━━━━━━●─────────────  1:12 / 3:40            │ 48  seek hit area wraps bar + times
│              │ [⤮] [⏮] (▶) [⏭] [↻]   🔈 ━━━●━━ 62%           │ 66
│              │ [Playlists ▾]  shelf cards                     │ 32 + ~100 (cards + names)
└──────────────┴──────────────────────────────────────────────┘
≈ 370 px plus gaps, against ~400 px available.
When the shelf is hidden, the title may use 2 lines. Verify on the device.
```

When a panel is open, the right column becomes the panel: a pinned header (‹ Back, title), a scrolling body, a state banner when needed, and a slim [⏮ ▶ ⏭] row at the bottom.

### Display state (one helper, used by Music and Home)

```mermaid
flowchart TD
  A[spotify response + spotifyOkAt + failures] --> B{connected?}
  B -- no --> NC[Connect Spotify]
  B -- yes --> D{error kind}
  D -- expired/scope --> RE[Reconnect Spotify]
  D -- rate_limited --> RL[Spotify busy · retrying in Ns]
  D -- no_device --> ND[Open Spotify on a speaker or the Mac]
  D -- forbidden/other --> ER[Server's readable text]
  D -- none --> C{no real answer for ~10s?}
  C -- yes --> OFF[Offline · last update hh:mm · bar frozen]
  C -- no --> E{now.title?}
  E -- yes --> P[Player]
  E -- no --> I[Nothing playing · Resume / Search / playlists]
```

Error states appear as a banner over the last known song when there is one, and replace the view only when nothing was ever playing.

### Up next (server)

```mermaid
flowchart TD
  S[GET /api/spotify/upnext] --> Q[player queue — always]
  S --> N[now_playing context]
  N --> T{context type}
  T -- album --> AL[album with tracks, cached ~10 min]
  T -- playlist --> PL[playlist items: page until current found, ≤5 pages, cached ~10 min]
  PL -- 403 --> NOTE[note: only your own playlists]
  T -- artist / none --> X[queue only]
  Q & AL & PL --> R["{queue rows, context rows from current, note}"]
  S -- 429 anywhere --> RL[kind: rate_limited]
```

---

## Implementation Units

### Phase A — Fix what's broken

### U1. Shelf state that sticks, plus a visible toggle

**Goal:** Hiding the playlist shelf survives navigation and reload, reappears correctly placed without animating, and can be toggled without a swipe.

**Requirements:** R1, R14, R15

**Dependencies:** none

**Files:**
- Modify: `deck/apps/music.js`
- Modify: `deck/style.css`
- Test: `deck/app.test.mjs`

**Approach:**
- Read the saved state on mount and write it on change, with guarded localStorage access that falls back to "shown".
- Place the shelf after its cards are inserted. Re-place it when `shelfKey` changes, and when the player first becomes visible, since it may mount while idle.
- Suppress the transition with `dragging` during those placements, and remove it on the next frame.
- Add a 44 px "Playlists ▴/▾" button with `aria-expanded`.
- Fix the empty-placeholder bug: its initial key and the empty list's key are both `""`.

**Patterns to follow:** `dismissedIds()` and `dismissNotice()` in `deck/store.js`.

**Test scenarios:**
- Edge case: the exported saved-state reader returns "shown" when storage throws or holds junk, and "hidden" when saved as hidden.
- Edge case: an empty playlist list renders "Your playlists will show up here." on the first render.
- Manual check on the device:
  - Hide the shelf, go to Home and come back: the song is centred and nothing animates.
  - Reload: the shelf is still hidden.
  - The toggle shows and hides the shelf.

**Verification:** The shelf state survives navigation and reload, with no fade on entry.

---

### U2. Play stays on the speaker you were using

**Goal:** Play, resume and playlist taps go to the device that is playing, or the one last seen playing.

**Requirements:** R3, R15

**Dependencies:** none

**Files:**
- Modify: `server/moggr/spotify.py`
- Test: `server/tests/test_spotify.py`

**Approach:**
- `now_playing` remembers the active device id.
- `target_device` picks, in order:
  1. the active device;
  2. the remembered device, if it is still listed;
  3. the configured `SPOTIFY_DEVICE`;
  4. any Computer.
- The transfer-when-inactive branch in `play()` stays.

**Test scenarios:**
- Happy path: with the phone active and the Mac inactive, `play()` targets the phone with no transfer. This replaces `test_play_transfers_to_inactive_mac_first`.
- Happy path: a speaker was seen active, and is now listed but inactive. Play targets the speaker and transfers to it.
- Edge case: nothing active and nothing remembered. The configured device beats a Mac, and with neither configured the Mac is chosen and transferred.
- Edge case: the remembered device is no longer listed, so the next rule applies.
- Error path: no devices at all gives the existing "No Spotify device found".

**Verification:**
- Pause on a speaker and press play on the deck: it resumes on the speaker.
- Repeat after a pause of 10 minutes or more.

---

### U3. Structured errors, rate-limit gate and honest states on Music and Home

**Goal:** Every failure shows what's wrong and what to do, and a rate limit stops all Spotify calls.

**Requirements:** R2, R4, R14, R15

**Dependencies:** none

**Files:**
- Modify: `server/moggr/spotify.py`:
  - `SpotifyError.kind` and `retry_after`;
  - the kind mapping in `api()` and `_token_request`;
  - the rate-limited-until gate;
  - the granted-scope record.
- Modify: `server/moggr/app.py`:
  - routes return `kind` and `retry_after`;
  - a 204 from `/me/player` leads to a cached device check that can return `no_device`.
- Modify: `deck/store.js`:
  - `spotifyOkAt` and a failure counter;
  - failed polls emit;
  - an exported pure display-state helper;
  - `spotifyDo` catches network failures.
- Modify: `deck/apps/music.js`, `deck/apps/home.js`
- Modify: `deck/style.css`
- Test: `server/tests/test_spotify.py`, `deck/app.test.mjs`

**Approach:**
- The helper returns `{state, message, action}`, where `action` is `reconnect`, `retry` or none.
- Both views re-run it on their 1 s tick.
- When a last song is known, error states show as a banner above it and its controls stay. Otherwise they replace the idle view.
- `expired` and `scope` show a 48 px "Reconnect Spotify" link to `/spotify/login`.
- When offline, progress interpolation stops and the last art stays.

**Test scenarios:**
- Happy path, server:
  - 401 after refresh → `expired`.
  - 429 → `rate_limited`, with `retry_after` taken from the header.
  - 403 whose body mentions scope → `scope`; any other 403 → `forbidden`; anything else → `other`.
  - Each keeps its current human-readable text.
- Happy path, server: a token request that answers 400 → `expired`; one that answers 503 → `other`, not `expired`.
- Happy path, server: a 204 from `/me/player` with an empty device list → `kind: no_device`. A second poll within 30 s doesn't call the devices endpoint again.
- Happy path, server: after a 429 with `Retry-After: 30`, the next `api()` call within 30 s raises `rate_limited` with about 30 s remaining and makes no upstream request. After 30 s it calls Spotify again.
- Happy path, deck helper:
  - `connected:false` → connect.
  - `kind: expired` → reconnect, with the action.
  - A fresh `now` → playing.
  - `now: null` with no error → idle.
- Edge case, deck helper: `rate_limited` with `spotifyOkAt` 60 s old → rate limited, not offline.
- Edge case, deck helper: no error, `spotifyOkAt` 11 s old → offline, with the last update time.
- Edge case, deck helper: an optimistic tap doesn't refresh `spotifyOkAt`.
- Integration: `/api/spotify` returns `{connected:true, error, kind:"rate_limited", retry_after:30}` when the mocked Spotify answers 429.

**Verification:**
- Cutting the network, revoking the token, closing every Spotify app, or forcing a 429 each makes Music and Home show the matching state, never "Nothing playing".
- During a 429 window, a voice command makes no Spotify call.

---

### U4. Deck poll back-off

**Goal:** The deck waits out rate limits and backs off gently when offline, then recovers by itself.

**Requirements:** R4, R13, R15

**Dependencies:** U3

**Files:**
- Modify: `deck/store.js`
- Test: `deck/app.test.mjs`

**Approach:**
- `spotifyDelay` becomes a pure function of the last answer and the failure count:
  - Normal: 2 s.
  - Not connected: 60 s.
  - `rate_limited`: `retry_after`, bounded to about 5 minutes.
  - Network failures: 2 → 4 → 8 s, capped at about 30 s, and reset on any answer.
- `refreshSpotify` returns early and reschedules while the deck knows a rate-limit window is open. This covers the direct calls from `spotifyDo`, `visibilitychange`, waking and `transcript.done`.
- Hidden and asleep suspension and the end-of-track refresh stay.

**Test scenarios:**
- Happy path: playing → 2 s; not connected → 60 s. These are the existing assertions.
- Happy path: `rate_limited` with `retry_after: 30` → 30 s.
- Edge case: `retry_after: 9999` → the cap. No `retry_after` → about 30 s.
- Edge case: 1, 2, 3 and 6 failures → 2, 4, 8 and 30 s; a success resets to 2 s.

**Verification:** A forced 429 pauses deck polling for the stated time. Normal play still updates within about 2 s.

---

### Phase B — Playback foundations

### U5. Richer now-playing and new playback actions (server)

**Goal:** Give the deck the data and actions that search, Up next, seek, repeat and the speaker picker need.

**Requirements:** R6, R7, R9, R10, R11, R15

**Dependencies:** U3

**Files:**
- Modify: `server/moggr/spotify.py`
- Modify: `server/moggr/app.py`
- Modify: `server/moggr/mcp_tools.py` (`spotify_control` value accepts a string; its docstring lists `seek` and `repeat`)
- Test: `server/tests/test_spotify.py`

**Approach:**
- `now_playing` adds `uri`, `context` (`{type, uri}` or null) and `repeat`.
- `ACTIONS` adds:
  - `seek`: ms, clamped to at least 0.
  - `repeat`: `off`, `context` or `track`, validated.
  - `transfer`: a device id, sent as `PUT /me/player` with `play: true`.
- `play(uri, offset_uri=None)` sends `context_uri` plus `offset: {uri}`. A track on its own keeps `uris`.
- `/api/spotify/play` accepts an optional `offset`, validated as a `spotify:track:` URI.
- `GET /api/spotify/devices` returns `{id, name, type, is_active, volume_supported, restricted}`.

**Patterns to follow:**
- The `control()` branches and the `spotify:` validation in `spotify_action`.
- The `make()` mock helper in `server/tests/test_spotify.py`.

**Test scenarios:**
- Happy path:
  - Context and repeat are mapped from a mocked `/me/player`, and `context` is null when Spotify sends none.
  - Offset play sends `context_uri` and `offset.uri`.
  - `seek` sends `position_ms`, `repeat` sends `state`, and `transfer` sends `device_ids` with `play: true`.
- Error path:
  - `repeat` with "loop" is rejected.
  - A negative seek is clamped to 0.
  - A non-track offset gets a 400.
- Integration: the MCP `spotify_control` accepts `repeat` with `"track"` and `seek` with an int, and still rejects unknown actions.

**Verification:** Each action works against the live account. Existing voice commands behave as before.

---

### U6. Arm's-length controls: seek, volume, repeat, labels

**Goal:** Every control is easy to hit from arm's length, and seek and repeat are added.

**Requirements:** R9, R10, R14, R15

**Dependencies:** U5

**Files:**
- Modify: `deck/apps/music.js` (`transport()` gains repeat; the seek area)
- Modify: `deck/apps/home.js` (only if the shared transport markup changes; the mini card keeps `extras: false`)
- Modify: `deck/store.js` (`optimistic()` learns `seek` and `repeat`)
- Modify: `deck/lib/icons.js` (repeat, repeat-one)
- Modify: `deck/style.css`
- Test: `deck/app.test.mjs`

**Approach:**
- **Seek:**
  - A 48 px transparent range input wraps the visible bar and the times.
  - While the pointer is down, polling and interpolation don't move the bar. The elapsed label follows the thumb. The seek is sent on release.
  - The optimistic position holds until a poll reports one within about 2 s of the target, or for 3 s at most.
- **Volume:** a 28 px thumb, a 48 px hit area and a % label.
- **Repeat:** a 46 px button that cycles Off → All → One, using two icons and an "on" state.
- **Accessibility:**
  - Like and repeat use `aria-pressed`, and the repeat label names the mode.
  - Seek and volume have `aria-valuetext`.
  - Every icon button has an `aria-label`.
- **Labels:** at least 13 px. The title is 1 line while the shelf is shown and may use 2 lines when it's hidden. The layout follows the height budget in the High-Level Technical Design.

**Test scenarios:**
- Happy path:
  - `optimistic(np, "seek", {value: 90000})` sets `progress_ms`.
  - `optimistic(np, "repeat", {value: "track"})` sets `repeat`.
- Edge case: a seek past `duration_ms` is clamped to the duration.
- Manual check on the device:
  - Tap to seek mid-bar; the bar doesn't jump back after release.
  - Drag volume with a thumb.
  - Cycle repeat through all three states.
  - The Home card still works.

**Verification:** All controls hit cleanly at arm's length on the Moto, and nothing overflows at 937×411.

---

### Phase C — Find and see music

### U11. Shared panel and app-level back

**Goal:** One panel that Search, Up next and Speakers all use, and an Android back that closes it before leaving Music.

**Requirements:** R14, R15

**Dependencies:** U3 (the state banner)

**Files:**
- Modify: `deck/apps/music.js` (the panel helper)
- Modify: `deck/app.js` (`window.moggr.back` asks the mounted app first)
- Modify: `deck/style.css`
- Test: `deck/app.test.mjs`

**Approach:**
- **Layout:**
  - The panel replaces the right column.
  - A pinned header holds ‹ Back and the title, and only the body scrolls.
  - A slim mini-transport (previous, play/pause, next) sits at the bottom.
- **States:**
  - Loading, empty and error, each with its own text.
  - A state banner from the U3 helper appears when the display state isn't playing or idle. While it shows, row actions and the mini-transport are disabled.
- **Focus:** opening moves focus to the header, and closing restores it to the opener.
- **Back:** app modules may export `back()`. `window.moggr.back` calls `APPS[route].back?.()` and goes Home only when that returns false.

**Test scenarios:**
- Happy path: the back router calls the app's `back()`. When it returns true, the route doesn't change; when it returns false or the app has no `back()`, it goes Home. Test this as a pure function of the route plus the app's result.
- Manual check on the device: open a panel, press Android back, and the panel closes while Music stays. Press back again and you're on Home.

**Verification:** All three panels share one look and behave the same way for back, focus and states.

---

### U7. Search

**Goal:** Find any song, album, artist or playlist and play or queue it from the Music app.

**Requirements:** R5, R6, R13, R14

**Dependencies:** U5 (play with offset), U11 (panel)

**Files:**
- Modify: `server/moggr/spotify.py` (`search(q)` returns normalized results without playing; `add_to_queue(uri)`)
- Modify: `server/moggr/app.py`
  - `GET /api/spotify/search?q=`
  - `POST /api/spotify/queue`, registered before the `{action}` catch-all
- Modify: `deck/apps/music.js` (Search entry on the player and idle views, and the search panel)
- Modify: `deck/lib/icons.js` (search, chevron)
- Modify: `deck/style.css`
- Test: `server/tests/test_spotify.py`, `deck/app.test.mjs`

**Approach:**
- **Server:**
  - One `/search` call for all four types, limit 10 or fewer.
  - Each result is normalized to `{kind, name, sub, image, uri, context_uri}`. A track's `context_uri` is its album.
  - Spotify-owned playlists are dropped.
  - The query is trimmed and capped at about 100 characters, and an empty query returns `[]`.
- **Queue:** `add_to_queue` sends `POST /me/player/queue?uri=`.
- **Deck panel:**
  - Back, a 48 px input with 18 px text, and a Search button.
  - Submitting blurs the input, then shows the results grouped into Songs, Albums, Artists and Playlists, in 56–64 px rows.
- **Tapping a result:**
  - The panel closes, the player shows the new item optimistically, and it plays.
  - A song plays within its album, starting at the song. Anything else plays as its own context.
  - If playback fails, the panel stays open and a toast shows the helper's message.
- **Queueing:** song rows have a 48 px "+". It confirms "Added to queue" only on success.
- **States:** "Search Spotify" before the first search, a loading state, and "No results for …".

**Patterns to follow:**
- `search_play` in `server/moggr/spotify.py`.
- `h()` with `textContent` in `deck/apps/music.js`. Never pass user data to `html()`.

**Test scenarios:**
- Happy path:
  - A mocked `/search` returns normalized rows grouped by kind.
  - A track's `context_uri` is its album.
  - Spotify-owned playlists are absent.
- Edge case:
  - An empty or whitespace-only query makes no Spotify call.
  - Null items are skipped.
  - A missing image gives `image: null`.
- Error path:
  - A 429 during search → `kind: rate_limited`.
  - Queueing on a non-Premium account → `forbidden`, with readable text.
- Integration:
  - `POST /api/spotify/queue` reaches `add_to_queue`, not the `{action}` catch-all.
  - Playing a search song posts `{uri: album, offset: track}`, and the server sends `context_uri` plus `offset`.

**Verification:**
- On the device, search for "blinding lights", tap the song, and the album continues after it.
- Queue a song, and it shows at the top of Up next (U8).

---

### U8. Up next, the next-song line and playlist contents

**Goal:** See what's actually coming, and the playlist or album from the current song onward, and jump to a song.

**Requirements:** R7, R8, R13, R14

**Dependencies:** U5, U11

**Files:**
- Modify: `server/moggr/spotify.py` (`up_next()`)
- Modify: `server/moggr/app.py` (`GET /api/spotify/upnext`, plus a queue-only mode for the next-song line)
- Modify: `deck/store.js` (fetch the queue's next song on track change)
- Modify: `deck/apps/music.js` (Up next chip, "Next:" line, panel)
- Modify: `deck/lib/icons.js` (list)
- Modify: `deck/style.css`
- Test: `server/tests/test_spotify.py`, `deck/app.test.mjs`

**Approach:**
- The response is `{queue: rows, context: {name, rows, current}, note}`. Each row is `{name, sub, image, uri, playable}`.
- **Album context:** `GET /albums/{id}`, which includes the tracks and the cover.
- **Playlist context:**
  - Read the current `item` field, and skip local or unavailable entries.
  - Page until the current song is found, at most about 5 pages. Return rows from the current song onward.
  - A 403 gives a note instead of rows.
- **Caching:** context rows are cached for about 10 minutes per context URI. `current` is recomputed on every call.
- **429:** anywhere in the call, the whole response is `rate_limited`.
- **Deck:**
  - On each track URI change, the deck fetches the queue-only mode and sets "Next: title — artist", or leaves the reserved space blank.
  - Opening the panel fetches the full response. The panel shows an "Up next" section with display-only queue rows, then "From <context>" with playable rows and the current song highlighted.
  - Tapping a context row plays the context from that row. The panel stays open and the highlight moves.

**Test scenarios:**
- Happy path:
  - Album context: the queue plus the album tracks, with `current` matching the playing URI.
  - Owned playlist: the current song is on page 2, and rows start from it.
- Edge case:
  - The current song isn't found within 5 pages: `current` is null, the first 100 rows are returned, and there's a note.
  - Local or unavailable items are skipped.
  - An empty queue → the queue section shows "Nothing queued".
- Error path:
  - A playlist 403 → the queue only, plus the note.
  - An artist context → the queue only.
  - A 429 → `kind: rate_limited`, with no fallback.
- Integration: two calls within 10 minutes for the same playlist make one items fetch. After expiry, the items are fetched again.
- Integration: a queued song (from U7) appears as the first queue row during an album context.

**Verification:**
- On the device, for your own playlist, the list starts at the current song and a tap jumps to another one.
- A followed playlist shows the queue with the note.
- With shuffle on, "Next:" matches the song Spotify actually plays next.

---

### Phase D — More control

### U9. Speaker picker

**Goal:** Move playback to any available speaker from the deck.

**Requirements:** R11, R13, R14

**Dependencies:** U5, U11

**Files:**
- Modify: `deck/apps/music.js` (the device chip opens the Speakers panel)
- Modify: `deck/store.js` (`optimistic()` learns `transfer`)
- Modify: `deck/lib/icons.js` (speaker)
- Modify: `deck/style.css`
- Test: `deck/app.test.mjs`

**Approach:**
- **Chip:** the device line becomes a 44 px chip ("▸ Living Room", 14 px, long names truncated).
- **Opening:** tapping the chip fetches `/api/spotify/devices`. Each device gets a 56 px row. The active one is marked, and restricted ones are disabled with a reason.
- **Choosing:** tapping a row sends `transfer`, shows the name optimistically, and closes the panel.
- **Note:** a short line says a sleeping Mac can drop out of the list.

**Test scenarios:**
- Happy path: `optimistic(np, "transfer", {value: id, name})` sets `device.name`.
- Edge case: an empty list shows "No speakers found — open Spotify on one".
- Manual check on the device: move playback from the Mac to a speaker and back.

**Verification:** Playback moves, and the chip updates within about 2 s.

---

### U10. Like the current song

**Goal:** Save or unsave the current song from the deck.

**Requirements:** R12, R13, R14

**Dependencies:** U3 (granted-scope record, `kind: scope`), U5

**Files:**
- Modify: `server/moggr/spotify.py`:
  - `SCOPES` gains `user-library-read user-library-modify`.
  - `is_saved(uri)` and `set_saved(uri, on)`.
- Modify: `server/moggr/app.py`:
  - `GET /api/spotify/saved?uri=`.
  - `POST /api/spotify/saved`, registered before the `{action}` catch-all.
- Modify: `deck/apps/music.js` (the heart chip)
- Modify: `deck/lib/icons.js` (heart, heart-filled)
- Modify: `deck/style.css`
- Modify: `deploy/README.md` (reconnect Spotify once after deploying)
- Test: `server/tests/test_spotify.py`, `deck/app.test.mjs`

**Approach:**
- **Endpoints:** `GET /me/library/contains?uris=`, `PUT /me/library?uris=` and `DELETE /me/library?uris=`.
- **Missing scopes:** if the granted scopes don't include the library ones, return `kind: scope` without calling Spotify.
- **Checking:** the deck checks the saved state once per track URI change.
- **Toggling:** the change shows on screen at once. If it fails, the heart goes back and a toast says why.
- **On `scope`:** the heart is disabled and carries a reconnect badge. Tapping it shows a 48 px "Reconnect Spotify" action that stays until dismissed.

**Test scenarios:**
- Happy path:
  - `is_saved` maps `[true]` to true.
  - `set_saved` sends PUT to save and DELETE to unsave.
- Error path:
  - A granted scope without the library scopes → `kind: scope`, with no upstream request.
  - A 403 from a library endpoint despite the scopes → `forbidden`.
  - A non-track URI → 400.
- Edge case: when idle (no current track), no request is made.
- Integration:
  - `authorize_url` includes the new scopes.
  - `POST /api/spotify/saved` reaches `set_saved`, not the catch-all.

**Verification:**
- After reconnecting once, the heart shows and toggles the saved state.
- Before reconnecting, it shows the lasting reconnect path.

---

## Scope Boundaries

### Deferred to Follow-Up Work

- Podcast and episode support, dropped at the user's request.
- Removing, reordering or clearing queue items. Spotify has no endpoints for these.
- An artist page or a browse view. Top tracks, recommendations, related artists and featured playlists are removed for development-mode apps.
- Cutting the baseline 2 s polling, for example slower polling while paused. The user wants changes made elsewhere to keep showing quickly.
- Documenting `transfer` in the MCP tool, which would need a devices tool for the agent.

### Outside scope

- A full Spotify clone or library browser. "Zoro, play X" stays the fastest search.
- Playing audio on the phone itself.

---

## Risks & Dependencies

| Risk | Mitigation |
|---|---|
| Development-mode limits: songs in playlists you don't own, Spotify-owned playlists, per-developer quota | The queue is always shown and playlist songs fall back to a note. Search filters out editorial playlists. The server-side rate-limit gate. Fetching only on demand |
| Like needs new scopes, and tokens issued before the reconnect keep the old scopes | The granted scopes are recorded, so the server gives a clear `scope` answer and a lasting reconnect path. Covered in `deploy/README.md` |
| Changing the device order contradicts an older choice (Mac first) | Remembering the last speaker that played, plus the speaker picker. A test keeps "nothing active → Mac" |
| The right column overflows at 937×411 | Height budget in the design section. Panels replace the column. The title drops to 1 line while the shelf shows. Checked on the device |
| A fetched queue on every track change costs quota | About one call per song, against roughly 43k polls a day today. It also goes through the rate-limit gate |
| The service-worker cache (`deck/sw.js`) can serve an old deck against the new server | All new fields are additive, and the service-worker cache version is bumped on deploy |

---

## Documentation / Operational Notes

- `deploy/README.md`: after U10 ships, reconnect Spotify once from the deck to grant the library scopes.
- Ship the server and deck together, and bump the service-worker cache version. After restarting moggr-server, restart the Hermes gateway, as already documented.

---

## Sources & Research

- The GPT 6.1 Sol and Opus 5.5 Music app reviews (2026-11-12), and the ce-doc-review pass over this plan (coherence, feasibility, design, scope and adversarial reviewers).
- Spotify Web API, as checked by both reviewers in November 2026:
  - [November 2024 changes](https://developer.spotify.com/blog/2024-11-27-changes-to-the-web-api)
  - [February 2026 migration guide](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide): playlist items only for playlists you own or collaborate on, the `item` field, library endpoints, and a search limit of at most 10.
  - [July 2026 quota changes](https://developer.spotify.com/documentation/web-api/references/changes/july-2026)
  - Endpoint references:
    - [search](https://developer.spotify.com/documentation/web-api/reference/search)
    - [get queue](https://developer.spotify.com/documentation/web-api/reference/get-queue)
    - [add to queue](https://developer.spotify.com/documentation/web-api/reference/add-to-queue)
    - [playlist items](https://developer.spotify.com/documentation/web-api/reference/get-playlists-items)
    - [album](https://developer.spotify.com/documentation/web-api/reference/get-an-album)
    - [start playback](https://developer.spotify.com/documentation/web-api/reference/start-a-users-playback)
    - [devices](https://developer.spotify.com/documentation/web-api/reference/get-a-users-available-devices)
    - [transfer](https://developer.spotify.com/documentation/web-api/reference/transfer-a-users-playback)
    - [repeat](https://developer.spotify.com/documentation/web-api/reference/set-repeat-mode-on-users-playback)
    - [library contains](https://developer.spotify.com/documentation/web-api/reference/check-library-contains)
    - [save to library](https://developer.spotify.com/documentation/web-api/reference/save-library-items)
- Code read for this plan: `deck/apps/music.js`, `deck/apps/home.js`, `deck/app.js`, `deck/store.js`, `deck/style.css`, `server/moggr/spotify.py`, `server/moggr/app.py`, `server/moggr/mcp_tools.py`, `server/tests/test_spotify.py` and `deck/app.test.mjs`.
- To verify against the live account during implementation:
  - whether the app is in development mode;
  - the exact shape of the playlist `item` field;
  - whether a Spotify-owned playlist can be played by `context_uri`;
  - whether the WebView opens a fullscreen keyboard for the search input.
