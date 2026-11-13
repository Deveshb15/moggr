---
title: "feat: Jarvis upgrade for Zoro — reliable wake word, research to Telegram, instant acks, published pages"
type: feat
status: active
date: 2026-11-13
---

# feat: Jarvis upgrade for Zoro

## Summary

Make Zoro feel like a real assistant. "Hey Zoro" should wake it when you say it, and only then. A spoken request for research becomes a background job that sends the report to your Telegram, and Zoro tells you so straight away. Zoro can turn a page or report into a link. Its replies start sooner.

Most of this reuses what Hermes v0.23.1 already has: one-off cron jobs with Telegram delivery, the encrypted login vault, and Google sign-in on the alt account. The new code is:
- wake-word fixes on the phone;
- a small watcher that tells the deck when a report is delivered;
- a cache of pre-recorded acknowledgements;
- one `publish_page` tool.

The two unfinished steps from the voice plan (the shorter end-of-speech wait and native wake capture) close it out.

---

## Problem Frame

**Wake word.** It misses real calls and fires with nobody speaking. The settings explain most of it:
- `keywords.txt` uses boost `4.0` and threshold `#0.02`. sherpa-onnx's defaults are 1.0 and 0.25, so it triggers about 12 times more easily.
- The app ships the int8 encoder and joiner (`android/fetch-wake-word.sh`). Hermes' own engine uses the fp32 files of the same model.
- The energy gate feeds the spotter only loud chunks, and the stream is never reset when the gate closes. So separate sounds may get stitched into one false "Hey Zoro". This is likely but not proven.
- Some "misses" are probably wakes that fired but clipped the question, because the page needs 0.7–1.5 s to start recording.

**Research requests.** Today a spoken research request blocks the desk and never reaches Telegram:
- The persona tells Zoro to use `delegate_task`. The API server has no async delivery, so it runs inline. The log shows a 26 s blocking run that held moggr's `chat_lock`.
- Hermes deliberately gives the model no `send_message` tool.
- Cron is the delivery path. From the desk, `action=run` also falls back to running inline (`tools/cronjob_tools.py` checks `async_delivery_supported`), so the job has to be scheduled with "in 1m". A bare "1m" schedule repeats.

**Pages.** Zoro has no way to publish one. The deck cookie is `SameSite=Lax` and moggr doesn't check where requests come from. So a page served from any `*.<your domain>` subdomain could make the deck's browser send requests to the deck API with that cookie.

**Speed.** End of speech to first audio is about 5–6 s for Hermes answers. That is about 0.8 s VAD wait, 1.6 s STT, 2.3 s Hermes and 1.3 s for the first TTS piece, all read from the server journal. An acknowledgement only plays once Hermes has written it and Kokoro has synthesized it.

Sources: `research-opus.md` and `research-gpt.md`, Jarvis research reports kept in this session's scratchpad. Claims that the two reports disagreed on were checked against the Hermes source on the droplet.

---

## Requirements

**Wake word**
- R1. Under 0.5 false wakes per listening hour in normal desk noise, plus one hour of TV or music.
- R2. At least 90% of "Hey Zoro" calls at 1 m and 3 m wake it, at normal volume.
- R3. Both numbers are measured from device logs before and after each change.

**Research to Telegram**
- R4. A spoken research request becomes a background job, and the desk turn ends within a normal voice turn.
- R5. Zoro says "On it, I'll send it to you on Telegram" only after the job exists.
- R6. The report arrives in your Telegram DM, with sources. A failed job sends a failure notice instead.
- R7. "Is my research done?" and "cancel the research" work by voice.
- R8. The deck shows "sent to Telegram" only after Hermes confirms delivery.
- R9. Unattended jobs never get the signed-in browser or the terminal.

**Speed**
- R10. The fixed acknowledgements play as soon as Zoro emits them, with no TTS wait.
- R11. The end-of-speech wait shrinks to a calibrated value.
- R12. "Hey Zoro, <question>" said in one breath is heard in full (voice plan R3).

**Pages**
- R13. Zoro can publish a page or report and get a working link, on a site separate from the deck.
- R14. The link is sent to your Telegram.
- R15. Secret-shaped content is refused, and private data stays out of public pages.

