# moggr design language: HomeView faces

The deck follows Apple HomeView (October 2026). Each screen sits on one flat face colour, with text in that colour's
own tones and giant compressed numerals as the hero. Plan: `docs/plans/2026-11-14-001-feat-homeview-faces-redesign-plan.md`.

## What HomeView does (from about 25 review photos: 9to5Mac, Six Colors, MacRumors)

- **One flat, saturated colour per face.** It uses coral, sky, mint, teal and cream. It doesn't use dark glass on a gradient.
- **Tone on tone.** Text is the face colour pushed lighter or darker: cream on coral, navy on sky, forest on mint.
- **Giant compressed numerals** (SF Compressed) carry the screen and nearly reach its edges.
- **Glass tiles are tinted by the face.** Small caps labels sit in a softer tone of the ink.
- **Media takes over the face.** Music and TV fill the screen with the cover's colour, with a compressed uppercase title.
- **The personality comes from a character** (Snoopy), not from decoration.
- **Faces follow the day**, down to a dim bedside face at night.

## How moggr does it

| HomeView | moggr |
|---|---|
| A face per moment | `deck/lib/faces.js` holds 17 faces (Devesh chose them on 2026-11-14) in five families picked by time of day: Paper (9–11), Brights (11–13), Duo (13–17), Evening brights and papers (17–21) and a dim warm "candle" night (21–9). The face within a family changes daily. |
| Tone-on-tone ink | Each face has `face`, `ink` (numerals) and an optional `text` (labels). `tokens()` derives `--soft`, the glass (`--tile`, `--press`, `--ring`), `--line`, the floating surface (`--deep`, `--on-deep`) and the art mount (`--matte`). |
| SF Compressed | Roboto Flex at width 25 and weight 760 (`.num`). Weather and Focus use thinner, wider cuts of the same font. Inter covers the rest of the UI. |
| Media face | While a song plays, Home and Music take the cover's colour: 24×24 canvas, dominant vivid hue, contrast-fixed. The cover is never recoloured; it gets a mount. |
| Snoopy | Zoro's eyes: two pills in the face's ink. They widen when listening, glance sideways while thinking and bob while speaking. |

## Rules

1. **Contrast is tested, not eyeballed.** Numerals reach at least 3:1 and labels and secondary text at least 4.5:1 on every face, including faces taken from covers. `deck/app.test.mjs` fails on any face that doesn't. Fix a failing face by deepening its face or ink within the same hue.
2. **Colours come only from tokens.** The stylesheet may read only the custom properties `tokens()` sets, and a test enforces this. CSS never mixes colours itself, so the device WebView doesn't need `color-mix()`.
3. **Nothing loops when idle.** The eyes animate only while listening, thinking or speaking, and blink once on an event (waking, the end of a turn); a test guards this. Face changes fade once, and never on the first paint.
4. **No blurs.** The blurred album-art backdrops are gone. Floating layers use the solid `--deep` tone.
5. **Sleep beats everything.** The "candle" night face shows from 21:00 to 09:00. Cover colours still take over while music plays until 03:00, because Devesh works until then. From 03:00 to 09:00 the deck ignores cover colours and reads nothing aloud.
6. **Fallback type fits.** Giant numeral sizes grow only when Roboto Flex has loaded (`html.flex`). A fallback font gets sizes that still fit.

## The finish (lessons from studying HomeView close-ups, Nov 14)

- **Two inks, not one.** Every face has a dark or primary `--ink`/`--text` and a luminous `--accent` (lime on mint, sky on cream, peach on coral). The accent is for highlights: lit seconds ticks, the second hand, a today ring, the hands' mount. It isn't for small text.
- **Two numeral voices.** Compressed (`.num`, width 25) is only for the time. Dates and temperatures use regular width, bold and tight (`.cal-day`, `.cal-temp`, `.w-temp`), as HomeView's "11" and "52°" do.
- **A device type scale, not a web page's.** Eyebrows are 15px bold caps; labels 16–18px; complications 22–26px; nothing is under 12px. The deck is read from a metre away.
- **Corners and columns.** The content keeps one outer margin, with complications anchored to its corners (Stack, Home) and hairlines between columns (Weather, World). Cards appear only where something is tappable.
- **Tiles are lit glass.** They are always lighter than the face, with a bright top edge and a soft lift on light faces. Each has a glyph top-left and a name plus a live second line bottom-left. With a song card above them, they go compact.
- **Never truncate a helper sentence.** If it doesn't fit, it doesn't belong there. The now-playing card only exists when there's a song.

## Not built yet

- A full-screen edge glow while Zoro listens.
- Showing more detail as you get closer to the device.
- Self-hosting Roboto Flex for offline use.
- Matching the Android WebView's pre-load background to the current face.
- An idle photo face.
