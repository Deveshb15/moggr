---
title: "feat: The desk voice hands real work to background Hermes tasks; music resumes after Zoro"
type: feat
status: completed
date: 2026-11-17
---

# feat: The desk voice hands real work to background Hermes tasks

## Summary

The desk voice keeps answering quick things itself. Anything that needs real work becomes a background Hermes task with the full toolset, including the browser: research, account signups, errands, anything slow. Zoro says "On it. I'll get back to you when I have something." When the task ends, Telegram gets the result, and the deck speaks a one-line summary if Devesh is at the desk. A task that reaches a step only Devesh can approve stops and hands over to the Telegram chat, where Zoro continues and can ask him. Research moves onto the same path. Music that stopped during a conversation plays again when the conversation ends.

---

## Problem Frame

- **The voice gave up on GitHub.** On 2026-11-17, "set up a GitHub account, log in with Gmail" by voice got "I can't reach my browser from here" and nothing else.
  - The desk voice runs Hermes on its `api_server` platform, deliberately without the browser so voice turns stay fast (`deploy/hermes/config.yaml.example`).
  - Only research knows to go to the background (`deploy/hermes/SOUL-research.md`), and only code goes to `code_task`.
- **Background jobs can't ask for approval.** Hermes cron jobs, which research already uses, can use the browser. But they deny any tool call that needs approval: Hermes' `approvals.cron_mode` is deny, because "cron jobs run without a user present to approve it". Zoro's own gate (`deploy/hermes/hooks/approve_outward.py`) asks before clicks on signed-in sites, including google.com. So a background signup would be refused at the "Continue with Google" step.
- **Only Telegram can ask.** The Telegram conversation is interactive, so approvals and screen takeover work there.
- **Music:** "Hey Zoro" lowers or stops Mac music. The volume came back, but stopped music did not start again.

---

## Requirements

**Deciding**
- R1. Zoro answers these inline, as today: music, timers, focus, notes, weather and AQI, the time, battery, scores, opening apps, and short facts it can give in one or two sentences.
- R2. These become a background task: research or comparisons, anything that uses a website or the browser (signups, logins, forms, checking an account), multi-step errands, and anything likely to take more than about 20 seconds. Code still goes to `code_task`.
- R3. Zoro acknowledges a task only after it exists, with exactly "On it. I'll get back to you when I have something." If it couldn't start one, it says "I couldn't start that."

**Running and reporting**
- R4. A task runs with web, browser, delegation and memory, and moggr's tools. Its result goes to Devesh's Telegram, with a failure sent there too.
- R5. When a task finishes, the deck speaks a one-line summary while Devesh is present and outside 3–9 am. Otherwise it only shows on screen. Telegram has the full text.
- R6. A task that hits an approval, a captcha, an SMS code or a password stops. Its result starts with "Needs you:" and says what is needed, and the deck notice says "<task> needs you".
- R7. When Devesh answers that on Telegram ("go on", "continue"), Zoro there finds the task's report and carries on in that chat, where approvals work.

**Control**
- R8. "How's that going?" and "what are you working on?" list running and recent tasks in one sentence each. "Cancel that" or "cancel the <name> task" cancels it.
- R9. Research uses this same path. Earlier research reports stay searchable.

**Music**
- R10. If music was playing when a conversation started, stopped during it, and Devesh didn't ask for a pause or stop, it plays again when the conversation ends.

---

## Key Technical Decisions

- **A Hermes one-shot cron job is the background task.** This is the research pattern: `cronjob_manage create`, `in 1m`, `repeat 1`, with Telegram as both delivery and failure delivery. It already brings durable runs, delivery confirmation, list and cancel, and the reports moggr already reads. A new job runner would duplicate all of that.
- **Approval steps are handed to Telegram, not auto-approved.** Turning on `approvals.cron_mode: approve` would wave through every gated action with nobody present. The task's prompt tells it to stop at a BLOCKED approval, a captcha or an SMS step, and to make its final response start with "Needs you:". The Telegram Zoro gets a rule to continue such a task when Devesh replies. This costs one handoff per signup, but keeps every outward click under his yes.
- **Hermes decides, using written rules.** The desk Hermes already receives every non-fast-lane turn (`server/moggr/router.py`). A sorting rule in its persona is cheaper than a new classifier. The fast lane and router keep handling the instant commands before Hermes sees them.
- **Tasks are named `task: <short name>`.** One prefix lets moggr's watcher, `search_reports`, status and cancel treat research and errands alike. Existing `research:` jobs keep working while they finish.
- **The spoken summary is the first line of the task's report**, trimmed to one sentence of at most 160 characters. Reports already start with a short summary (`SOUL-research.md` asks for a three-line summary). A "Needs you:" report is spoken as "<task> needs you."
- **Deck notices use `present_only`**, as code jobs do (`server/moggr/mcp_tools.py` `notify`, `deck/store.js` `shouldSpeak`).
- **Music resume tracks intent in `Spotify`** (`server/moggr/spotify.py`). `duck()` records whether music was playing. Any pause or toggle clears that flag. `unduck()` plays again only if the flag survived and the music is stopped. This is already implemented.

