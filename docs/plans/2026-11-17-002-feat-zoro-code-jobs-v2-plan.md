---
title: "feat: Zoro's code jobs v2 — no questions, parallel runs, retries, live view, GitHub and Vercel"
type: feat
status: completed
date: 2026-11-17
origin: docs/plans/2026-11-17-001-feat-location-and-claude-code-delegation-plan.md
---

# feat: Zoro's code jobs v2

## Summary

This plan builds on the code-delegation work in the origin plan, which is built on `feat/location-claude-code` but not deployed yet.
- Claude Code stops asking questions and picks the recommended option.
- Up to three projects run at once.
- A run that hits the usage limit resumes on its own after the reset.
- An unanswered question gets one reminder.
- Devesh can see what a run is doing.
- Zoro gets its own GitHub and Vercel accounts and logs Claude Code's CLIs in to them.

---

## Problem Frame

The origin plan covers the basic path: a code task is queued, Claude Code runs headless as `coder`, and moggr deploys and reports. Five gaps remain before it goes on the phone:
- Claude Code can still raise interactive questions. The headless run's instructions ask it not to, but nothing enforces that.
- `deploy/coder/run.py` runs one job at a time.
- A usage-limit failure just reports and stops.
- A question that waits while Devesh is away is never mentioned again.
- `code_status` says "running" with no detail.
- `coder` has no GitHub or Vercel login, so Claude Code can neither keep code in a repo nor deploy anything that needs a server.

Zoro's browser runs on the Hermes Bot Desktop, signed in to its own Google account. It already signs up to sites with "Continue with Google" (`deploy/hermes/SOUL-browser.md`), and it is reachable on Telegram only. Captchas and SMS codes already go to Devesh through the live view (`deploy/README.md`, "Zoro's own browser").

---

## Requirements

**Questions**
- R1. Headless runs cannot ask questions or enter plan mode. Claude Code takes the recommended option for small choices and lists it.
- R2. A run stops for Devesh only for an account, money, a password or key, or content it cannot invent.
- R3. Devesh's own SSH sessions as `coder` follow the same rule in writing, but are not hard-blocked from asking.

**Pings and retries**
- R4. Done, needs you and failed go to Telegram every time. The deck speaks them only when Devesh is present and outside quiet hours.
- R5. An unanswered question gets exactly one reminder, two hours later, never between 3 and 9 am.
- R6. A run stopped by the usage limit resumes on its own after the reset, at most twice. Devesh hears once when it pauses and again if it finally fails.
- R7. Other failures are reported and never retried on their own.

**Parallel runs**
- R8. Up to three projects run at the same time. A fourth waits for a free slot.
- R9. One project never has two runs at once.

**Visibility**
- R10. `code_status` gives a running job's latest step, such as "editing index.html" or "running npm install", and how long it has run.
- R11. Over SSH, Devesh can follow a running job's live log. Once it has stopped, he can continue its session by hand.

**Accounts**
- R12. On request (over Telegram), Zoro signs up for its own GitHub and Vercel accounts with "Continue with Google". Captchas and SMS codes are handed to Devesh.
- R13. Zoro logs `coder`'s `gh` and `vercel` CLIs in with their one-time device codes. No long-lived token passes through Zoro's chat or memory.
- R14. With GitHub connected, every project is a private repo, pushed after each run.
- R15. With Vercel connected, Claude Code may deploy a project that needs a server to Vercel. A static site still goes to Cloudflare Pages through moggr.
- R16. Clicks on github.com and vercel.com ask Devesh first, like the other signed-in sites.

---

## Key Technical Decisions