**Accounts**
- R16. Zoro signs up with "Continue with Google" on the alt account wherever a site offers it.
- R17. Any password a site needs lives only in Hermes' built-in vault, and the model never sees it.
- R18. The Cloudflare token can only deploy Pages.
- R19. Zoro has its own GitHub machine account with a repo-scoped token.
- R20. No payment methods anywhere.

**No regressions**
- R21. Tap to talk, follow-ups, tap to stop, notices, reminders, Sleep and the fast lane keep working.

---

## Key Technical Decisions

- **Wake word: fix the settings before adding anything.**
  - Reset the stream when the gate closes after its hang.
  - Switch to the fp32 encoder and joiner.
  - Start at about `:1.5 #0.20`, then tune from the logs in steps of 0.05.
  - The keyword line becomes a runtime calibration override, like the existing gate tune extras, so tuning doesn't need a rebuild.
  - Variant spellings ("Zorro") are generated with sherpa's `text2token` from the model's own BPE, never written by hand. Each one is added only if the logs justify it.
- **Wake check rides on the native wake turn, and only if the measurements need it.** After U8, the wake-turn clip includes the pre-roll, so the turn's own transcript starts with the wake phrase. The server drops a wake turn whose transcript has no Zoro-like word near the start, and strips the phrase before the fast lane and Hermes. It costs nothing extra and adds no delay. It isn't possible before U8, because today the web recorder starts after the chime. The Opus report's separate 1.5 s verifier upload isn't needed.
- **Research uses Hermes cron one-shots, not delegation.** Zoro creates the job with:
  - schedule `"in 1m"` and `repeat 1`;
  - `deliver: "telegram:<owner chat id>"` and `failure_deliver` to the same chat;
  - a self-contained prompt;
  - `name` prefixed `research:`;
  - an explicit narrow `enabled_toolsets`: web, delegation, memory, and moggr for `publish_page`.

  The up-to-one-minute start delay is accepted. Hermes already handles status, cancel, saved output, failure notices and restart safety. Delegation stays for short multi-step work that finishes inside a turn.
- **The deck notice comes from a moggr watcher, not from the job.** If the job called `notify_deck` itself, the deck would say "sent" before delivery happened. moggr runs as the `hermes` user, so it can read `~/.hermes/cron/jobs.json`. Finished one-shots stay in the file as retired records, with `last_status`, `last_delivery_error` and `last_delivery_unverified`. The watcher announces only a run that is confirmed delivered, or one that failed.
- **Acknowledgements are fixed phrases cached as audio.** moggr synthesizes the exact phrases once at startup. `synth_early` returns the cached WAV when a "say" matches one exactly. The persona tells Zoro to use those exact words. Any other text is synthesized as today.
- **Pages go to Cloudflare Pages: one project, one folder per page, deployed with `wrangler`.**
  - `*.pages.dev` is on the Public Suffix List, so it is a separate site from `<your domain>`: the deck cookie is never in scope there, Lax or not.
  - Every publish deploys the whole folder, and wrangler skips unchanged files by hash.
  - Node and wrangler are installed on the droplet; they are not there today.
  - The token can only edit Pages, with no DNS or zone scope.
  - The droplet-hosted fallback is not built.
- **No per-page approval.** Publishing what you asked for is the point. The tool itself refuses secret-shaped content and oversized pages. The persona forbids putting email, calendar, contact details or memory about other people in a page unless you asked for that exact page. Pages are unlisted, not private, and the tool says so when it returns the link.
- **The link goes to Telegram from moggr via `hermes send`.** That CLI sends to your own DM with no model involved. The model still has no general "send to any chat" tool.
- **Accounts: Google sign-in first, the built-in vault for the rest, no 1Password.**
  - Sign-ups use "Continue with Google" on the alt account.
  - When a site requires a password, Zoro stops and asks you to save one in the Hermes web chat's masked prompt or with `hermes vault add`. Hermes has no model-blind "generate a password" action, and the masked prompt doesn't appear on Telegram, at the desk or in cron.
  - SMS codes go to your phone; you type them in the live view.

---

## High-Level Technical Design

### A spoken research request

