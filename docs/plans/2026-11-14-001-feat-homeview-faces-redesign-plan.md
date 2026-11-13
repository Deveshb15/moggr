---
title: "feat: HomeView-style faces — colour faces, cover-tinted music, Zoro eyes"
type: feat
status: active
date: 2026-11-14
---

# feat: HomeView-style faces — colour faces, cover-tinted music, Zoro eyes

## Summary

Re-skin the whole deck in the language of Apple's HomeView faces. Every screen sits on one flat, saturated face colour, with text inked in tones of that colour and giant compressed numerals as the hero. The face changes with the time of day across four palette families, and turns red-on-black at night. While music plays, Home and Music take the album cover's colour. Zoro stops being a marble orb and becomes a pair of expressive eyes. The direction was explored and approved through three mockup rounds in this session. Research notes live in `docs/design/homeview-design-language.md`, which this plan rewrites.

---

## Problem Frame

The deck today is black-and-white with dark wells. It is legible but generic. The user wants it to feel like HomeView: warm, colourful, characterful, and still calm on a desk.

Research on 25 review photos of HomeView showed what makes it work. It uses flat colour faces, not dark glass. Text is tone-on-tone, not white on everything. Huge compressed numerals carry the screen. Glass tiles are tinted by the face. A first attempt (v1, dark glass on a gradient) missed this. Its edits are still uncommitted in the working tree and are superseded here.

Two follow-up problems shaped the final direction:
- **Album art clashes with flat faces.** Apple's rule is that cover art always stays full colour, so the fix is in what surrounds the art.
- **The glossy orb looks dated.** The user picked an "Eyes" character for Zoro.

---

## Requirements

- R1. Every screen renders on one active face. Text and icons use that face's own ink tones, not plain white.
- R2. The face is chosen automatically by time of day, and varies from day to day within a family: Paper in early morning, HomeView brights midday, Duo in the afternoon, Jewel in the evening, and red-on-black at night.
- R3. Contrast holds on every face, including faces taken from album covers. Small text reaches at least 4.5:1 and the giant numerals at least 3:1.
- R4. While music plays (outside night hours), Home and Music adopt the cover's vibrant colour. They return to the scheduled face when playback stops. If the colour can't be read, they keep the scheduled face.
- R5. Album art is never recoloured. It appears either matted (a thin mount in the face ink) or in a large slot.
- R6. Zoro is a pair of eyes everywhere the orb appears today: the dock talk button, voice pill, notifications, launcher and the Zoro app. The eyes change with the voice state: idle, listening, thinking and speaking.
- R7. When Zoro is idle, nothing animates in a loop. Blinks happen once, on events only. Music-playing motion is limited to the progress bar, as today.
- R8. Numerals and media titles use Roboto Flex at compressed widths. UI text uses Inter. The deck no longer loads JetBrains Mono.
- R9. From 21:00 to 05:00 the deck shows red ink on black and does not adopt cover colours.
- R10. The v1 dark-glass styling is fully replaced, and the design doc describes this direction.

---

## Scope Boundaries

- No new features or screens. Layouts change only as far as the mockups show (Home and the Clock "Tiles" skin).
- No face editor, picker or settings. The schedule is automatic.
- No server changes. Colours are read in the deck itself.
- No change to voice, wake-word or Spotify behaviour. Only how the states look changes.

### Deferred to Follow-Up Work

- Edge-glow "listening" effect across the whole screen (concept C in the exploration). It could pair with the eyes later.
- Showing more detail as you get closer to the device.
- Self-hosting Roboto Flex so the numerals render with no Google Fonts access.
- Matching the Android WebView's pre-load background to the current face. It stays black today.
- An idle "photo face" or ambient mode.

---

## Context & Research

### Relevant Code and Patterns