- **The tools are hard-blocked in the run.** The runner adds `--disallowedTools AskUserQuestion EnterPlanMode ExitPlanMode`. A prompt-only rule is what failed before.
- **A soft rule for interactive sessions.** A user-level `~/.claude/CLAUDE.md` for `coder` carries the "take the recommended option" rule, git and repo habits, and the Pages-or-Vercel choice. Devesh's own sessions keep the ability to ask, because he is there to answer.
- **One runner process with a thread pool of three**, not a systemd template unit per job. The path unit cannot pass a job name to a template, and a pool keeps scheduling in one place. A job whose project already has a run in flight stays queued, so concurrency follows from the per-project rule. All three share one subscription limit, which is why the cap is small.
- **A live JSON log; the final result is its last line.** Runs use `--output-format stream-json --verbose`, appended to the job's `log.jsonl` as it happens. moggr reads the last tool use or text line from it for the "latest step". Devesh follows the same file over SSH. A live attach to a headless run is not possible, so "take over" means continuing the session by hand once it stops.
- **The runner detects the limit; moggr schedules the retry.** The runner marks a usage-limit failure with `retry_at`. It reads the reset time from Claude's message when it can, and otherwise uses one hour. moggr's watcher already owns timing and the project index, so it moves the project to `paused`, queues a "continue where you left off" job on the same session at `retry_at`, and counts attempts.
- **Logins run on the `coder` side as a job type.** A job of kind `login` runs `gh auth login --web` or `vercel login`, reads the device URL and code from the command's output, and writes them to `login.json` while the command waits for approval. moggr's `code_login(service)` returns that URL and code to Zoro, who enters it in its own browser. A device code is single-use and expires in minutes, so it is safe to pass through chat. The resulting tokens stay in `coder`'s home.
- **moggr keeps owning the Pages deploy.** The Cloudflare token still never reaches `coder`. A Vercel deploy is Claude Code's own action, because `vercel` holds Zoro's Vercel login under `coder`. The result schema gains an optional `url` for it, and moggr checks that URL is live before reporting it.
- **Quiet hours are computed on the server for the reminder**, using the same 3–9 am window as the deck's `isQuiet`, in `Asia/Kolkata` like `meeting_soon`. This is a `ponytail:` limit: switch to the location's timezone when server-side timezones follow the current place.

---

## High-Level Technical Design

Project lifecycle in moggr's index:

```mermaid
stateDiagram-v2
  [*] --> queued: code_task
  queued --> running: runner wrote started
  running --> live: done + deployed (Pages or Vercel url)
  running --> done: done, nothing to deploy
  running --> needs_you: needs_decision
  running --> paused: usage limit (attempts < 2)
  running --> failed: other failure / limit after 2 retries
  paused --> queued: retry_at reached (same session)
  needs_you --> needs_you: 2 h unanswered, once, outside 3-9 am (reminder)
  needs_you --> queued: Devesh answers (code_task)
  live --> queued: follow-up
  done --> queued: follow-up
  failed --> queued: Devesh asks again
```

Account connection (once per service):

```mermaid
sequenceDiagram
  participant D as Devesh (Telegram)
  participant Z as Zoro (Hermes + browser)
  participant M as moggr
  participant R as runner (coder)
  D->>Z: "set up GitHub for Claude Code"
  Z->>Z: github.com sign up, Continue with Google (gate asks Devesh)
  Z-->>D: captcha / SMS? "please take over the screen"
  Z->>M: code_login("github")
  M->>R: login job
  R->>R: gh auth login --web (waits)
  R-->>M: login.json {url, code}
  M-->>Z: "open github.com/login/device, enter ABCD-1234"
  Z->>Z: enters code, authorizes (gate asks Devesh)
  R->>R: gh auth setup-git, result ok
  M-->>D: Telegram "GitHub is connected for Claude Code"
```

---

## Implementation Units

### U1. No-questions policy for Claude Code

- **Goal:** Headless runs cannot ask questions, and `coder`'s standing rules say to take the recommended option and keep repos tidy.
- **Requirements:** R1, R2, R3, R14, R15
- **Dependencies:** none
- **Files:** `deploy/coder/run.py`, `deploy/coder/CLAUDE.md`, `deploy/coder/test_run.py`
- **Approach:**
  - The runner's command always includes the three disallowed tools.
  - The run preamble shrinks to the task framing, because the standing rules move to `CLAUDE.md`.
  - `deploy/coder/CLAUDE.md` is installed as `coder`'s `~/.claude/CLAUDE.md`. It says:
    - When a choice has a recommended or obvious option, take it and list it. Never ask about style, libraries, structure or naming.
    - Stop only for an account, money, a password or key, or content you can't invent.
    - Every project is a git repo. When `gh` is logged in, create a private GitHub repo named after the folder on the first run and push after each run.
    - A static site goes in `./publish` for Zoro to deploy. Use `vercel deploy --prod --yes` only when the project needs a server, and only when `vercel` is logged in. Report its URL.
    - Never deploy to Cloudflare yourself.
- **Patterns to follow:** the current `PREAMBLE` and `argv` in `deploy/coder/run.py`.
- **Test scenarios:**
  - The built command always contains `--disallowedTools` followed by `AskUserQuestion`, `EnterPlanMode` and `ExitPlanMode`, alongside the pinned model and effort.
  - The schema accepts an optional `url`. A `done` result with `url` and no `publish_dir` passes the URL through.
  - A `url` that is not `https://` is dropped from the result, and the result stays `done`.