```mermaid
sequenceDiagram
  participant U as You (desk)
  participant D as Deck
  participant M as moggr
  participant H as Hermes (desk session)
  participant C as Hermes cron
  participant T as Telegram
  U->>D: "Hey Zoro, research X"
  D->>M: /api/voice
  M->>H: transcript
  H->>H: cronjob_manage create (in 1m, deliver telegram, narrow toolset)
  H-->>M: "On it, I'll send it to you on Telegram." (only after create succeeded)
  M-->>D: cached ack audio plays at once
  Note over C: ≤ 60 s later
  C->>C: research run (web, delegation to Sonnet)
  C->>T: report + sources (or failure notice)
  M->>M: watcher sees last_status ok, delivery confirmed
  M-->>D: notice "X research is on Telegram"
```

### Wake pipeline after this plan

```mermaid
flowchart LR
  MIC[Mic 200 ms chunks] --> G{Energy gate}
  G -- closed after hang --> R[reset KWS stream]
  G -- open --> K[sherpa KWS fp32<br/>~:1.5 #0.20]
  K -- hit --> N[native turn capture U8<br/>pre-roll + question]
  N --> S[server STT]
  S -- no Zoro near start<br/>U9, conditional --> X[drop quietly, log wake rejected]
  S -- Zoro present --> Q[strip phrase → fast lane / Hermes]
```

---

## Implementation Units

### Phase A — Wake word

### U1. Stop stitched sounds, full-precision model, sane thresholds

**Goal:** Far fewer false wakes, without losing real ones.
**Requirements:** R1, R2, R21.
**Dependencies:** none.
**Files:** `android/app/src/main/java/dev/moggr/launcher/WakeWordService.kt`, `android/fetch-wake-word.sh`, `android/app/src/main/assets/kws/keywords.txt`, `android/app/src/main/java/dev/moggr/launcher/HomeActivity.kt` (passes the override through), `deck/lib/voice.js` (reads `keywords` from the calibration override), `android/app/src/test/java/dev/moggr/launcher/BatteryTest.kt`.
**Approach:**
- When the gate closes without a hit, reset the spotter's stream in the existing `wasOpen` branch. Two sounds separated by a closed gate then never decode as one.
- `fetch-wake-word.sh` copies the fp32 encoder and joiner instead of the int8 files, with checksums as today. APK size grows by a few MB.
- Default keyword line `▁HE Y ▁ Z OR O :1.5 #0.20 @HEY_ZORO`.
- A runtime keywords override travels the same path as the gate tune extras (`moggr.calibrate` → Bridge → service extra). The service passes it to `createStream(keywords)` on the next fresh stream.
- Log which keyword line is active at startup.
**Patterns to follow:** `requestTune` / `EXTRA_*` handling in `WakeWordService`, the `moggr.calibrate` JSON in `deck/lib/voice.js`.
**Test scenarios:**
- The gate closes after its hang with no hit: the stream-reset hook is called once. Pull the decision into a pure helper next to `EnergyGate` so it can be tested.
- The gate stays open into a hit: no reset happens before the hit is read.
- A keywords override that is empty or malformed is ignored, and the default line is used.
- A valid override replaces the default line for the next stream only after a fresh stream is created.
**Verification:** the startup log shows fp32 files and the active keyword line. A day of normal use shows fewer `kws hit` lines with no following question.

### U2. Measure wake quality

**Goal:** Numbers for R1 and R2 before and after U1, to decide whether U9 is needed.
**Requirements:** R3.
**Dependencies:** U1.
**Files:** `deploy/README.md` (the procedure and results table).
**Approach:**
- **False wakes:** count `kws hit` lines that led to no-speech or an unrelated transcript. Use 24 h of normal listening plus 1 h of TV or music, divided by listening hours from the `kws stats` lines.
- **Misses:** 30 calls each at 1 m and 3 m, quiet and with music at 50%. Hits divided by attempts. Gate-open segments with a high peak and no hit are candidate misses.
- If R1 is still missed after tuning, run U9 after U8. If R2 is missed, lower the threshold by one step and repeat.
**Test expectation:** none, because this is a measurement procedure.
**Verification:** the before and after numbers are recorded in `deploy/README.md`.

### Phase B — Research to Telegram

### U3. Research-job rules and a narrow cron toolset

