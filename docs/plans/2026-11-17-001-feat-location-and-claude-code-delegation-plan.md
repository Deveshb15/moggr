---
title: "feat: Deck follows the phone's location; Zoro hands code work to Claude Code"
type: feat
status: completed
date: 2026-11-17
---

# feat: Deck follows the phone's location; Zoro hands code work to Claude Code

## Summary

Two features.
- **Location.** The Moto travels with Devesh. It asks for location once, and from then on Home, Weather and Zoro's weather and AQI answers follow where the phone is.
- **Code to Claude Code.** Zoro passes every code-related ask to Claude Code on the droplet. Claude Code always runs Opus 5.5 at medium effort, as a sandboxed `coder` user that holds no Hermes secrets. moggr deploys finished sites to Cloudflare Pages and reports milestones on Telegram and the deck.

---

## Problem Frame

**Location.** Weather and AQI are fixed to Bangalore and Mumbai (`CITIES` in `server/moggr/weather.py`). The deck treats `cities[0]` as home everywhere: Home, the clock skins and the Weather app. Zoro's spoken weather defaults to "Bangalore" (`server/moggr/intents.py`). The Android app has no location permission. The clock already follows the phone, because `LOCAL_TZ` is the device timezone and Android updates it while travelling.

**Code.** The Hermes model has no terminal: the `api_server` and `cron` toolsets in `deploy/hermes/config.yaml.example` leave it out on purpose. So Hermes' bundled `claude-code` skill, which shells out to `claude`, cannot run as configured. Claude Code 2.1.326 is installed for user `hermes` and logged in to Devesh's subscription. That user can also read `~/.hermes/.env` and `~/moggr/.env`, which hold the OpenAI, Telegram and Cloudflare credentials. `moggr-server` runs as `hermes` with `NoNewPrivileges=true`, so it cannot `sudo` to another user.

---

## Requirements

**Location**
- R1. The deck asks for coarse location once, at startup, next to the mic and camera prompts. It never asks for precise or background location.
- R2. While the deck is on screen, the phone's location reaches the server whenever it has moved about 2 km or more.
- R3. The weather list leads with the current place, using its city name, then keeps Bangalore and Mumbai. A fixed city within 30 km of the current place is dropped.
- R4. Home, the clock and Weather show the current place without other changes, because they already read `cities[0]`.
- R5. "What's the weather?" and "what's the AQI?", by voice or through Hermes' `desk_weather`, answer for the current place. "Weather in Mumbai" still answers for Mumbai.
- R6. With no location yet, everything behaves as it does today. The last known place survives a server restart.

**Code delegation**
- R7. Every code-related ask goes to Claude Code. That covers building a site, writing a script, changing or fixing code, and "make the header darker". Zoro never writes code itself.
- R8. Every Claude Code run uses `claude-opus-5-5` at `medium` effort. This includes Devesh's own SSH sessions.
- R9. Claude Code runs as user `coder`. `coder` cannot read Hermes' or moggr's secrets and has its own Claude login.
- R10. A build runs in the background. Zoro acknowledges only after the job is queued.
- R11. A finished site deploys automatically to its own Cloudflare Pages project. The link goes to Telegram once the page is confirmed live.
- R12. Only milestones are reported: done (with the link and the choices Claude made), needs a decision (one question), or failed (the reason). Each goes to Telegram. The deck shows it and speaks it only when presence says Devesh is at the desk and it is not quiet hours.
- R13. A follow-up on the same project resumes that project's Claude session.
- R14. "How's the site going?" gets a one-sentence status per project: waiting, running, live, waiting for you, or failed.
- R15. Devesh can open any project's Claude session over SSH and continue it by hand.

---

## Key Technical Decisions