- **Verification:** a real run asked to "build a todo app, your choice of stack" finishes with its choices listed and no `needs_decision`.

### U2. Parallel runs, live log, limit detection

- **Goal:** The runner runs up to three projects at once, writes a live log, and marks usage-limit failures for retry.
- **Requirements:** R6, R8, R9, R10, R11
- **Dependencies:** U1
- **Files:** `deploy/coder/run.py`, `deploy/coder/test_run.py`
- **Approach:**
  - `main` keeps a pool of three workers. Each pass, it starts the oldest pending jobs whose slug has no job in flight, up to the free slots. It then waits for any job to finish and scans again. It exits when nothing is pending or running.
  - Each run streams its output line by line into `log.jsonl`. The result is parsed from the last line whose type is `result`.
  - A limit failure adds `retry_at` as epoch seconds. It comes from a reset timestamp in the message, or a reset clock time read as the next occurrence in `Asia/Kolkata`, or else now plus one hour.
- **Patterns to follow:** `pending`, `run_one` and `run_claude` in `deploy/coder/run.py`, keeping the process-group kill on timeout.
- **Test scenarios:**
  - Five pending jobs on five slugs start three at once; the fourth starts only after one finishes.
  - Two pending jobs on the same slug never run together. The second waits even when slots are free.
  - A fake streamed run writes several lines to `log.jsonl` before it finishes. The result comes from the final `result` line.
  - A stream with no `result` line fails with "finished without a result", and the log is kept.
  - A limit message with an epoch reset gives `retry_at` equal to that epoch.
  - A limit message saying "resets 7pm" at 18:00 gives 19:00 that day. At 20:00 it gives 19:00 the next day.
  - A limit message with no time gives now plus 3600.
  - A non-limit failure has no `retry_at`.
- **Verification:** three hello-page jobs queued together finish in about the time of one. Their `log.jsonl` files grow while they run.

### U3. moggr: retries, one reminder, latest step

- **Goal:** The watcher resumes paused projects, reminds once about unanswered questions, and reports what a run is doing.
- **Requirements:** R4, R5, R6, R7, R10
- **Dependencies:** U2
- **Files:** `server/moggr/code.py`, `server/tests/test_code.py`
- **Approach:**
  - A failed result with `retry_at`, on a project with fewer than two limit retries, moves it to `paused`. Devesh gets one message: "<title> paused at your Claude limit; I'll pick it up at <time>". When `retry_at` passes, the watcher queues a job on the same session with the instruction "Continue where you left off; the last run stopped at the usage limit."
  - The third limit failure in a row is reported as failed.
  - `needs_you` records `asked_at`. One reminder goes out once two hours have passed and the time is outside 3–9 am. It is sent on Telegram plus a present-only notice and marked `reminded`.
  - `status` adds the latest step and minutes running for `running` projects, read from the tail of `log.jsonl`.
  - A `done` result with a `url` from Vercel is checked for a 200 response, then reported as `live`.
- **Patterns to follow:** the existing `check` and `_finish` in `server/moggr/code.py`; the live check in `server/moggr/pages.py`.
- **Test scenarios:**
  - A limit result with `retry_at` in the future gives state `paused` and one Telegram message naming the time. A check before `retry_at` queues nothing; a check after it queues one job with the same session.
  - The third limit failure in a row gives `failed` and no new job.
  - A non-limit failure gives `failed`, and no job is ever queued again on its own.
  - A question asked at 10:00 gets no reminder at 11:59 and one at 12:01. A later check sends none.
  - A question asked at 01:30 gets no reminder at 03:30 and one at 09:00.
  - Answering a question (`code_task`) clears `asked_at` and `reminded`.
  - A running job whose log ends with an `Edit` of `index.html` gives status "Hello: running (4 min) — editing index.html".
  - A `done` result with a dead Vercel URL is reported as failed with "the site didn't come up".
  - A paused project survives a restart and still resumes at `retry_at`.
- **Verification:** with the limit faked in a job result, Telegram gets the paused message and the project resumes on its own after `retry_at`.

### U4. GitHub and Vercel for Claude Code