**Goal:** "Research X" becomes a Telegram-delivered background job, with honest acknowledgement, status and cancel.
**Requirements:** R4, R5, R6, R7, R9.
**Dependencies:** none. U5 supplies the exact ack phrases.
**Files:**
- `deploy/hermes/SOUL-research.md` (new): the rule text, appended to the droplet's `SOUL.md`. It follows the `SOUL-browser.md` pattern.
- `deploy/hermes/config.yaml.example`: the cron toolset line and comments.
- `deploy/README.md`.
**Approach:**
- Replace the persona's "heavy work → delegate_task" sentence with a rule for research, comparisons and anything over about 20 s:
  - First call `cronjob_manage list`. If a running `research:` job matches, say so instead of starting another.
  - Otherwise create a one-shot with all of the following:
    - schedule `"in 1m"`, repeat 1;
    - deliver and failure_deliver set to the owner Telegram chat id;
    - name `research: <topic>`;
    - explicit `enabled_toolsets`: web, delegation, memory, moggr;
    - a self-contained prompt covering scope, depth, "cite URLs with dates", "deliver what you have after about 15 minutes", and "use publish_page only when a page was asked for".
  - Only after create succeeds, say exactly "On it, I'll send it to you on Telegram."
  - On failure, say exactly "I couldn't start that."
- "Is it done?" → `cronjob_manage list`, then read back the status. "Cancel the research" → cancel, then remove that job.
- Reminders keep the current local-delivery rule.
- Also set the cron platform default toolset to the same narrow list, if Hermes accepts a `cron` key under `platform_toolsets`. If it doesn't, the per-job list in the rule is the only control (see Open Questions).
- The owner chat id goes into the droplet's SOUL.md, not into the repo copy. The repo copy uses a placeholder.
**Test expectation:** none for code. The acceptance trial in Verification is the test.
**Verification:** from the desk, "research the best 27-inch monitors under ₹30k":
- The turn ends in a normal turn time with the ack.
- `hermes cron list --all` shows the one-shot with the narrow toolset.
- A report with sources arrives in Telegram within a few minutes.
- "Is my research done?" answers correctly.
- A second request for the same topic while it runs is caught.
- "Cancel the research" stops it, and nothing is delivered.

### U4. Delivery watcher → deck notice

**Goal:** The deck says a report is on Telegram only once Hermes has confirmed delivery.
**Requirements:** R8, R21.
**Dependencies:** U3.
**Files:** `server/moggr/jobs.py` (new), `server/moggr/app.py` (started in `lifespan` with `background()`), `server/tests/test_jobs.py` (new).
**Approach:**
- Every 30 s, read `jobs.json` from the Hermes home (an env path with a default).
- Keep the last seen `last_run_at` for each `research:` job.
- When a job's run is new:
  - `last_status` ok, no `last_delivery_error`, and not `last_delivery_unverified` → publish `notify` with "<topic> is on Telegram", `speak` true, using the existing notify event shape from `notify_deck`.
  - Failed or `delivery_failed` → notify "<topic> research failed — details on Telegram".
- Seed the seen-state on startup, so a restart doesn't replay old notices.
- A missing or malformed file logs once and keeps polling.
- Reuse the notice and Sleep behaviour that already exists: notices stay silent while the deck sleeps.
**Patterns to follow:** `notify_deck` in `server/moggr/mcp_tools.py` for the event shape, and `background()` in `app.py`.
**Test scenarios:**
- A new run with ok status and confirmed delivery publishes one "on Telegram" notice. The next poll publishes nothing.
- A run with `last_delivery_unverified` true publishes nothing until it becomes verified.
- A failed run publishes one failure notice.
- On startup, jobs already finished produce no notice.
- Non-`research:` jobs, such as reminders, are ignored.
- A missing file, a truncated JSON and a file mid-write each log, publish nothing, and the next poll recovers.
**Verification:** in the U3 trial, the deck notice appears after the Telegram message, not before.

### Phase C — Instant acknowledgements

### U5. Cached acknowledgement audio

**Goal:** The fixed acknowledgements start playing as soon as Zoro emits them.
**Requirements:** R10, R5.
**Dependencies:** none. U3 uses the phrases.
**Files:** `server/moggr/voice.py` or `server/moggr/app.py` (the phrase cache and lookup in `synth_early`), `server/tests/test_voice.py`, `server/tests/test_chat.py`.
**Approach:**
- One short list of exact phrases:
  - "On it, I'll send it to you on Telegram."
  - "On it, give me a minute."
  - "I couldn't start that."
  - "Done."