**Location**
- **The phone sends; the server remembers.** Hermes and voice intents run on the server, so the location must live there. It is one owner and one phone, so the server keeps a single "here" in `data/location.json`.
- **Android `LocationManager` on the network provider, plus the platform `Geocoder`.** No Play Services dependency and no third-party reverse-geocoding API. The network provider is city-level and cheap on battery.
- **Updates only while the activity is resumed** (about 15 minutes or 2 km apart). The deck is the home screen and is on screen all day, so "while using the app" covers it. No foreground-service location, no `ACCESS_BACKGROUND_LOCATION`.
- **The bridge returns the cached fix synchronously.** `MoggrAndroid.location()` returns JSON or `""`, like the other bridge calls, and only for trusted pages.

**Code delegation**
- **Hermes reaches Claude Code through two moggr MCP tools, `code_task` and `code_status`, not a terminal.** This keeps Hermes without a shell. moggr builds a fixed command, so model, effort and flags cannot be changed from a prompt. It is the same pattern `publish_page` uses.
- **A spool folder and a systemd path unit cross the user boundary.** moggr writes a job file into a group-writable spool. A `zoro-code.path` unit starts `zoro-code.service`, which runs as `coder`, processes jobs one at a time, and writes a result file. moggr's watcher picks it up. This needs no sudo, which `NoNewPrivileges` forbids anyway, and no long-running daemon.
- **moggr deploys, not Claude Code.** Claude Code builds into the project's publish folder and stops. moggr runs `wrangler pages deploy` with its existing token, so the Cloudflare token never reaches `coder`. The deploy and live check reuse `server/moggr/pages.py`.
- **The model is enforced twice.** The runner always passes `--model claude-opus-5-5 --effort medium`. A system-wide Claude Code managed-settings file sets the same defaults, so Devesh's interactive sessions get them too.
- **Unattended runs use `--permission-mode bypassPermissions`, contained by the `coder` account.** `coder` has no secrets, writes only under its home folder, and runs under systemd hardening. Its own Claude install lives in `coder`'s home, so the `hermes`-writable `/opt/node` cannot swap the binary.
- **Structured result.** Each run uses `--output-format json` with a `--json-schema` result: status `done`, `needs_decision` or `failed`, a summary, an optional question, and the publish folder. For small choices, Claude picks a sensible default and lists it; it stops only for a decision only Devesh can make.
- **One session per project, with an id chosen in advance.** The first run passes `--session-id <uuid>` and later runs pass `--resume <uuid>`, so moggr knows the id before Claude starts. That id is what Devesh resumes over SSH.
- **Only code-build notices are gated by presence.** They carry a `present_only` flag, and the deck mutes them when it reads "away". Reminders and meetings keep speaking as they do now.

---

## High-Level Technical Design

```mermaid
sequenceDiagram
  participant D as Devesh (voice/Telegram)
  participant H as Hermes (Haiku)
  participant M as moggr-server (user hermes)
  participant S as spool dir (group zoro)
  participant C as zoro-code.service (user coder)
  participant CF as Cloudflare Pages
  participant T as Telegram
  D->>H: "build me a site for X"
  H->>M: code_task(project, instruction)
  M->>S: job.json (slug, session id, instruction)
  M-->>H: queued
  H-->>D: "On it, I'll tell you when it's live."
  S-->>C: path unit fires
  C->>C: claude -p --model claude-opus-5-5 --effort medium (--session-id | --resume)
  C->>S: result.json {status, summary, question?, publish_dir}
  M->>S: watcher reads result
  alt done
    M->>CF: wrangler pages deploy publish_dir --project-name zoro-<slug>
    M->>CF: poll until live
    M->>T: "<project> is live — <url>" + choices made
  else needs_decision
    M->>T: the one question
  else failed
    M->>T: reason
  end
  M->>D: deck notice (present_only)
```

The project lifecycle in moggr's index: `queued → running → live | needs_you | failed`. A new `code_task` on a project in any state except `running` queues it again. A project that is `running` answers "still working on it".

---

## Implementation Units

### U1. Phone location in the Android app