- `deck/style.css`: the single stylesheet. It is token-driven (`--well`, `--ring`, `--dim`), so most surfaces re-skin by changing tokens. It currently holds the uncommitted v1 dark-glass tokens and wallpaper, which this plan replaces.
- `deck/app.js`: the shell (dock, voice pill, notice banner, sleep cover). It runs a once-a-minute `tick`, which already sets `body.dataset.tod` from `partOfDay` (a v1 addition worth keeping). It also subscribes to the store for dock state.
- `deck/lib/time.js`: holds `partOfDay` (v1, 4 slots) and `isNight`. `deck/app.test.mjs` covers `partOfDay`.
- `deck/apps/zoro.js`: exports `orb(size)`, used by `app.js` (dock, pill, notice), `apps/home.js` and `apps/launcher.js`. The voice-state classes (`busy`, `listening`, `speaking`) are toggled in `app.js` and `zoro.js`.
- `deck/lib/icons.js`: `artBackdrop()` (blurred cover layer), used by `apps/home.js` and `apps/music.js`. The battery plan flags blur as a cost.
- `deck/apps/home.js`, `deck/apps/music.js`, `deck/lib/skins.js` (Dial, Tiles), `deck/apps/weather.js`, `deck/lib/time.js` (`analogClock`, `worldClocks`), `deck/apps/focus.js`, `deck/apps/launcher.js` and `deck/apps/apps.js` are the per-screen markup.
- `deck/store.js`: holds `spotifyView()`, `state.spotify.now.art` (cover URL), `state.voice.state`, `state.busy` and `state.asleep`. `subscribe` is the render hook every screen uses.
- `deck/lib/skins.js` `put()`: writes text only when it changed. Keep using it for per-second clocks.
- `deck/index.html`: font links (Inter from rsms.me, JetBrains Mono from Google) and `theme-color`.
- `android/app/src/main/assets/offline.html`: a standalone "reconnecting" clock page with no web fonts.
- Tests: `deck/app.test.mjs`, run with Node's built-in test runner against pure functions only (no DOM).

### Institutional Learnings

- `docs/plans/2026-11-11-001-fix-battery-optimization-plan.md`: idle animations kept the deck redrawing at 80–120 fps and drained the battery in hours. Per-second transitions and large blurs are known costs. Animate only `transform` and `opacity`. Text writes go through `put()`.

### External References