- Synthesize them once, in the background after startup.
- In `synth_early`, a piece that exactly matches a cached phrase returns a finished task holding the cached WAV. Other pieces are unchanged.
- The cache warms lazily if startup synthesis fails.
- The persona (U3) uses the phrases word for word.
- The `Sentences` splitter must not split these phrases. Check that the Telegram phrase stays one piece.
**Test scenarios:**
- A "say" that exactly matches a cached phrase doesn't call `voice.speak` again (a fake `Voice` counts the calls), and `/api/speak` returns the cached audio.
- A near-miss ("On it! I'll send it…") synthesizes normally.
- A failed startup synthesis falls back to normal synthesis for that phrase, with no error to the deck.
- `Sentences` keeps "On it, I'll send it to you on Telegram." as a single piece.
**Verification:** in the turn logs, the gap from the ack "say" to playback is close to the network time only.

### Phase D — Published pages

### U6. `publish_page` on Cloudflare Pages

**Goal:** Zoro turns HTML or a Markdown report into a working link, and sends it to Telegram.
**Requirements:** R13, R14, R15.
**Dependencies:** U10 (the Cloudflare token and project).
**Files:** `server/moggr/pages.py` (new), `server/moggr/mcp_tools.py` (`publish_page` tool), `server/tests/test_pages.py` (new), `deploy/README.md` (Node and wrangler install, token, project), `deploy/hermes/SOUL-research.md` (the privacy rule).
**Approach:**
- `publish_page(title, content, kind="html"|"markdown", notify=True)`. Markdown is rendered into one fixed, plain template. HTML is used as given.
- Validate before writing:
  - at most 2 MB;
  - refuse secret-shaped content: common API-key prefixes, `KEY=value` lines, private-key blocks;
  - no file paths are accepted from the model, only content.
- Write to `<pages root>/<22-char random slug>/index.html`, then run `wrangler pages deploy <root> --project-name <project>`. Run it as a subprocess with the token in its environment only, never in arguments or logs, and a timeout.
- Fetch `https://<project>.pages.dev/<slug>/` until it returns the expected title, within a bounded wait. Only then return the URL, with a note that the link is unlisted, not private.
- With `notify`, run `hermes send --to telegram "<title> — <url>"`.
- Any failure returns a plain error string for Zoro to say. Nothing is half-announced.
- Persona rule: never put email contents, addresses, phone numbers, calendar details or memory about other people in a page, unless Devesh asked for that exact page.
**Patterns to follow:** the existing tools in `mcp_tools.py` (plain-string results, input trimming), and `asyncio.to_thread` / subprocess use in the server.
**Test scenarios:**
- Valid HTML writes one new slug folder, calls deploy once (fake runner), checks the URL (fake HTTP), and returns it.
- Markdown is rendered into the template, and script tags in the Markdown don't run (they are escaped).
- Content over 2 MB, an `sk-…`-style key, an `ANTHROPIC_API_KEY=` line and a `BEGIN PRIVATE KEY` block are each refused before anything is written.
- A deploy that times out or exits non-zero returns an error, sends nothing to Telegram, and leaves no half-announced link.
- A page that never comes up before the wait ends returns an error.
- `notify=False` deploys but doesn't call `hermes send`.
- The token never appears in the command line passed to the runner.
**Verification:** "make me a page comparing those monitors" from Telegram or as a research job → a `pages.dev` link arrives on Telegram and opens on the phone. The deck cookie isn't sent there; check in the browser devtools.

### Phase E — Voice speed (from the voice plan)

### U7. Shorter end-of-speech wait

**Goal:** Recording stops sooner after you finish talking.
**Requirements:** R11.
**Dependencies:** none. The logs from the voice plan's U1 already exist.
**Files:** `deck/lib/voice.js`, `deck/app.test.mjs`.
**Approach:** this is the voice plan's U5 as written (`docs/plans/2026-11-11-002-feat-alexa-responsive-voice-plan.md`). `VAD.endSilence` goes from 800 ms to the value the logged in-sentence pauses support, about 500–600 ms. The calibration override keeps working.
**Test scenarios:** 550 ms of silence after speech stops the recording; a 400 ms pause inside a sentence doesn't.
**Verification:** the logged end-of-speech delay drops by the expected amount, with no turns cut off mid-sentence.

