# moggr

**An old Android phone on your desk, turned into a voice assistant you can talk to.** Say "Hey Zoro" and ask for music, a timer, the weather, the score, a reminder, or real work that runs in the background and reports back on Telegram.

moggr is the desk: a full-screen web deck that runs on the phone, a small Python server, and an Android launcher that hears the wake word. Zoro, the assistant, runs on [Hermes Agent](https://github.com/NousResearch/hermes-agent) on your own server.

![Home](docs/screenshots/home.png)

| | |
|---|---|
| ![Weather](docs/screenshots/weather.png) | ![World clocks](docs/screenshots/world.png) |
| ![Clock, night face](docs/screenshots/clock.png) | ![Focus timer](docs/screenshots/focus.png) |

<sub>Screenshots from a local server with live weather, at the phone's 937×411 CSS size. The deck changes colour through the day; these show five of its faces.</sub>

## What it does

- **Voice first.** "Hey Zoro" runs on the phone (sherpa-onnx), so no audio leaves it until you speak. Speech-to-text uses OpenAI, with local Whisper as the fallback, and Zoro speaks back with Kokoro. Simple commands skip the agent and act in about 1–2 s.
- **A deck that stays on.** Home, Clock, Weather with air quality, World clocks, Focus timer, Music and an app launcher. Flat colour faces change through the day and take the colour of the album cover while music plays.
- **Music.** Spotify search, play, queue and likes. An optional Mac helper controls whatever your Mac is playing. "What's this song?" listens and names it.
- **An agent that does real work.** Quick things get answered on the spot. Research and multi-step tasks become background jobs that report on Telegram. "Build me a page that…" goes to Claude Code in a sandboxed user and comes back as a live link.
- **Memory and routines.** "Remember that…", voice notes, reminders, a morning briefing, meeting alerts from Google Calendar, price watchers.
- **Live scores** for big cricket, F1 and football matches, shown and never read out.
- **Presence.** While the phone charges, its camera watches for motion (a 32×24 grey frame, kept on the phone). The screen dims when you leave, and after 90 minutes you get a nudge to stretch.

## How it fits together

```mermaid
flowchart LR
  subgraph Phone["Android phone (launcher)"]
    W["Wake word<br/>sherpa-onnx"] --> D["Deck<br/>(WebView)"]
  end
  subgraph Server["Your server"]
    C[Caddy HTTPS] --> M["moggr-server<br/>FastAPI"]
    M -- "chat (loopback)" --> H["Hermes Agent<br/>(Zoro)"]
    H -- "MCP tools" --> M
  end
  D -- "voice, events (SSE)" --> C
  M --> S[(Spotify)]
  M --> O[(OpenAI STT)]
  H --> T[(Telegram)]
  Mac["Mac helper (optional)"] --> C
```

- The deck sends what you said to `moggr-server`. The server transcribes it and handles commands itself, such as music, timers and weather. Anything else streams to Hermes, and the reply is spoken sentence by sentence.
- Hermes reaches the desk through moggr's MCP tools: open apps, show notices, play music, read the weather, save notes, publish pages, start code jobs.
- Only Caddy is public. Hermes, the MCP endpoint and every admin view stay on loopback.

## Repository

| Path | What |
|---|---|
| [`server/`](server) | `moggr-server`: FastAPI app, voice pipeline, Spotify, MCP tools, watchers (Python 3.12, uv) |
| [`deck/`](deck) | The deck: plain ES modules, no build step |
| [`android/`](android) | Launcher app: WebView, wake word, native mic, battery (Kotlin) |
| [`mac/`](mac) | Optional Mac helper for now-playing and media control |
| [`deploy/`](deploy) | Server setup: cloud-init, Caddy, systemd, Hermes config and prompts, Claude Code runner |
| [`docs/`](docs) | Build log, plans and design notes |

## Try the deck locally

You don't need a phone, a server or Hermes for this. You need [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/Deveshb15/moggr && cd moggr/server
export MOGGR_SECRET=$(openssl rand -hex 32) MOGGR_MCP_TOKEN=local HERMES_KEY=none \
       MOGGR_DATA=/tmp/moggr-data MOGGR_PUBLIC_URL=http://127.0.0.1:8000 MOGGR_TZ=Europe/London \
       MOGGR_CITIES="London:51.51:-0.13,New York:40.71:-74.01"
uv run uvicorn moggr.app:main --factory --port 8000 &
until curl -sf http://127.0.0.1:8000/health >/dev/null; do sleep 1; done   # first run installs packages
uv run python -m moggr.pair   # open the printed link in Chrome or Firefox
```

Safari won't keep the pairing cookie over plain `http`, so use another browser locally. Clock, weather, world clocks and focus all work. Talking to Zoro needs Hermes, and Music needs Spotify keys.

## Run your own

[**deploy/README.md**](deploy/README.md) walks through the whole setup: server, Hermes, moggr-server, HTTPS, pairing, the Android launcher, then the optional parts (Spotify, Mac helper, Pages, Claude Code jobs). Every setting is in [`deploy/env.example`](deploy/env.example), and each optional feature stays off until its keys are set.

What you set to make it yours:

| Where | Setting |
|---|---|
| `.env` | `MOGGR_OWNER` (your name), `MOGGR_TZ`, `MOGGR_CITIES` (weather), `MOGGR_STT_PROMPT` (your accent and words), `MOGGR_PUBLIC_URL` |
| `android/local.properties` | `moggr.host=your.domain` |
| `deploy/Caddyfile` | your domain |
| `~/.hermes/SOUL.md` | Zoro's persona, from [`deploy/hermes/SOUL.md`](deploy/hermes/SOUL.md) and the `SOUL-*.md` parts |

These are still set in code:

- **The name "Zoro" and the wake phrase.** They are in the prompts, the server's fast lane and `android/app/src/main/assets/kws/keywords.txt` (see [android/README.md](android/README.md)).
- **Quiet hours (3–9 am)**, when nothing is spoken. They are in `deck/lib/time.js`, `deck/store.js` and `server/moggr/code.py`.
- **The world-clock cities** are in `deck/lib/time.js`, and **the faces** are in `deck/lib/faces.js`.
- **Named-city weather by voice** answers instantly only for Bangalore and Mumbai (`server/moggr/intents.py`); questions about other cities go to Hermes instead, which is slower. The Weather screen shows the first two `MOGGR_CITIES`.
- **Local Whisper's hint words** (`VOCAB`, `KEYWORDS` in `server/moggr/voice.py`) name Indian cities. Cloud speech-to-text uses `MOGGR_STT_PROMPT` instead.

## Tests

```sh
(cd server && uv run pytest)
node --test deck/app.test.mjs
(cd android && ./gradlew testDebugUnitTest)   # needs JDK 21
```

## Status

This is a personal project, built for one desk and one Moto g40. It runs every day, but expect rough edges outside that setup. [docs/build-log.md](docs/build-log.md) records what was built, why, and what was measured.

## License

[MIT](LICENSE).
