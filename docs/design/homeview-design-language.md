# moggr design language — after Apple HomeView

Research notes (Nov 2026) and the rules the deck now follows.

## What HomeView does (from Apple's launch page and product shots)

Apple announced HomeView on 13 Oct 2026: a 7" square smart display that runs "faces" like a watch.

- **The UI sits on a wallpaper, never on flat black.** Each face is a photo, a "Flow" colour field or the album art. The UI is only white text and glass over it.
- **Frosted glass tiles.** The "Home Modular" dashboard is a bento grid of translucent tiles with a lit top edge and ~28px corners. Small tiles put the glyph in the middle and a two-line label (name plus room) under it. A large tile holds one big value ("68").
- **Huge, light numerals.** The time and temperature are the hero. The photo face uses tall glass digits behind the subject.
- **Art takes over the screen.** Music and TV fill the whole screen with a colour wash taken from the cover art. Large art, white title, grey artist, a thin scrubber and glass transport buttons.
- **Glass pill buttons with an icon and a label** ("Ingredients", "Start Cooking") sit over full-bleed photos.
- **Siri** is centred white text on black, lit from below by a soft spectral glow.
- **Faces follow the day.** They wake with the house and wind down at night, down to 0.3 nits by the bed.
- **Proximity.** The screen shows more information the closer you stand.

Supporting references: iOS StandBy and Live Activities (Mobbin), the Apple Music now-playing screen (art-tinted backdrop, lyrics, glass controls), and Apple Weather city cards (big light temperature on a tinted card). Patterns from 60fps.design: Liquid Glass, Idle Animation, Widget and Player.

## How moggr translates it (937×411 landscape, battery-sensitive phone)

| HomeView | moggr |
|---|---|
| Photo or Flow face | A static two-glow gradient on `body` that follows the part of day (`data-tod`: dawn, day, dusk, night). Night is almost black. |
| Album-art wash | The existing blurred `.backdrop` on Music and on the Home now-playing card. |
| Glass tiles | `--well` (white at 10%) plus `--ring` (hairline and lit top edge). Every tile, card, chip and button uses these tokens. |
| Home Modular | The Home app grid uses square glass tiles with the glyph and name inside. |
| Floating glass | The banner and voice pill use `--float` with `backdrop-filter`. |
| Monochrome UI | Kept. Colour lives only in the wallpaper and the art. |

## Rules

1. Never put a solid dark surface on the wallpaper. Use `var(--well)` and `var(--ring)`.
2. Use `backdrop-filter` only on layers that float over changing content. Over a smooth gradient the blur shows nothing and costs GPU.
3. Make numbers the hero: weight 200–500, tight tracking, `tabular-nums`.
4. Use 26–28px corners on tiles and 999px on pills. Nested radii are concentric.
5. Nothing on the wallpaper animates. Motion happens only on touch (scale 0.95) or while Zoro is busy, which keeps the deck at 0 fps when idle.

## Next ideas (not built)

- An ambient "face" mode after idle: a full-screen photo or art with a giant glass clock (the HomeView photo face).
- A Siri-style spectral glow under the voice pill while Zoro listens.
- More detail on approach. The phone's camera or proximity sensor could switch between a glanceable face and the controls.