### U8. Native wake-turn capture

**Goal:** "Hey Zoro, <question>" in one breath works, and wake turns skip the page's mic startup.
**Requirements:** R12, R21, and the basis for U9.
**Dependencies:** U1, U7.
**Files and approach:** the voice plan's U7 as written: the native endpointer, the WAV in the app cache, `ACTION_TURN_AUDIO`, the trusted `Bridge.readTurn` / `cancelTurn`, and `/api/voice` accepting `audio/wav`. There is one addition. The clip starts with the pre-roll, which holds the wake phrase. The turn request is marked as a wake turn (its turn id already starts with `w`), so the server knows the transcript may begin with "Hey Zoro".
**Test scenarios:** the voice plan's U7 scenarios, plus:
- the clip's first samples are the pre-roll chunks;
- the server strips a leading "hey zoro" or "hey zorro" from a wake-turn transcript before the fast lane, so "Hey Zoro, pause the music" still matches the pause intent.
**Verification:** as in the voice plan. Also, "Hey Zoro what time is it" in one breath is answered correctly.

### U9. Wake check from the wake-turn transcript (conditional)

**Goal:** Drop false wakes that U1 didn't remove.
**Requirements:** R1.
**Dependencies:** U8. Run only if U2's numbers after U1 still miss R1.
**Files:** `server/moggr/app.py` (`voice_events`), `server/tests/test_chat.py` or `server/tests/test_voice.py`.
**Approach:**
- For wake turns only, require a Zoro-like word in the first few words of the transcript: zoro, zorro, soro, sorrow-like spellings.
- Explicitly don't accept "zero", which is the known false-wake word.
- On a miss: end the turn as no-speech with no reply, and log `wake rejected` with the transcript length but not the text.
- Tap turns and follow-ups are never checked.
**Test scenarios:**
- A wake turn "hey zoro what's the weather" passes and reaches the fast lane as "what's the weather".
- "hey zorro play music" passes.
- "the score was zero to one" is rejected quietly.
- A tap turn with no wake phrase passes.
- A follow-up passes.
**Verification:** the false-wake rate from U2's procedure falls below R1. The miss rate doesn't get worse.

### Phase F — Accounts

### U10. Zoro's accounts and tokens

**Goal:** The accounts this plan needs exist, are scoped, and are written down.
**Requirements:** R16, R17, R18, R19, R20.
**Dependencies:** none. U6 needs the Cloudflare part.
**Files:** `deploy/README.md` (account inventory: owner, purpose, scope, expiry, where to revoke), `deploy/hermes/SOUL-research.md` (the sign-up and password rules).
**Approach:**
- **Cloudflare:** a Pages project for Zoro's pages, and an API token with Account → Cloudflare Pages → Edit only. It goes in the moggr server's env file (0600), not in Hermes' env.
- **GitHub:** you create one machine account, which GitHub's terms allow (one free machine account per person). Make a fine-grained token limited to chosen repos, with a 90-day expiry. It is given only to the Telegram session's terminal through Hermes' env. Collaborator with write, never admin. Branch protection on anything it can push to.
- **Persona rules:**
  - Sign up with "Continue with Google" on the alt account when a site offers it.
  - Otherwise stop and ask Devesh to save a login in the Hermes web chat or with `hermes vault add`.
  - SMS codes: ask Devesh to take over.
  - Never enter payment details.
- **Never given to Zoro:** your personal Google password or send access to your mail, your personal GitHub token or SSH keys, the DigitalOcean token, the Cloudflare global key, or any payment method.
**Test expectation:** none; this is account setup and documentation.
**Verification:**
- The token can deploy Pages and is refused on a DNS edit.
- The GitHub token can't see a repo outside its list.
- The README inventory lists every credential and where to revoke it.

---

## Scope Boundaries