---

## High-Level Technical Design

```mermaid
sequenceDiagram
  participant D as Devesh (desk voice)
  participant H as Hermes (api_server, fast)
  participant C as Hermes cron task (full toolset)
  participant M as moggr watcher
  participant T as Telegram
  participant TZ as Zoro on Telegram (interactive)
  D->>H: "set up a GitHub account with my Gmail"
  H->>H: sorting rule: needs browser → task
  H->>C: cronjob_manage create "task: GitHub account" (in 1m, deliver telegram)
  H-->>D: "On it. I'll get back to you when I have something."
  C->>C: browser: github.com sign up, Continue with Google
  C-->>C: Google consent click → BLOCKED (needs approval)
  C->>T: report "Needs you: approve the Google sign-in. Reply here to continue."
  M->>M: jobs.json shows delivered
  M-->>D: deck "GitHub account needs you" (spoken if present)
  D->>TZ: "go on"
  TZ->>TZ: search_reports → continue in browser (gate asks yes/no)
  TZ->>T: "Done: GitHub account zoro-… created"
```

---

## Implementation Units

### U1. Music resumes after a conversation

- **Goal:** Music that stopped during a conversation plays again, unless Devesh asked for a pause.
- **Requirements:** R10
- **Dependencies:** none
- **Files:** `server/moggr/spotify.py`, `server/tests/test_spotify.py`
- **Approach:** as in the decision above. Already implemented on `master`'s working tree, not deployed.
- **Test scenarios:**
  - Playing at the start and paused by something else during the conversation: one play, and the volume is restored.
  - "Pause the music" during the conversation: stays paused.
  - Already paused when the conversation started: stays paused.
  - Existing duck and unduck tests still pass.
- **Verification:** with Mac music playing, say "Hey Zoro", pause Spotify by hand mid-turn, then let the conversation end. The music plays again.

### U2. Zoro's sorting and task rules

- **Goal:** Hermes answers quick asks inline and turns real work into a `task:` cron job, with fixed acks, status and cancel.
- **Requirements:** R1, R2, R3, R4, R6, R7, R8, R9
- **Dependencies:** none
- **Files:** `deploy/hermes/SOUL-tasks.md` (new; replaces the research paragraph of `deploy/hermes/SOUL-research.md`), `deploy/hermes/SOUL-research.md`, `deploy/hermes/SOUL-code.md`
- **Approach:**
  - **Sorting rule:** the inline list from R1, the task list from R2, code to `code_task`, and "when unsure and it would take more than a few seconds, make it a task".
  - **Task creation:**
    1. `cronjob_manage list` first; the same name still running gets "That's already running."
    2. Create it with name `task: <a few words>`, `in 1m`, `repeat 1`, Telegram as both delivery and failure delivery, and `enabled_toolsets` of web, browser, delegation and memory, plus moggr's MCP tools.
    3. Give it a self-contained prompt: the goal, everything Devesh said, "cite sources for research", "stop after about 15 minutes and report what you have", and "your final response is the report: one summary line first".
    4. Add the handoff rule: on a BLOCKED approval, captcha, SMS code or password, stop. The final response starts with "Needs you:", says exactly what is needed, and ends with "Reply on Telegram to continue."
  - **Acks:** exactly "On it. I'll get back to you when I have something." after a successful create, otherwise "I couldn't start that."
  - **Status and cancel:** the research rules, applied to `task:` and `research:` jobs.
  - **Telegram continuation:** when Devesh replies to a "Needs you" report, find it with `search_reports`, then continue the steps in this chat, where the gate can ask him.
  - The page-privacy and account rules stay as they are. The research paragraph is replaced so there is one path.
- **Patterns to follow:** `deploy/hermes/SOUL-research.md` (wording, exact phrases, job fields); `deploy/hermes/SOUL-browser.md` (takeover and passwords).
- **Test expectation:** none in code, since these are persona rules. U4 checks the behaviour end to end.
- **Verification:**
  - "Set up a GitHub account with my Gmail" by voice creates `task: GitHub account` and speaks the ack.
  - "What's the weather?" is answered inline.
  - "Research the best split keyboards" creates a `task:` job.

