---
title: "feat: Zoro searches its past research reports"
type: feat
status: completed
date: 2026-11-14
---

# feat: Zoro searches its past research reports

## Summary

Give Zoro a read-only `search_reports` tool on the moggr MCP server. It searches the research reports Hermes already saves after each research job. Add one instruction so Zoro uses it when Devesh asks about earlier research. Then remove the benchmark setup from the droplet.

---

## Problem Frame

Research reports go to Telegram, and Zoro can't recall them later. On 2026-11-14 a benchmark compared four memory setups for Zoro: 25 questions about 16 reports, live model Claude Haiku 5.5, graded blind by GPT-6.1 Sol.

| Setup | Score | Median reply time |
|---|---|---|
| Plain Hermes (today) | 13/50 | 3.4 s |
| Hermes session search | 40/50 | 5.9 s |
| A reports folder Hermes searches | 48/50 | 7.0 s |
| GBrain, keyword-only | 40/50 | 7.1 s |

The folder approach won. GBrain's keyword search often returned nothing for natural questions. The folder setup in the benchmark used Hermes's `file` toolset, which can also write files. Live Zoro should get the same behaviour through a narrow read-only tool instead.

---

## Requirements

- R1. Zoro can answer questions about past research from the saved reports, including reworded questions and questions that need two reports.
- R2. When nothing matches, Zoro says it has no past research on that topic. It must not invent an answer.
- R3. The tool is read-only. Only research reports are searchable: jobs named `research: …`, not reminders or other jobs.
- R4. Ordinary voice turns are not slowed. Zoro calls the tool only for questions about past research.
- R5. The benchmark leftovers on the droplet are removed, and live Zoro is left as it was before the benchmark except for this feature.

---

## Key Technical Decisions

- **Read Hermes's existing cron output; add no new storage.** Each run writes `cron/output/<job_id>/<timestamp>.md` with a `# Cron Job: <name>` header, a `**Run Time:**` line and a `## Response` section. The server already reads `MOGGR_HERMES_HOME` for the research watcher (`server/moggr/jobs.py`), so it reuses that root and the same `research:` prefix.
- **One tool returns whole matching reports.** The tool returns the top matches' full text (report sections are about 2–6 KB), so a single round trip answers the question. The benchmark's folder setup needed a search step and then a read step.
- **Score on any query word, not all of them.** Rank reports by how many query words they contain, weighting rarer words more. GBrain failed because multi-word queries returned nothing. When nothing matches, return the list of report titles so Zoro can pick one or retry with other words. This covers paraphrases like "pollution filter machine" for the air-purifier report.
- **Read the files on every call; no index.** There are only a handful of reports, so reading each one per call is cheap. `ponytail:` add an index once there are hundreds of reports.
- **Add the instruction to `SOUL-research.md`.** That file is where live research behaviour is defined, and it is applied to the droplet `SOUL.md` the same way as before.

---

## Implementation Units

### U1. Report reader and search

**Goal:** Load research reports from the Hermes cron output and rank them against a query.

**Requirements:** R1, R2, R3

**Dependencies:** None

**Files:**
- Create: `server/moggr/reports.py`
- Test: `server/tests/test_reports.py`

**Approach:**
- Scan `<hermes_home>/cron/output/*/*.md`. Keep a file only when its header job name starts with the `research:` prefix (reuse `jobs.PREFIX`). Take the topic from the name, the date from `**Run Time:**`, and the body from `## Response` onward. Skip a file that is unreadable or missing these parts.
- Search: lowercase the query, split it into words, drop very short words and stopwords, and score each report by the sum of matched words weighted by rarity across reports. Also count matches in the topic. Return the top few with score > 0, newest first on ties, each body capped in length. When nothing scores, return `matches: []` plus every report's topic and date, newest first, capped.
- Sync file reads are fine at this size.

**Patterns to follow:** `server/moggr/jobs.py` (prefix handling, tolerant parsing); `server/tests/test_jobs.py` (tmp_path fixtures).