- HomeView review photos ([9to5Mac](https://9to5mac.com/2026/11/12/apple-homeview-review-an-adorable-smart-display-that-earns-its-place/), [Six Colors](https://sixcolors.com/post/2026/11/homeview-review-a-late-arrival-with-promise-but-still-showing-some-seams/)) are the source of the face, tone-on-tone and numeral rules.
- [Apple WidgetKit, accented rendering](https://developer.apple.com/documentation/widgetkit/optimizing-your-widget-for-accented-rendering-mode-and-liquid-glass.md): media artwork stays full colour. This is the basis for R5.
- `i.scdn.co` (Spotify cover CDN) returns `access-control-allow-origin: *` (checked 2026-11-14), so a canvas can read cover pixels in the deck.
- Roboto Flex is a variable font with width, weight and optical-size axes, on Google Fonts under the OFL. One file covers the compressed and regular numeral styles.
- Character and desk-robot eye references (Anki Vector/Cozmo, EMO, Tiimo, Bevel) inform the Eyes concept.

---

## Key Technical Decisions

| Decision | Rationale |
|---|---|
| Faces are data in JS (`deck/lib/faces.js`) that resolve to concrete hex/rgba tokens. The shell writes them as CSS custom properties on `body`. CSS never derives colours with `color-mix()`. | This gives one source of truth that tests can check for contrast on the exact rendered values. It also avoids depending on the device WebView's `color-mix()` support. |
| Each face carries explicit `face`, `ink` (numerals), `text` (labels), `soft` (secondary text), `tile` and `ring` values. There is no single ink with an opacity mix. | Checked during planning: coral (ink 2.6:1), cream (3.3:1) and duo-cream (3.3:1) fail, and a 70% soft mix fails on most bright faces. Per-face values tuned to pass R3 fix this. |
| The schedule extends `partOfDay` to five slots: dawn 5–9 Paper, day 9–13 Brights, afternoon 13–17 Duo, dusk 17–21 Jewel, night 21–5 red. The face within a family rotates by date. | All four approved families get used, and each day looks different, with no settings. It reuses the existing once-a-minute tick. |
| Colour adoption is a pure function from cover pixels to a face. A thin browser wrapper draws the cover into a 24×24 canvas once per cover URL and caches the result. | The pure core is testable in Node. Running once per track keeps the cost near zero. A tainted canvas or load failure falls back to the scheduled face. |
| An adopted face picks its ink by measured contrast. When neither light nor dark ink passes, it nudges the face's lightness until one does. | This guarantees R3 for arbitrary covers (all-black, all-white or neon art). |
| Night overrides adoption, and sleep is unchanged. | Bedside comfort comes first (R9). The sleep cover stays plain black. |
| The blurred `artBackdrop` is removed from Home and Music, replaced by a flat adopted face plus matted or large art. | It matches the approved mockups and removes the most expensive paint in the deck (battery plan). |
| The Eyes are DOM pills (two elements) whose expression is a class mapped from voice state by a pure function. The face ink colours them, so they work on any face. | No new assets, cheap transforms, and a testable mapping. |
| No idle blink loop. A single blink fires on wake from sleep and at the end of each voice turn. | Holds the "0 fps when idle" rule (R7) while keeping the character alive. This was a planning default, since the user didn't choose during scoping. |
| JetBrains Mono is dropped. `.mono`, `.group-head` and `.shelf-toggle` keep their class names but restyle as Inter bold caps "eyebrows" in `soft` ink. | This matches HomeView's labels without touching every call site, and saves a font download. |
| Fonts stay on Google Fonts. Roboto Flex is requested with narrowed axes (width roughly 25–100, weight 200–900, optical size). | It is consistent with the current setup. Self-hosting is deferred. |
| All screens are in this plan, ordered so the shell, Home and Zoro land first. | The user confirmed all screens. The ordering gives a usable checkpoint early. |

---

## High-Level Technical Design

### Face resolution

The flow below shows how the active face is resolved and applied.

```mermaid
flowchart LR
  T[Minute tick: hour, date] --> S[Schedule: partOfDay to family, date to face]
  P[Store: spotify.now.art and is_playing] --> A{Playing and not night?}
  A -- yes --> X[Cover face from cache, or extract once from a 24x24 canvas]
  X -- extraction failed --> S
  A -- no --> S
  X --> R[Resolved face tokens]
  S --> R
  R --> B[Shell writes CSS custom properties on body]
  B --> C[Every surface reads the tokens: face, ink, text, soft, tile, ring]
```

Home and Music show the adopted face. Every other screen keeps the scheduled face, even while music plays. This boundary is an assumption: keeping colour adoption to the music surfaces avoids Clock or Weather flipping colour on every track change.

### Eyes expressions

The table below maps each Zoro state to its expression.

| Zoro state (store) | Eyes expression | Motion while in state |
|---|---|---|
| idle, not busy | relaxed: medium-height pills | none |
| listening | wide: tall pills, raised slightly | gentle scale "breathing" |
| thinking (or `busy`) | glance: short pills shifted up and to one side | slow side-to-side look |
| speaking | smile: domed tops, short | small bob |
| sleep / night face | relaxed, in red ink | none |
| end of turn / wake | one blink, then return to idle | one-shot only |

---

## Implementation Units

### U1. Face system: palette data, schedule and contrast

**Goal:** A single module defines every face and picks the active one for a given time.

**Requirements:** R1, R2, R3, R9

**Dependencies:** None

**Files:**
- Create: `deck/lib/faces.js`
- Modify: `deck/lib/time.js` (extend `partOfDay` to five slots)
- Test: `deck/app.test.mjs`

**Approach:**
- Families and faces come from the approved board:
  - **Paper:** cream, blush, sage, powder.
  - **Brights:** coral, sky, mint, lemon.
  - **Duo:** duo-cream, duo-navy, duo-lemon, duo-lime.
  - **Jewel:** forest, navy, oxblood, plum.
  - **Night:** red on black.
- Re-tune the failing faces (coral, cream, duo-cream) by deepening the face colour or the ink until they pass.
- Expose the following:
  - the face table;
  - a schedule function (date to face);
  - a contrast-ratio helper;
  - a function that turns a face into the CSS custom-property map.

**Test scenarios:**
- Happy path: every scheduled face has `ink` against `face` at 3:1 or more, and `text` and `soft` against `face` at 4.5:1 or more.
- Happy path: hours 5, 8, 9, 12, 13, 16, 17, 20, 21, 4 map to dawn, dawn, day, day, afternoon, afternoon, dusk, dusk, night, night. This updates the existing `partOfDay` test.
- Happy path: the same hour on two consecutive dates can return different faces within the same family. The same date and hour always returns the same face.
- Edge case: midnight and 04:59 resolve to the night face.
- Happy path: the token map for any face contains every property the stylesheet reads.

**Verification:** Tests pass. Every face in the table appears in at least one schedule slot.

---

### U2. Cover colour adoption

**Goal:** Turn the current cover into a face that passes contrast, once per track, with a safe fallback.

**Requirements:** R3, R4, R9

**Dependencies:** U1

**Files:**
- Modify: `deck/lib/faces.js` (pure pixels-to-face function)
- Modify: `deck/app.js` (browser wrapper: load the image with CORS, draw to a 24×24 canvas, cache by URL, resolve the active face from schedule plus playback)
- Test: `deck/app.test.mjs`

**Approach:**
- The pure function buckets saturated pixels by hue, weighted by saturation, and picks the dominant bucket. It normalises lightness to a face range, then picks dark or light ink by measured contrast, nudging lightness if neither passes. This mirrors the extractor proven in the mockup.
- The wrapper uses `crossOrigin = "anonymous"`. Any decode, taint or load error resolves to "no cover face". The cache keeps the last few URLs.
- Resolution: night or asleep → night face. Otherwise, playing with a cover face, on Home or Music → cover face. Otherwise → the scheduled face.

**Test scenarios:**
- Happy path: a mostly-yellow pixel set yields a yellow-family face with dark ink, and contrast passes.
- Happy path: a mostly-blue set yields a blue face with light ink, and contrast passes.
- Edge case: all-black or all-grey pixels (no saturated pixels) yield a neutral dark face with light ink, and contrast passes.
- Edge case: a near-white neon cover still ends at 4.5:1 or more for `text`, after the lightness nudge.
- Edge case: an empty pixel array returns "no cover face" rather than throwing.
- Integration: at 22:00 with music playing, the resolver returns the night face even when a cover face exists.
- Integration: when playback stops, the resolver returns the scheduled face. A different route than Home or Music also gets the scheduled face.

**Verification:** Tests pass. Changing tracks on the device recolours Home within a moment of the new cover loading.

---

### U3. Design tokens, type and base stylesheet

**Goal:** Replace the v1 dark-glass base with face tokens, the new type system and shared glass surfaces.

**Requirements:** R1, R7, R8, R10

**Dependencies:** U1

**Files:**
- Modify: `deck/style.css` (root tokens, wallpaper removal, shared classes)
- Modify: `deck/index.html` (font links, `theme-color`)
- Modify: `deck/app.js` (apply the token map to `body` on tick and on face change)

**Approach:**
- Remove the v1 wallpaper gradients and the `data-tod` palettes. The body background becomes `var(--face)`, with a short colour transition on face change (one-shot, not a loop).
- Shared primitives:
  - glass tile (tinted fill plus lit top edge, 28px radius);
  - eyebrow labels (Inter bold caps in `soft`);
  - a `.num` class (Roboto Flex compressed numerals);
  - the primary button and chip in face ink.
- Redefine `.mono` as an eyebrow, and drop the JetBrains Mono link.
- Keep `tabular-nums` on numerals.
- Fallback stack for `.num` when Roboto Flex is missing: a condensed system face, then Inter, with font sizes that still fit (see Risks).

**Test expectation:** none. This unit is styling only, and existing tests must still pass.

**Verification:** Every screen shows a flat face with no dark wells left. No request for JetBrains Mono appears. Faces switch cleanly at a slot boundary.

---

### U4. Zoro Eyes

**Goal:** Replace the orb with the Eyes character everywhere, with state-driven expressions and event-only blinks.

**Requirements:** R6, R7

**Dependencies:** U3

**Files:**
- Modify: `deck/apps/zoro.js` (eyes builder replaces `orb`; pure voice-state-to-expression mapping; Zoro app layout)
- Modify: `deck/app.js` (dock talk button, voice pill, notice; blink on wake and end of turn)
- Modify: `deck/apps/launcher.js`, `deck/apps/home.js` (any remaining orb uses)
- Modify: `deck/style.css` (eyes sizes, expressions, one-shot blink; remove orb styles)
- Test: `deck/app.test.mjs`

**Approach:**
- Eyes are a small container holding two pills, sized by a CSS variable for dock, pill, notice and the large Zoro view. Expressions are classes from the mapping in the High-Level Technical Design.
- Loops run only under the listening, thinking and speaking classes. The idle class has no `animation`. The blink is a one-shot class that the shell adds and then removes.
- Keep the accessible names ("Talk to Zoro") and tap-to-talk behaviour unchanged.
- The Zoro app shows large eyes beside the transcript, with the status line kept.

**Test scenarios:**
- Happy path: the mapping returns idle for idle and not busy; listening for listening; thinking for thinking; thinking for idle while busy; speaking for speaking.
- Edge case: an unknown state string maps to idle.
- Integration: the idle expression's CSS rule has no `animation` declaration. Assert it with a stylesheet read in the test, as a guard against regressions to R7.

**Verification:** No `orb` references remain. With Zoro idle and nothing playing, the deck stays at 0 fps (spot-checked on the device). Every state change shows the expected expression.

---

### U5. Home face

**Goal:** Rebuild Home as the approved face: giant time, eyebrow meta, now-playing, and app tiles.

**Requirements:** R1, R4, R5, R8

**Dependencies:** U2, U3, U4

**Files:**
- Modify: `deck/apps/home.js`
- Modify: `deck/style.css`

**Approach:**
- Layout:
  - **Left column:** eyebrow date, weather and city; compressed time; eyebrow sunset and battery (keep the low-battery emphasis).
  - **Right column:** now-playing glass card, then a 3×2 grid of glass app tiles with icon and label: Music, Clock, Weather, World, Focus and Apps (launcher). The Zoro tile goes because the dock eyes are the Zoro entry point.
- While a track plays, the right column shows the large art slot (art at about 150px, compressed uppercase title, transport) on the adopted face.
- When idle, it shows the compact card with no art and tone-on-tone text, keeping today's helper message.
- Remove `artBackdrop` and the flip-tile clock.
- Keep the per-second tick, writing through `put()`. The minute digits change once a minute.

**Test scenarios:**
- Test expectation: none for markup and styling. The colour logic is covered by U1 and U2, and `spotifyView` already has tests. If the tile list moves into an exported constant used elsewhere, update any affected route test.

**Verification:** Matches the approved mockups at 937×411 in morning, day, afternoon, dusk and night, and with bright, dark and photo covers. Nothing overflows with long song titles. The connect and offline Spotify states still show their messages.

---

### U6. Shell surfaces on faces

**Goal:** Make the dock, voice pill, notifications and toast belong to the face.

**Requirements:** R1, R3, R5, R6

**Dependencies:** U3, U4

**Files:**
- Modify: `deck/app.js`
- Modify: `deck/style.css`

**Approach:**
- The dock has no background or divider. Icons are in `soft`, with the active route as a glass tile. The now-playing thumbnail is matted. The talk button is the dock eyes.
- The voice pill and notice become solid "deep" surfaces (the face darkened, with light text) with no `backdrop-filter`, because both float over other content.
- The toast uses face ink on a deep surface.
- The sleep cover stays plain black.

**Test scenarios:**
- Test expectation: none. This is styling and markup only, and the existing pill and notice behaviour tests stay green.

**Verification:** On every face, pill and notice text stays readable. Swipe-to-dismiss on the pill and tap-to-dismiss on notices still work.

---

### U7. Music on the cover face

**Goal:** The Music app sits on the adopted face, with matted large art and compressed titles.

**Requirements:** R4, R5, R8

**Dependencies:** U2, U3

**Files:**
- Modify: `deck/apps/music.js`
- Modify: `deck/style.css`

**Approach:**
- Remove `artBackdrop`. Show large art with a soft shadow and thin mount. The title is in compressed uppercase Roboto Flex.
- Chips, search field, rows, panels and the volume slider use glass and ink tokens. The progress bar and seek bar use ink.
- The idle shelf and connect states sit on the scheduled face.
- Keep every interaction as it is: panels, swipe shelf, seek and like.

**Test scenarios:**
- Test expectation: none for styling. The existing music and Spotify tests must stay green.

**Verification:** With three very different covers, the face, title and controls stay legible and nothing clashes. Panels (Search, Up next, Speakers) remain readable on the adopted face.

---

### U8. Remaining apps re-skin

**Goal:** Clock, Weather, World, Focus, launcher and Android apps adopt the face language.

**Requirements:** R1, R3, R8

**Dependencies:** U3

**Files:**
- Modify: `deck/lib/skins.js` (the Tiles skin becomes the full-bleed compressed-numeral face; Dial stays, in face tones)
- Modify: `deck/apps/weather.js` (glass city cards, thin Roboto Flex temperatures)
- Modify: `deck/lib/time.js` (`analogClock` night and day faces in ink tones, used by World)
- Modify: `deck/apps/focus.js` (ring and buttons in ink, glass chips)
- Modify: `deck/apps/launcher.js`, `deck/apps/apps.js` (glass tiles)
- Modify: `deck/style.css`
- Test: `deck/app.test.mjs`

**Approach:**
- Restyle in place, keeping skin ids and swipe behaviour. The Tiles skin id stays `tiles`, so the user's saved skin choice survives.
- The World analog faces use `face`, `ink` and `soft` instead of fixed white and black.
- Weather keeps two cities. Hourly icons are in ink.

**Test scenarios:**
- Happy path: the existing clock skin, hand-angle and focus tests still pass, and the skin ids are unchanged.
- Test expectation: otherwise none, since this is styling only.

**Verification:** Every app matches the face of the moment, and nothing still uses the old fixed whites, blacks or `#111113` wells.

---

### U9. Offline page and design doc

**Goal:** Align the offline page and documentation with the new language.

**Requirements:** R10

**Dependencies:** U1, U3

**Files:**
- Modify: `android/app/src/main/assets/offline.html` (night red-on-black, or a Paper face, with compressed-looking numerals from system fonts; no web fonts)
- Modify: `docs/design/homeview-design-language.md` (rewrite for this direction: faces, contrast rule, schedule, cover adoption, Eyes, battery rules)

**Test expectation:** none. These are a static page and documentation.

**Verification:** The offline page looks like part of the deck. The doc no longer describes dark glass, and it lists the rules from Key Technical Decisions.

---

## System-Wide Impact

- **Interaction graph:** the shell becomes the owner of face resolution, and every screen consumes the tokens passively. Music playback state now also drives the shell's appearance.
- **State lifecycle risks:** rapid track changes can race the extraction. Only apply a result if its URL still matches the current cover.
- **Unchanged invariants:** routes, voice and wake-word behaviour, Spotify polling cadence, notifications and sleep. The server is untouched.
- **Android launcher:** the WebView background stays black, so a black flash before load remains (deferred).

---

## Risks & Dependencies

| Risk | Mitigation |
|---|---|
| Bright faces use more power than black on an OLED panel during the day. | Night is black and red. The blur is removed. Face colours are static (no loops). Revisit if battery drops noticeably. |
| Roboto Flex fails to load (no Google access), so a wider fallback overflows the giant numerals. | The fallback stack prefers condensed system faces. Size the numerals to fit with Inter as the worst case. Self-hosting is deferred. |
| The device WebView doesn't support a CSS feature used in the mockups (`color-mix`, `@property`, `mask-composite`). | Tokens are precomputed in JS (no `color-mix`). The edge glow, which needs `@property`, is deferred. Avoid `mask-composite` in shipped CSS. |
| Cover images from other hosts (podcasts, local files) lack CORS. | Extraction fails safely to the scheduled face (U2). |
| A tuned face drifts from the approved look when fixed for contrast. | Tune by deepening the face or ink within the same hue, and check against the mockups during U1. |
| The Zoro tile is removed from Home. | Zoro remains reachable from the dock eyes, the voice pill and the launcher. Flag it in review in case the user wants the tile back. |

---

## Open Questions

### Deferred to Implementation

- The exact re-tuned hex values for coral, cream and duo-cream. U1 tests drive them.
- The exact Roboto Flex axis ranges to request, and the numeral sizes once the real font renders on the device.
- The device's WebView version. Confirm early, before relying on any newer CSS feature.

---

## Sources & Research

- Mockups from this session (scratchpad, not committed): `mock3.html` (v2 faces), `mock4.html` (palettes, numerals, now-playing treatments, Zoro concepts).
- Research notes: `docs/design/homeview-design-language.md` (rewritten in U9).
- HomeView reviews: [9to5Mac](https://9to5mac.com/2026/11/12/apple-homeview-review-an-adorable-smart-display-that-earns-its-place/), [Six Colors](https://sixcolors.com/post/2026/11/homeview-review-a-late-arrival-with-promise-but-still-showing-some-seams/), [MacRumors software tour](https://www.macrumors.com/2026/10/31/apple-homeview-software-tour/), [Apple HomeView](https://www.apple.com/homeview/).
- [Apple WidgetKit accented rendering](https://developer.apple.com/documentation/widgetkit/optimizing-your-widget-for-accented-rendering-mode-and-liquid-glass.md).
- Battery constraints: `docs/plans/2026-11-11-001-fix-battery-optimization-plan.md`.