### U3. moggr reports tasks: summary, needs-you, search

- **Goal:** The deck speaks a task's one-line summary or "needs you", and past task reports stay searchable.
- **Requirements:** R5, R6, R9
- **Dependencies:** none
- **Files:** `server/moggr/jobs.py`, `server/moggr/app.py`, `server/moggr/reports.py`, `server/tests/test_jobs.py`, `server/tests/test_reports.py`, `server/tests/test_voice.py`
- **Approach:**
  - `jobs.changes` accepts the `task:` and `research:` prefixes. For a delivered run, it reads that run's report (`cron/output/<job id>/<run>.md`, the `## Response` section `reports.py` already parses). It returns the first non-empty line, with Markdown stripped, as one sentence of at most 160 characters.
  - `research_notice` becomes a task notice. A delivered report gives title = task name and body = the summary, unless the report starts with "Needs you:": then the title is "<name> needs you" and the body is what's needed. A failed run gives "<name> failed. Details are on Telegram." All use `present_only`.
  - `search_reports` includes `task:` jobs.
  - The new ack phrase joins the warmed `ACKS` in `server/moggr/app.py`.
- **Patterns to follow:** `jobs.changes` / `jobs.watch`, `reports.search`, `mcp_tools.notify(present_only=True)`.
- **Test scenarios:**
  - A delivered `task: GitHub account` run whose report starts "Created the account zoro-bot." gives a notice titled "GitHub account" with that body, `present_only` true.
  - A report starting "Needs you: approve the Google sign-in." gives "GitHub account needs you" / "Approve the Google sign-in."
  - A failed or undelivered run gives the failure notice.
  - A run still awaiting delivery confirmation gives nothing yet. It is announced once confirmed and never twice.
  - A `research:` job still produces its notice.
  - A report with a 400-character first paragraph is cut to one sentence of at most 160 characters. A report whose first line is a Markdown heading uses the next text line.
  - A missing report file still announces the task, with "Details are on Telegram."
  - `search_reports` finds a `task:` report by a word in it.
  - `Sentences` keeps "On it. I'll get back to you when I have something." as two pieces that are both warmed. Keep the phrase short enough that it stays whole if splitting differs.
- **Verification:** a finished task produces the spoken one-liner on the deck, and its Telegram message carries the full report.

### U4. Rollout and end-to-end check

- **Goal:** Ship U1–U3 and confirm the flows on the droplet.
- **Requirements:** R1–R10
- **Dependencies:** U1, U2, U3
- **Files:** `deploy/README.md`
- **Approach:**
  - Confirm the browser toolset's name and that a cron job may enable it (`hermes tools list`, `hermes cron doctor`).
  - Swap the research paragraph in `~/.hermes/SOUL.md` for `SOUL-tasks.md`, filling `TELEGRAM_OWNER`, with a backup `SOUL.md.bak-tasks`.
  - Deploy the changed moggr files. Restart `moggr-server`, then `hermes gateway`.
  - README: a "Voice tasks" section with the sorting rule, the handoff, and status and cancel.
- **Test expectation:** none for this unit, since it is rollout.
- **Verification:**
  - A real voice-path turn ("set up a GitHub account") creates the task and acks.
  - The task runs, stops at the Google step with "Needs you", Telegram has the report, and the deck spoke it.
  - "Go on" on Telegram continues and asks for approval.
  - "What's the weather?" is still inline and fast.

---

## Scope Boundaries

- No new job runner. No change to code jobs (`code_task`).
- No auto-approval in background tasks.
- No live progress for tasks beyond status.

### Deferred to Follow-Up Work

- Hermes' kanban board (blocked, unblocked and comments) as a richer needs-you loop, if the one-handoff model proves clunky.
- A classifier ahead of Hermes, if the sorting rule misroutes often.

---

## Risks & Dependencies

| Risk | Mitigation |
|---|---|
| Haiku misroutes: answers a real task inline, or makes a task of a quick question | Explicit lists in the sorting rule plus "when unsure, task"; quick commands never reach Hermes because the fast lane takes them first |
| The cron job's browser and the Telegram Zoro share one Chrome profile, and both could drive it at once | Tasks run one at a time (Hermes cron), and the handoff happens after the task has stopped |
| A "Needs you" report isn't found when Devesh says "go on" | The rule says to search reports for the latest "Needs you" task; Telegram also shows the report right above his reply |
| Toolset names differ from `browser` | U4 checks `hermes tools list` before the persona text is final |