- **Goal:** Zoro creates its own accounts and connects `coder`'s CLIs to them with device codes.
- **Requirements:** R12, R13, R16
- **Dependencies:** U2 (job kinds), U3
- **Files:** `deploy/coder/run.py`, `deploy/coder/test_run.py`, `server/moggr/code.py`, `server/moggr/mcp_tools.py`, `server/tests/test_code.py`, `deploy/hermes/hooks/approve_outward.py`, `deploy/hermes/hooks/test_approve_outward.py`, `deploy/hermes/SOUL-code.md`
- **Approach:**
  - Login job type on the runner side:
    - A job with `kind: login` and `service: github|vercel` runs the matching login command with a 15-minute limit.
    - It scans the output for the device URL and code and writes `login.json` as soon as both appear.
    - After success it writes a result: for GitHub, after `gh auth setup-git`, with the account name from `gh api user`. A failure or timeout gives `failed`.
    - A login job doesn't take a project slot.
  - `code_login(service)` in moggr:
    - It queues the login job and waits up to 30 s for `login.json`, then returns "open <url> and enter <code>".
    - The watcher reports "GitHub is connected for Claude Code (account <name>)" or the failure on Telegram.
    - A second `code_login` for the same service while one is pending returns the same code.
  - `approve_outward.py` gains `github.com` and `vercel.com` in `SIGNED_IN`.
  - `SOUL-code.md` gains the account steps:
    1. Sign up with "Continue with Google", using Zoro's own Google account. Accept a verification email in Gmail.
    2. On a captcha or SMS code, ask Devesh to take over the screen.
    3. Then call `code_login` and enter the code it returns in the browser.
    4. Never type a password and never ask Devesh for a token.
- **Patterns to follow:** `deploy/hermes/SOUL-browser.md` for the takeover and password rules; `SIGNED_IN` in `deploy/hermes/hooks/approve_outward.py`.
- **Test scenarios:**
  - A fake `gh` that prints the device-code lines and then waits leads to a `login.json` holding that URL and code before the process ends.
  - A fake `vercel login` output with a device URL holding the code in its query string is parsed to the same `{url, code}` shape.
  - A login whose output never shows a code fails within its limit, and `code_login` answers "couldn't start the login".
  - `code_login("gitlab")` is refused. A second call while one is pending returns the same code without a new job.
  - A login job does not block three project jobs from running.
  - The gate asks before a click on github.com or vercel.com, and still lets reads through.
- **Verification:** in a Telegram chat, "set up GitHub for Claude Code" ends with `gh auth status` showing Zoro's account as `coder`. The next project creates a private repo.

### U5. Install and roll out

- **Goal:** Put the CLIs, the rule file and the new code on the droplet in a safe order.
- **Requirements:** R3, R11, R12, R13
- **Dependencies:** U1–U4, plus the origin plan's deploy
- **Files:** `deploy/README.md`
- **Approach:**
  - Install `gh` from GitHub's apt repo and `vercel` with npm into `coder`'s `~/.local`.
  - Install `deploy/coder/CLAUDE.md` into `coder`'s `~/.claude`.
  - Update `/opt/zoro/run.py`.
  - Deploy the changed moggr files only, restart `moggr-server` then `hermes gateway`, and append the new `SOUL-code.md` lines with a backup.
  - Install the updated gate at `/usr/local/lib/moggr/approve_outward.py`.
  - The README section from the origin plan gains: how to follow a live job log, how to continue a stopped session by hand, and how to re-run a login.
- **Test expectation:** none for this unit, since it is rollout and documentation. U1–U4 carry the behaviour.
- **Verification:** `gh --version` and `vercel --version` work as `coder`. A live job's log can be followed over SSH. The gate lists github.com and vercel.com.

---

## Scope Boundaries

- No paid plans, custom domains or GitHub organisations.
- No access to other people's repos.
- No live attach to a running headless session.
- No retry for failures other than the usage limit.
- No reminders beyond the one.

### Deferred to Follow-Up Work

- Moving the reminder's quiet hours to the timezone of where Devesh is.
- Letting Claude Code work on the moggr repo itself (still deferred from the origin plan).

---

## Risks & Dependencies

| Risk | Mitigation |
|---|---|
| Three runs at once drain the shared subscription limit faster | Cap of 3; limit pauses resume on their own; each pause is reported once |
| GitHub flags a new account created from a datacenter IP, or asks for phone verification | Captcha and SMS go to Devesh in the live view; the GitHub part waits until the account is usable |
| `gh` or `vercel` change their device-login output | Parsing lives in one tested function per service; a run that finds no code fails clearly instead of hanging |
| Claude Code pushes something private to a repo | Repos are private by default, `coder` holds no Hermes secrets, and `CLAUDE.md` forbids writing keys into files |
| A blocked question tool still leaves Claude unsure | It ends with `needs_decision` only for the four allowed reasons; everything else is a listed choice |
| Device code typed by Zoro on a page that isn't GitHub or Vercel | Zoro takes the URL from moggr, not from a web page, and the gate asks Devesh before the click on github.com or vercel.com |