- **Goal:** Coarse location granted once and a cached fix with a place name, readable from the deck.
- **Requirements:** R1, R2
- **Dependencies:** none
- **Files:** `android/app/src/main/AndroidManifest.xml`, `android/app/src/main/java/dev/moggr/launcher/HomeActivity.kt`, `android/app/src/main/java/dev/moggr/launcher/Bridge.kt`, `android/app/src/test/java/dev/moggr/launcher/BridgeTest.kt`, `android/app/src/test/java/dev/moggr/launcher/ManifestTest.kt`
- **Approach:**
  - Add `ACCESS_COARSE_LOCATION` to the existing startup permission request.
  - In `onResume`, request network-provider updates (about 15 min / 2 km) and seed from the last known fix. Remove the updates in `onPause`.
  - Geocode the locality off the main thread and keep `{lat, lon, accuracy, at, name}` in a volatile field.
  - `Bridge.location()` returns that as JSON, or `""` when untrusted, not granted or no fix yet.
- **Patterns to follow:** the mic/camera request in `HomeActivity`; the `trusted` guard on every `@JavascriptInterface` in `Bridge.kt`.
- **Test scenarios:**
  - The manifest declares `ACCESS_COARSE_LOCATION` and declares neither `ACCESS_FINE_LOCATION` nor `ACCESS_BACKGROUND_LOCATION`.
  - An untrusted bridge returns `""` from `location()` even when a fix is cached.
  - A trusted bridge with no fix returns `""`. With a fix, it returns JSON carrying `lat`, `lon`, `at` and `name`.
  - A fix whose geocode failed still returns lat/lon, with an empty `name`.
- **Verification:** after installing, the Moto prompts once. A second launch does not prompt. `location()` returns the current city in the WebView console.

### U2. Server keeps "here" and leads the weather with it

- **Goal:** One persisted current place, used first by weather, AQI, voice intents and `desk_weather`.
- **Requirements:** R3, R5, R6
- **Dependencies:** none
- **Files:** `server/moggr/weather.py`, `server/moggr/app.py`, `server/moggr/intents.py`, `server/moggr/mcp_tools.py`, `server/tests/test_weather.py`, `server/tests/test_intents.py`
- **Approach:**
  - Add `POST /api/location`, authenticated like the other deck `/api` routes. It validates lat in −90..90, lon in −180..180 and a name of at most 60 printable characters. It stores the place in `data/location.json` and clears the weather cache when the place changed.
  - `Weather` builds its place list per fetch: here (labelled with its name, or "Here"), then each fixed city more than 30 km away. Each entry gets `here: true|false`.
  - The weather intent with no city named answers for `cities[0]` under its own name. "Mumbai" and "Bangalore" still pick those cities.
  - Update `desk_weather`'s docstring to say "the first entry is where Devesh is now".
- **Patterns to follow:** the existing `Weather.get()` cache and failure handling; `/api/battery` for a small authenticated POST.
- **Test scenarios:**
  - With no stored place, the list is Bangalore then Mumbai, as today.
  - A stored place in Delhi gives Delhi, Bangalore, Mumbai. Delhi carries `here: true` and its own AQI.
  - A stored place 5 km from central Bangalore gives the geocoded name first, then Mumbai only.
  - A location POST with lat 200, a 500-character name or a missing body is rejected with 400 and stores nothing.
  - An unauthenticated POST is rejected.
  - Moving the place clears the cache: the next `get()` fetches, even within the TTL.
  - The stored place survives building a new `Weather` from the same data folder.
  - "What's the weather?" with Delhi stored says "in Delhi". "What's the weather in Mumbai?" says Mumbai.
  - An air-quality failure still returns weather for the current place without AQI.
- **Verification:** posting Delhi's coordinates makes `/api/weather` lead with Delhi, and the deck's Home shows Delhi's AQI.

### U3. Deck sends the location and labels the current place