### Deferred to Follow-Up Work
- **Streaming STT** with OpenAI live transcription, which would save about 0.8–1.2 s. Revisit after U5–U8 are measured.
- **A fast-lane regex for "is my research done" / "cancel the research".** Revisit if the Hermes path feels slow; it would read the same `jobs.json` as U4.
- **Unpublishing pages and an expiry sweep.** Removing a page fully means deleting its old Pages deployments through the API, not just the folder.
- **A model-blind "create login" in the built-in vault.** This would mean a moggr tool that generates a password and stores it with `hermes vault add`. Only worth it if Google sign-in turns out to be unavailable too often.
- **Fixing the deck's CSRF exposure** (Lax cookie plus no Origin check). Not reachable once pages live on `pages.dev`. Worth doing on its own later.
- **Email (AgentMail) and calendar access, morning briefings, monitoring, and proactive nudges.**

### Outside scope
- Realtime speech-to-speech models.
- A new wake phrase. "Hey Zoro" stays unless U2's numbers say otherwise; "Hey Jarvis" has a ready openWakeWord model.
- Porcupine, which has had no free tier since 2026-06-30.
- 1Password or Bitwarden.
- Payments.

---

## Risks & Dependencies

- **Haiku may not follow the research rule every time.** It could call `delegate_task` or skip `enabled_toolsets`. Mitigation: the exact rule text plus the cron platform default toolset. The acceptance trial in U3 runs several phrasings.
- **The `jobs.json` format is Hermes-internal.** An upgrade can change the fields. The watcher fails quietly, with a log line, and the Telegram delivery itself is unaffected.
- **Wake tuning is trade-off territory.** A stricter threshold reduces false wakes but adds misses. U2's two numbers guard both directions.
- **Pages are public-unlisted.** A link that leaks is readable. Cloudflare keeps per-deployment URLs, so a page you delete is still reachable until those deployments are deleted.
- **Installing Node and wrangler** adds a runtime to the droplet. Its memory use is small and short-lived, only during a deploy.
- **The fp32 model makes the APK a few MB larger,** with a slightly higher decode cost. The gate already keeps the model idle in silence.

---

## Open Questions

### Deferred to implementation
- Does Hermes accept `platform_toolsets.cron`? If not, the per-job `enabled_toolsets` is the only control. Check `toolsets.py` and `config_defaults.py` and use whichever works.
- What do `last_delivery_unverified` and `last_delivery_error` mean exactly for a retired one-shot? Confirm from the first U3 trial's record before finalizing U4's rule.
- Does sherpa-onnx 2.0.1's Kotlin `createStream(keywords)` accept a full keyword line with boost and threshold? If not, the override writes a keywords file in the app cache and rebuilds the spotter.
- How long does a `wrangler pages deploy` of a small folder take from the droplet? This sets U6's wait.

---

## Sources & Research

- Session research reports (scratchpad): `research-opus.md` (Opus 5.5) and `research-gpt.md` (GPT 6.1 Sol).
- Hermes source on the droplet (read-only):
  - `tools/cronjob_tools.py`: `_try_dispatch_background_run`, which falls back to inline without async delivery;
  - `cron/jobs.py`: `parse_schedule`, where "in 30m" runs once and "30m" repeats;
  - `tools/send_message_tool.py` (no model-facing send);
  - `tools/wake_word_engines.py` (fp32 files, threshold 0.25);
  - `website/docs/user-guide/features/credential-vault.md` (built-in vault; the masked prompt is unavailable in cron and API sessions);
  - `toolsets.py` (`hermes-cron` = the full CLI tools).
- Repo:
  - `android/app/src/main/java/dev/moggr/launcher/WakeWordService.kt`, `android/fetch-wake-word.sh`, `android/app/src/main/assets/kws/keywords.txt`;
  - `server/moggr/app.py` (`voice_events`, `synth_early`, cookie `samesite="lax"`), `server/moggr/mcp_tools.py` (`notify_deck`);
  - `deploy/hermes/config.yaml.example`, `docs/plans/2026-11-11-002-feat-alexa-responsive-voice-plan.md` (U5, U7).
- Web:
  - sherpa-onnx keyword spotting: https://k2-fsa.github.io/sherpa/onnx/kws/index.html
  - Cloudflare Pages direct upload: https://developers.cloudflare.com/pages/get-started/direct-upload/
  - GitHub machine accounts: https://docs.github.com/en/site-policy/github-terms/github-terms-of-service
  - Public Suffix List (`pages.dev`): https://publicsuffix.org/list/