**Test scenarios:**
- Happy path: two research reports and one reminder job in tmp_path. A query naming one report's product returns that report first, with its topic, date and response text. The reminder never appears.
- Partial words: a query where only some words appear ("free website host no bandwidth cap" against a Cloudflare Pages report containing "bandwidth") still returns the report.
- Two reports: a query naming terms from both returns both.
- No match: an unrelated query ("electric scooters") returns no matches and lists all report topics.
- Edge: a missing output folder, an empty folder, or a file with no `## Response` section gives empty results without crashing.
- Edge: a very long report is cut to the cap.

**Verification:** Searches over realistic files return the right report and never include non-research jobs.

---

### U2. `search_reports` MCP tool and wiring

**Goal:** Expose the search to Hermes as `mcp_moggr_search_reports`.

**Requirements:** R1, R2, R3, R4

**Dependencies:** U1

**Files:**
- Modify: `server/moggr/mcp_tools.py`
- Modify: `server/moggr/app.py`
- Test: `server/tests/test_reports.py`

**Approach:** `build(..., reports=None)` gains a `search_reports(query)` tool. Its description tells the model to use it for questions about earlier research and to say there's no past research when matches are empty. Without a reports root, the tool says it isn't set up. `app.py` passes the reports root when `MOGGR_HERMES_HOME` is set, next to the existing watcher.

**Patterns to follow:** the `publish_page` tool's optional dependency and "isn't set up" message; `test_publish_page_tool_without_setup_says_so`.

**Test scenarios:**
- The tool built without a reports root answers that it isn't set up.
- The tool built over a tmp_path with one research report returns that report's topic and text for a matching query.

**Verification:** The tool appears in the MCP tool list and answers from real files.

---

### U3. Instruction, deploy and live check

**Goal:** Zoro uses the tool for past-research questions on the live desk.

**Requirements:** R1, R2, R4

**Dependencies:** U2

**Files:**
- Modify: `deploy/hermes/SOUL-research.md`
- Modify: `deploy/README.md`

**Approach:** Add one sentence to the research rule: when Devesh asks what earlier research found, call `search_reports` first and answer from it. If it finds nothing, say there's no past research on that and offer to research it now. Apply that sentence to the droplet `SOUL.md` after backing it up. Deploy the server and restart the gateway the usual way. Note the benchmark result and the tool in the README.

**Test expectation:** none -- the instruction change is behavioural; it is checked live below.

**Verification:** Through the live profile, "what did your research say about budget keyboards?" returns the Cosmic Byte, Kreo and AULA answer from the real report. An unrelated question says there's no past research.

---

### U4. Remove the benchmark setup

**Goal:** Return the droplet to its pre-benchmark state.

**Requirements:** R5

**Dependencies:** None (independent of U1–U3)

**Files:** none in the repo

**Approach:** Delete the `bench` Hermes profile, `/home/hermes/bench` (including the GBrain brain), the Bun install (which holds GBrain), `unzip`, and the scratch files in `/tmp`. Check that the live profile's config and `SOUL.md` didn't change, that `hermes profile list` shows only `default`, and that the gateway is running.

**Test expectation:** none -- infrastructure cleanup.

**Verification:** `hermes profile list` shows only `default`, there is no `gbrain` or `bun` on the hermes user's PATH, and `/health` answers.

---

## Scope Boundaries

- No GBrain, embeddings or meaning-based search. Revisit if the reports grow to hundreds or keyword misses show up in real use.
- Reminders, chats and Hermes's built-in memory are not searchable through this tool.
- No changes to the deck UI.

---

## Risks & Dependencies

| Risk | Mitigation |
|---|---|
| Hermes changes its cron output format | Tolerant parsing; files that don't parse are skipped, never fatal |
| Returning full reports increases tokens per memory question | At most 3 reports, each capped; only paid on past-research questions |
| moggr-server can't read `cron/output` | It already reads `cron/jobs.json` under the same home as the same user; checked live in U3 |