- **Goal:** The deck forwards real moves to the server before refreshing weather.
- **Requirements:** R2, R4, R6
- **Dependencies:** U1, U2
- **Files:** `deck/store.js`, `deck/apps/weather.js`, `deck/app.test.mjs`
- **Approach:**
  - Before each weather refresh, read `native?.location()`.
  - Post it when it is the first fix, when it moved 2 km or more since the last post, or when the name changed. Then refresh. Kept in memory per page load.
  - The Weather app marks the `here` entry with a small "Here" eyebrow. Home and the clock need no change.
- **Patterns to follow:** `refreshWeather` and `api()` in `deck/store.js`; optional-native calls like `native?.haptic()`.
- **Test scenarios:**
  - With no native bridge, it makes no location POST and refreshes weather as today.
  - The first fix posts once. The same fix on the next refresh does not post again.
  - A 3 km move posts. A 500 m move does not.
  - An empty string from `location()` posts nothing.
  - A failed location POST still refreshes the weather.
- **Verification:** on the Moto, Home shows the current city after a refresh, and logcat shows one location POST per real move.

### U4. The `coder` sandbox on the droplet

- **Goal:** A separate user that runs Claude Code with Opus 5.5 at medium effort and holds no Hermes or moggr secrets.
- **Requirements:** R8, R9, R15
- **Dependencies:** none
- **Files:** `deploy/coder/zoro-code.path`, `deploy/coder/zoro-code.service`, `deploy/coder/managed-settings.json`, `deploy/README.md`
- **Approach:**
  - Create user `coder` and a group `zoro` containing `hermes` and `coder`.
  - Folders: `/srv/zoro/spool` (setgid `zoro`, writable by both) and `/home/coder/sites`, which `hermes` can read so moggr can deploy publish folders.
  - Install Claude Code for `coder` with the native installer into `coder`'s home.
  - Install managed settings so every user's default model is `claude-opus-5-5` at medium effort.
  - Devesh runs `claude auth login` as `coder`, then logs the `hermes` copy out.
  - `zoro-code.service` runs as `coder` with no environment file, `ProtectSystem=strict`, a read-write path only for `coder`'s home and the spool, and a 60-minute timeout.
  - The `.path` unit watches the spool for new jobs.
  - `deploy/README.md` gets a "Claude Code" section: setup, `sudo -iu coder tmux new -A -s claude` for hand sessions, and `claude --resume <id>` to continue a Zoro project.
- **Test expectation:** none for this unit, since it is ops configuration. U5's tests cover the behaviour.
- **Verification:**
  - Run as `coder`, `cat /home/hermes/moggr/.env` and `cat /home/hermes/.hermes/.env` are both denied.
  - `claude -p "say hi" --output-format json` as `coder` reports model `claude-opus-5-5`.
  - Dropping a test job into the spool starts the service once.

### U5. The runner (`coder` side)

- **Goal:** Turn one queued job into one Claude Code run and one result file, always with the pinned model and effort.
- **Requirements:** R8, R12, R13
- **Dependencies:** U4
- **Files:** `deploy/coder/run.py`, `deploy/coder/test_run.py`
- **Approach:**
  - A stdlib-only script. It takes the oldest job without a result and checks the slug (`[a-z0-9-]{1,40}`) and that the session id is a UUID.
  - The working folder is `sites/<slug>`; it creates the folder and a minimal `CLAUDE.md` on a project's first run.
  - It runs `claude -p` with fixed flags: `--model claude-opus-5-5 --effort medium --permission-mode bypassPermissions --output-format json --json-schema <result schema>`, plus `--session-id` or `--resume`. The instruction goes in as the prompt with a short fixed preamble: build in this folder, write the deployable site to `publish/`, choose defaults for small choices and list them, stop and ask only for a decision only Devesh can make.
  - It writes `result.json` atomically.
  - A non-zero exit, a timeout, unparseable output, a hit usage limit or a `publish_dir` outside the project folder all become `failed` with a short reason.
- **Patterns to follow:** `deploy/hermes/hooks/approve_outward.py` and its test, a stdlib script with pure functions tested in isolation; `run_cmd` in `server/moggr/pages.py` for the timeout handling.
- **Test scenarios:**
  - The built argv always contains `--model claude-opus-5-5` and `--effort medium`, whatever the job file says.
  - A project's first job uses `--session-id <uuid>` and a later job on it uses `--resume <uuid>`.
  - A slug of `../etc`, `A B` or 41 characters is rejected, and no folder is created.
  - Claude output with status `done` and `publish_dir: publish` gives a `done` result with the absolute publish path inside the project.
  - A `publish_dir` of `../../hermes` gives `failed`.
  - A non-zero exit with "usage limit" in the output gives `failed` with a reason naming the limit.
  - A timeout gives `failed: timed out`.
  - Output that is not JSON gives `failed`, and the raw tail is saved to the job's log file.
  - `needs_decision` with a question passes the question through unchanged.
  - Two pending jobs are processed oldest first, one at a time.
- **Verification:** a real job "make a one-page site that says hello" ends with `done` and a `publish/index.html`.

### U6. moggr queues jobs, deploys results and reports milestones

- **Goal:** The two MCP tools, a result watcher, a per-project Pages deploy, and Telegram plus deck notices.
- **Requirements:** R7, R10, R11, R12, R13, R14
- **Dependencies:** U5 (result shape)
- **Files:** `server/moggr/code.py`, `server/moggr/pages.py`, `server/moggr/mcp_tools.py`, `server/moggr/app.py`, `server/tests/test_code.py`, `server/tests/test_pages.py`
- **Approach:**
  - `code.py` keeps a projects index in the moggr data folder: slug, title, session id, state, URL, last summary and last question.
  - `code_task(project, instruction)` derives or reuses the slug and refuses a `running` project. It writes the job file and returns `queued`.
  - `code_status(project?)` reads the index.
  - A watcher polls the spool for new `result.json` files.
    - `done`: deploy the publish folder to the Pages project `zoro-<slug>`, creating it on its first deploy, and wait until the URL serves the page. Then send Telegram "<title> is live — <url>" with the listed choices, and a `present_only` deck notice.
    - `needs_decision`: send the question to Telegram, plus a `present_only` notice.
    - `failed`: send the reason to Telegram.
  - Each result is handled once and recorded in the index.
  - `pages.py` gains a deploy of a given folder to a given project, reusing its lock, `run_cmd`, the live check and the secret scan. `publish()` keeps its behaviour.
- **Patterns to follow:**
  - `jobs.watch` and `jobs.changes` for the poll-and-announce-once pattern.
  - `Pages.publish` for wrangler, the live check and the `hermes send` call.
  - `research_notice` and `meeting_soon` in `app.py` for notices.
- **Test scenarios:**
  - `code_task` on a new project writes one job with a fresh UUID and state `queued`.
  - A second task on the same project reuses that UUID.
  - `code_task` on a `running` project writes nothing and returns "still working on it".
  - A project name like "Devesh's Portfolio!" becomes slug `deveshs-portfolio`. An empty name is rejected.
  - A `done` result runs a deploy with `--project-name zoro-<slug>`, with the token only in the environment. Then exactly one Telegram send carries the URL, and the state becomes `live`.
  - A deploy that never goes live, or exits non-zero, marks the project `failed` and sends "deploy failed" rather than a link.
  - A publish folder containing something that looks like a key is not deployed and is reported as failed.
  - A `needs_decision` result sends the question and sets state `needs_you`. The next `code_task` on it resumes the same session.
  - The watcher announces each result exactly once across two polls and survives a restart, because the handled flag lives in the index.
  - `code_status()` with three projects in different states returns one line each.
  - Existing `publish_page` tests still pass unchanged.
- **Verification:** "Zoro, build a one-page site that says hello" leads to a Telegram link within minutes. The link serves the page, and the deck spoke the notice while Devesh was at the desk.

### U7. Zoro's rules and presence-gated notices

- **Goal:** Hermes sends all code work to `code_task`, and code notices stay silent when Devesh is away.
- **Requirements:** R7, R10, R12, R14
- **Dependencies:** U6
- **Files:** `deploy/hermes/SOUL-code.md`, `deck/store.js`, `deck/app.test.mjs`, `server/moggr/app.py`
- **Approach:**
  - `SOUL-code.md` says:
    - Anything that writes, changes, fixes, builds or deploys code goes to `code_task`, with a short project name and a self-contained instruction.
    - Only after it returns `queued`, say exactly "On it, I'll tell you when it's live."
    - Devesh's reply to a pending question goes to the same project.
    - Status questions use `code_status`.
    - Never write code inline, never use `delegate_task` for code, never put secrets in an instruction.
  - It is appended to `~/.hermes/SOUL.md` with a backup, like the other fragments.
  - The ack phrase joins the warmed acks in `app.py`.
  - `showNotice` skips speaking a `present_only` notice while presence reads "away". It still shows it on screen.
- **Patterns to follow:** `deploy/hermes/SOUL-research.md` for wording and exact ack phrases; `showNotice` and `isQuiet` in `deck/store.js`.
- **Test scenarios:**
  - A `present_only` notice while away is shown, not spoken, and has no haptic.
  - The same notice while present and outside quiet hours is spoken.
  - A `present_only` notice during quiet hours is not spoken.
  - A notice without the flag while away still speaks, as today.
  - `Sentences` keeps "On it, I'll tell you when it's live." as one piece.
- **Verification:**
  - A Telegram message "fix the typo on my hello site" queues a job on that project; Zoro does not answer with code.
  - "What's the weather?" still goes to the weather intent, not `code_task`.

---

## Scope Boundaries

- No GPS, no location history, no updates while the screen is off or the app is backgrounded.
- No change to `meeting_soon`'s fixed `Asia/Kolkata` formatting or other server-side timezones.
- One build at a time; a second project waits its turn.
- No GitHub repo per project, no live progress view, no per-step chatter.

### Deferred to Follow-Up Work

- Letting Claude Code work on the moggr repo itself ("Zoro, fix the cricket card"). It needs a checkout, tests and a deploy path for moggr, which is a separate plan.
- Asking before a new site's first deploy. Revisit if an unwanted site ever goes public.
- Server-side timezone from the current place (Open-Meteo returns it) for meeting times and Hermes' sense of "now".

---

## Risks & Dependencies

| Risk | Mitigation |
|---|---|
| Subscription usage limits: Opus at medium effort can hit the 5-hour limit on a long build | The runner reports `failed` with the limit and reset time, and Devesh resumes later; no automatic retry loop |
| `bypassPermissions` plus web content means a prompt injection could act as `coder` | `coder` has no secrets, writes only to its home and the spool under systemd hardening, and never sees the Cloudflare token |
| Managed-settings key names for model and effort may differ in Claude Code 2.1.x | The runner's CLI flags are what actually enforce them; U4 verification checks the reported model, and keys are confirmed at implementation |
| Android `Geocoder` returns nothing on some networks | Name falls back to "Here", and lat/lon still drive weather and AQI |
| Presence reads "away" while Devesh sits still | Only code notices are gated, and Telegram always carries the message |
| Parallel sessions share the droplet and the moggr checkout | Deploy only the files changed here and restart `hermes gateway` after `moggr-server` |

---

## Operational Notes

- Claude Code is already logged in as `hermes`. After U4, log in again as `coder` and run `claude auth logout` as `hermes`, so only the sandbox holds the subscription token.
- The Cloudflare token needs permission to create Pages projects, not only deploy to the existing one. Check its scope before U6 goes live.
- Restart order after deploying server changes: `moggr-server`, then `hermes gateway`.
