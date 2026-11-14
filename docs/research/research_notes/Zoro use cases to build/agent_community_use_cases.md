# What people actually build and use with self-hosted personal AI agents (Hermes Agent, OpenClaw and similar), 2025-2026

Scope note: these sources are mostly self-reported anecdotes from Reddit, X, Discord, HN and blogs, plus vendor or SEO "N use cases" lists. None of them is a systematic survey. "Mention frequency" below is my own tally of the independent sources I read during this research. It is not a population statistic. Many OpenClaw "use case" listicles (Hostinger, Sphere, clawdhost, tldl) copy one another, so I leaned on primary threads and the two curated lists instead.

## What are the most popular Hermes Agent skills / Skills Hub entries and community showcases, and what do people use Hermes cron for?

### Takeaway
No official popularity ranking exists for Hermes skills. The best signal is the official "User Stories" page (well over 100 cited entries) and the 17 official "Automation Blueprints." Cron is the backbone of almost every personal use. The most common cron jobs are morning or daily briefings, digests (news, papers, HN, inbox), watchers that alert only on change (listings, seats, prices, uptime), and nightly "maintenance" jobs (memory consolidation, backups, skill audits). The established cost pattern is to let a script decide whether anything changed and wake the LLM only when it did.

### Cited Findings

**Skills Hub / marketplace size and popularity**
- The Hermes marketplace page listed 2,309 plugins (Official 21, Certified 13, Community 2,275). By category: Tools 1,112, Desktop 409, Automation 174, Models 141, Memory 127, General 119, Platform 92, Web 80, Voice 55. — [Hermes docs: skills/marketplace](https://hermes-agent.nousresearch.com/docs/skills)
- Official plugins visible there: Claude Subscription (model provider via the Claude Code CLI), Memory Wiki, Blender MCP, TouchDesigner MCP, Telegram Business, accent-picker, advanced-delegation. The memory plugins are the most-starred: mem0 (68.9k), hindsight (60.9k), openviking (42.2k). Personal-assistant entries visible: LetsFG (flights and hotels search and booking via a hosted MCP, 2.3k) and hermes-browser-extension / unbrowse (browser). — [Hermes docs: skills](https://hermes-agent.nousresearch.com/docs/skills)
- Earlier counts were 672 to 691 skills across 4 registries. A third-party guide claims 90,697 skills across 11 registries, which conflicts with the official numbers. — [fast.io](https://fast.io/resources/hermes-agent-skills-hub-marketplace/); [agent37](https://www.agent37.com/blog/hermes-skills-hub)
- By installs on skills.sh, the Hermes listing shows 194 skills and 21.3K total installs, led by "dogfood" (4.3K), then "yuanbao" and "humanizer." By GitHub stars on Hermes Atlas, obra/superpowers (~275K) leads. Both are third-party aggregators. — [skills.sh](https://www.skills.sh/nousresearch/hermes-agent); [Hermes Atlas top skills](https://hermesatlas.com/lists/top-skills)
- Skills install via `hermes skills browse/search/install`, are invoked as `/skill-name`, and can be attached to cron jobs (zero, one or several skills load before the cron prompt runs). — [Hermes cron docs](https://hermes-agent.nousresearch.com/docs/user-guide/features/cron); [userorbit tutorial](https://userorbit.com/blog/getting-started-with-hermes-agent)

**Official cron blueprints (17).** These are what Nous itself promotes. — [Automation Blueprints](https://hermes-agent.nousresearch.com/docs/guides/automation-blueprints)
- Daily 02:00 nightly backlog triage (`gh`) → Telegram, silent if nothing new.
- Webhook PR code review (`github-code-review` skill) → GitHub comment.
- Weekly docs-drift detection → Telegram.
- Daily 06:00 dependency security audit (CVSS ≥ 7) → Telegram.
- Deploy verification (CI webhook, `curl` health/version) → Telegram.
- Alert triage (alert payload, P1–P4) → Slack.
- Uptime monitor every 30 min (`~/.hermes/scripts/check-uptime.py`) → Telegram, only on failure.
- Daily 08:00 competitive repo scout (`competitive-pr-scout` skill).
- Weekly AI news digest (<600 words).
- Daily paper digest with Obsidian notes (`arxiv` + `obsidian` skills).
- Issue auto-labeling, CI failure analysis, cross-repo auto-port (webhooks).
- Stripe payment monitoring (webhook) → Slack.
- Daily 08:00 "Morning briefing" (crypto, S&P 500, tech/AI news, 3–4 bullets) → Telegram.
- Weekly security audit pipeline; weekly content-outline pipeline to `~/drafts/`.
- Nine of the blueprints use a `[SILENT]` pattern so nothing is sent when nothing was found.

**Personal cron and skill showcases from the official User Stories page** — [Hermes User Stories](https://hermes-agent.nousresearch.com/docs/user-stories)
- Daily apartment scout on a $175 OptiPlex: emails 1–3 filtered listings at 8:30am. A variant has Zillow/Trulia saved searches feed a dedicated Gmail, which a daily cron reads through the Himalaya CLI.
- IMAX seat watch: repeatedly checks a sold-out 70mm schedule and found two adjacent seats.
- Gym class booking: sends a numbered class list on Telegram, then schedules one-shot jobs for the moment booking opens.
- Recipe → Mealie cleanup → scaled ingredients → Kroger pickup cart via the Kroger API.
- Family budget WhatsApp bot: reads card-charge SMSs and categorises them against a budget.
- 2FA-blind email gatekeeper: a local filter keeps 2FA codes, password resets and bank alerts away from the agent.
- Nightly "Dreaming" job: a 3am cron reads all conversations and writes tomorrow's context. Same user runs 28 cron jobs and 30+ custom skills.
- Weekday 9am inbox summary → Slack (natural-language cron).
- Daily journal → Obsidian via a skill. An open-source model failed to trigger the skill.
- Tasks cross-checked across Obsidian, Apple Calendar and Signal, with cron reminders.
- Voice-first fitness coach: Telegram voice notes about training, soreness and nutrition. Learns patterns over time.
- Meal Manager plugin: suggests dinners from pantry inventory (60% availability, 40% recency).
- Apple Health sleep averages, Threads analytics, Gmail and Calendar OAuth (Substack write-up).
- Spotify workout playlists for morning rowing and treadmill sessions (Reddit).
- Band manager: setlist PDFs, Deezer practice playlists, a daily 4pm stargazing-weather check.
- Live2D desktop companion that speaks via TTS when tasks finish or crons fire.
- G2 smart-glasses voice front end; a hardware TTS/STT device in progress; a local voice stack (Whisper STT + Edge TTS).
- Voice-first Turkish market brief: market data, news and PNG cards delivered by Telegram cron.
- Dictated ideas → structured shared doc via a Telegram topic.
- Daily AI research brief delivered to Discord/Slack/Notion/email/Obsidian. A research stack "replacing Perplexity" uses 7 MCPs plus SearXNG.
- Daily three-task "boss" for a founder. 9am check-in that asks the top priority and updates memory. Morning/evening ADHD standups.
- Family WhatsApp assistant serving three people, with "magic proactive behaviors."
- Cross-session recall: remembered travel preferences when planning a new trip.
- Health integrations: iOS sensor pipeline (health and location), Whoop plugin, Health Connect webhook.
- Free media-deal skill (CheapCharts all-time-low prices). Home-lab NetBox nightly discovery. Nightly GitHub backup of config and DB. Skill-audit self-improvement cron.
- Cost pattern: `--script --no-agent` cron runs a script and delivers its output verbatim with zero tokens. A "two-tier email pipeline" has Python check for new mail and runs the LLM only when mail arrives.
- Developer showcases: PR review, Linear triage, a Telegram-driven "Greek PDF → reviewed PR," overnight build/audit agent pairs, and 12 parallel instances run by a Nous team member.
- The page's own summary: the most-cited themes are self-written skills, persistent memory, messaging-app access (Telegram, WhatsApp, Discord, iMessage), cron jobs, and cost reduction through cheaper or local models.

### Inferences
- The Hermes "killer apps" for individuals are not exotic. They are (1) scheduled briefings/digests, (2) change-watchers on things with no notification API (listings, seats, deals), (3) messaging-app capture (voice notes → log/journal/doc), and (4) memory that carries across sessions. Zoro already has the platform pieces for all four: cron, Telegram, Hermes memory, web search, and its own Chrome.
- The `[SILENT]` / `--no-agent` patterns are a direct fit for a Haiku-on-a-droplet budget. Watchers should be scripts that call the model only on a diff.
- Gym-class booking (one-shot job scheduled for the moment booking opens) and the IMAX seat watch transfer directly to India-specific targets such as Tatkal/IRCTC windows, BookMyShow seat releases and CoWIN-style slot openings. This is an inference: no source mentions Indian services.

### Gaps
- No official usage telemetry or install ranking for Hermes skills. All popularity numbers are third-party aggregators and conflict with each other.
- The marketplace page only showed a sample, so I could not see a full list of email, calendar, Spotify or home-automation skills or their install counts.
- I did not find Nous Research blog or X posts with usage statistics.

## What OpenClaw / similar-agent use cases went viral or are repeatedly praised?

### Takeaway
Across the curated list (awesome-openclaw-usecases, ~31.6k stars), several HN "Ask HN" threads and first-person write-ups, the repeatedly praised daily-use cases are: the morning briefing, digests (Reddit/HN/YouTube/newsletters), a top-3 to-do list, listing and price watchers, personal-site and server maintenance over chat, research for trips and purchases, and capture/second-brain. Team "agent in the group chat" setups (standups, blocker check-ins) get strong praise from the people running them. Heavy browser automation, booking, and anything with money gets consistent warnings.

### Cited Findings

**Curated list (hesamsheikh/awesome-openclaw-usecases, ~31.6k stars, 2.7k forks, 42 unique use cases)** — [GitHub](https://github.com/hesamsheikh/awesome-openclaw-usecases)
- Social and digests: Daily Reddit Digest, Daily YouTube Digest, X account analysis, multi-source tech news digest (109+ sources), X automation (TweetClaw).
- Productivity: Custom Morning Brief (texts news, tasks, drafts and suggested actions), Inbox De-clutter (newsletter digest), Personal CRM (contacts from email and calendar), Health & Symptom Tracker (food and symptom log with scheduled check-ins), Habit Tracker & Accountability Coach (Telegram/SMS check-ins, streaks), Second Brain (text anything, searchable dashboard), Family Calendar & Household Assistant (merged calendars into a morning brief, household inventory), Todoist sync, meeting notes → action items in Jira/Linear/Todoist, phone-call notifications, phone-based assistant (voice call/SMS), event-guest confirmation calls, multi-channel assistant, dynamic dashboard.
- Research: AI earnings tracker, personal knowledge base (RAG from URLs and tweets dropped in chat), pre-build idea validator (GitHub/HN/npm/PyPI/Product Hunt), arXiv reader, HF trending papers, semantic memory search, market research → MVP factory.
- Infra: n8n workflow orchestration (the agent calls n8n webhooks so it never holds credentials), self-healing home server (SSH plus cron).
- Finance: Polymarket paper-trading autopilot.
- The README warns that skills and dependencies "may have critical security vulnerabilities" and were not audited by the maintainer.

**HN "Ask HN: Share your productive usage of OpenClaw"** — [HN 47147183](https://news.ycombinator.com/item?id=47147183)
- Personal assistant on Telegram with its own email and a delegated calendar: vendor-evaluation docs, trip calendar summaries, weather alerts, daily top-3 to-do, filtered daily HN digest, hardware-listing alerts. Still in daily use (arjie).
- "Taught once, then cron" text automations such as price checks, at about $0.30/day for text and $0.60/day for browser tasks (brdd).
- Given SSH, it fixed a media server: OS update, boot fix via screenshots, found a drive with 1,300 bad sectors, copied 1.5 TB (jonahss).
- Chat interface over Sonarr/Radarr/Jellyfin for a household (jorisnoo). Daily Zillow/Redfin/Craigslist apartment scan (Areibman). NextDoor car-sale negotiation (nalinm). Phone calls for important events (complex setup). Five years of journal mined into SOUL.md. Recipes/shopping lists and running weather.
- Team agent in a group chat runs standups, EOD blocker check-ins, a morning summary of untracked work, customer-issue debugging and competitor monitoring. "The team says they'd miss it" (maebert).
- Costs reported: Opus team agent $1–2 on a light day and ~$110 on the heaviest; a marketing agent at ~$75/week on Opus.
- Skeptics: "Most folks are trying force openclaw on their workflow which would have been way cheaper and better without it" (witnessme); "could a simple python bot do this" (swah).

**HN "Ask HN: What are people doing with their OpenClaw set ups now?" (11 comments, later 2026)** — [HN 49871556](https://news.ycombinator.com/item?id=49871556)
- Indie-app operator: Search Console, analytics and Paddle connected; drafts blog posts each morning for review, scans Reddit/HN/X for threads where the app fits, sends twice-weekly analytics and a weekly strategy review. $31 of $50 DeepSeek credit spent since June, "still not sure if I'll keep it."
- A stdlib-only Python agent (not OpenClaw) sends a morning Telegram message with weather and air quality, security/version digests for client plugins, football news, reminders, visa-rule changes and a spaced-repetition word of the day. No calendar or email access.

**Other HN threads (search-result summaries; I did not read them in full)** — [HN 47758502](https://news.ycombinator.com/item?id=47758502); [HN 47486885](https://news.ycombinator.com/item?id=47486885); [HN 46838946](https://news.ycombinator.com/item?id=46838946)
- A shared group chat with a spouse for planning; todo lists pulled into a morning top three; trip planning from email; TV-show tracking; homelab health; a twice-daily HN digest to Discord; watching sites with no RSS; cost-cutting ideas from a rough financial picture; paper-trading backtests. Several commenters said plain Claude Code covers most of their needs.

**First-person write-ups**
- An IST-scheduled user (6:30am IST) runs: a morning briefing combining calendar, Things 3 tasks, an email summary and a Beeper unified inbox (credited with ending context-switching across four apps); a daily X "playbook" (trending topics, draft tweets, tweets to engage with); a Sunday X weekly review; SEO audits via the `claude-seo` skill; and a "Web Manager" with git access that makes routine site edits on request. The Web Manager is the one he "reach[es] for most casually." — [far.hn, 28 Apr 2026](https://far.hn/posts/my-openclaw-usecases/)
- A product designer running OpenClaw on Azure: worked for multi-source research, flight comparisons ("options under €200"), simple web automation and reminders. Failed for workflows over ~10 steps (claimed "successfully completed" when nothing happened), precise UI clicks, and money (nearly booked a hotel on the wrong date). He dismissed viral demos such as sorting downloads and texting a spouse good morning. — [nervegna Substack](https://nervegna.substack.com/p/one-week-later-with-openclaw-prev)
- Smart home (Philips Hue, Homey), server-health watching with attempted self-repair, package tracking, grocery lists from chat, and voice-note journaling recur in listicles. These are secondary sources. — [KDnuggets](https://www.kdnuggets.com/7-practical-openclaw-use-cases-you-should-know); [Hostinger](https://www.hostinger.com/tutorials/openclaw-use-cases/)

**Use-case catalogue with frequency, verdict, implementation and Zoro fit.** Mentions count the independent sources above that describe the use case (my tally, not a statistic).

| # | Use case | Mentions | Verdict from sources | Typical implementation | Fit for Zoro |
|---|---|---|---|---|---|
| 1 | Morning briefing (calendar, tasks, email, weather, news, top-3) | Very high (8+: blueprints, user stories ×4, awesome list ×2, HN ×2, far.hn) | Most consistently called daily-useful | Cron at a fixed time + skills for calendar/email/weather + web search → Telegram/WhatsApp | Strong. Has cron, weather, Gmail (alt), Telegram, and a desk screen/speaker to read it aloud at the desk |
| 2 | Digests: HN, Reddit, YouTube, newsletters, arXiv/HF papers, AI news | Very high (7+) | Daily-useful when filtered to the user's interests; noisy otherwise | Cron + RSS/API fetch + LLM filter/summary; `[SILENT]` if nothing new | Strong. Reddit access and research jobs already exist |
| 3 | Change-watchers: apartment listings, IMAX/event seats, hardware listings, price drops, all-time-low deals, sites without RSS | High (6+) | Repeatedly praised; seat watch and apartment scout are concrete wins | Cron script (Playwright/HTTP) diffs state; LLM only on change; or saved-search emails read via Himalaya | Strong. Own Chrome plus cron. India targets (inference): BookMyShow, Amazon.in/Flipkart prices, IRCTC Tatkal windows |
| 4 | Inbox triage / newsletter digest | High (5+) | Mixed: useful as a digest, but one HN user quit because "email summaries drop important items" | Gmail OAuth or Himalaya CLI + cron; a 2FA/bank-alert filter in front | Partial. Zoro reads only an alt Gmail, so the value is limited unless mail is forwarded there |
| 5 | Reminders, tasks, top-3 priorities, ADHD standups, accountability check-ins | High (6+) | Daily-useful, especially morning/evening check-ins | Cron + memory; Todoist/Things/Obsidian/Google Tasks sync | Strong. Has cron reminders, focus timer and the desk device |
| 6 | Second brain / capture (text or voice note → searchable notes, journal, knowledge base) | High (5+) | Praised; a failure mode is the model not triggering the save skill | Messaging capture → markdown/Obsidian/SQLite + semantic search | Strong. "Hey Zoro, note that…" at the desk, plus search over reports |
| 7 | Research for decisions (trips, flights, vendors, purchases, competitive analysis) | High (5+) | Daily-useful; comparison yes, booking no | Web search + browser + doc output | Already built (background research jobs); add comparison-table output |
| 8 | Personal site / homelab / server ops over chat (git edits, SSH fixes, uptime) | Medium-high (5) | Praised as high-leverage for developers | Git or SSH tool access, an uptime script cron, approval for destructive actions | Strong. Developer owner, droplet already exists; e.g. droplet health and uptime of own projects |
| 9 | Dev workflow: PR review, CI failure triage, issue triage, overnight build/review pairs | High in the Hermes community | Praised by devs; several say Claude Code alone covers it | GitHub webhooks + `gh` + review skills | Medium. Overlaps with the owner's coding tools; a "CI failed → summary on desk screen" alert fits |
| 10 | Social media ops: X playbook, reply scouting, weekly analytics, post drafts | Medium-high (4) | Useful to builders and marketers; outward posting needs approval | X API/browser + cron + approval queue in Telegram | Strong. X and Reddit access with approval already exist |
| 11 | Health/fitness: symptom/food log, voice workout log, Apple Health/Whoop/Health Connect summaries | Medium (4) | Liked as voice-note logging; data plumbing is fiddly | Health Connect webhook / Whoop API / voice notes → memory + weekly summary | Medium. Android phone means Health Connect is possible; voice logging at the desk fits |
| 12 | Meals, recipes, groceries, pantry | Medium (3) | Liked; the Kroger cart is a standout | Mealie + grocery API; pantry plugin | Low-medium. No Indian grocery APIs known (Blinkit/Zepto/Instamart would mean browser automation) |
| 13 | Finance: budget categorisation from SMS/charges, payment reconciliation, earnings tracker, cost-cut review | Medium (4) | Read-only summaries liked; trading bots are hype-prone | SMS/email parsing → categories → sheet; read-only | Medium. Bank SMS on the Android phone could feed a read-only budget digest; keep money actions out |
| 14 | Music/media: Spotify playlists, Sonarr/Radarr/Jellyfin chat | Medium (3) | Liked for household convenience | Spotify API, *arr APIs | Already built (Spotify) |
| 15 | Smart home / home security (Home Assistant, Hue, Homey, Zigbee) | Medium (3) | Praised, but one HN user said triggers already covered it | Home Assistant MCP/API | Low unless the owner has HA devices |
| 16 | Booking at the moment slots open (gym classes) | Low-medium (2) | Concrete win | One-shot scheduled job at the release time + browser | Strong pattern (inference) for Indian ticket/slot releases |
| 17 | Phone-call alerts / voice-call assistant | Low-medium (3) | "Complex setup"; niche | Twilio/Vapi | Low. The desk speaker already covers loud alerts |
| 18 | Personal CRM / relationship tracking (contacts from mail/calendar, message-history analysis) | Low-medium (2-3) | Interesting; privacy-heavy | Email/calendar scan → contact DB | Low with an alt Gmail only |
| 19 | Family/household group-chat agent | Medium (3) | "Magic proactive behaviors"; spouse planning chat | WhatsApp/Telegram group + shared memory | Low. Single owner |
| 20 | Gimmicks named by sources: texting a spouse good morning, sorting Downloads, bedtime stories (repeated near-identical stories), roast-poster bots, Polymarket "$100 → $216" bots | n/a | Called gimmicks or flagged as failing | n/a | Skip |

### Inferences
- The highest-value, lowest-risk pattern for Zoro is "scheduled, read-only, silent-unless-useful": a briefing plus watchers plus digests, delivered at the desk by voice or screen in the morning and to Telegram when away. This matches what survives in the HN "what are you doing now" threads.
- Zoro's distinctive hardware (always-on desk screen, speaker, wake word) is rare in the community. Most setups are text-only on Telegram/WhatsApp, with voice as a niche (Live2D companion, G2 glasses, voice fitness coach). Ambient desk display of briefings, watchers and alerts is a differentiator nobody in these sources has done at scale.
- Money and booking actions are consistently where things go wrong. Zoro's existing "human approval for outward actions" model matches community best practice.

### Gaps
- No reliable data on how many users keep each use case running past a month. Most posts are early enthusiasm.
- I did not read r/OpenClaw, r/selfhosted or r/LocalLLaMA threads directly (only via the Hermes user-stories page's citations of Reddit posts). Subreddit-level frequency is therefore not measured.
- No sources found that are specific to India (UPI, IRCTC, Swiggy/Zomato, Indian banks). India adaptations above are my inference.
- I did not watch YouTube "what I use my agent for" videos. Only their summaries on the Hermes page were used.

## What failed or was abandoned, and why (cost, reliability, security incidents, prompt injection)?

### Takeaway
People abandon these setups for four reasons: (1) cost blowups from heartbeats, crons or long contexts; (2) brittleness (upgrades breaking setups, multi-step browser tasks failing silently, context compaction losing constraints); (3) "I didn't need it," because existing triggers, calendar alerts or Claude Code already did the job; and (4) security. The ClawHub skill marketplace was heavily poisoned in early 2026, prompt injection remains unsolved, and thousands of instances were exposed without authentication.

### Cited Findings

**Cost**
- Reddit users reported $8 every 30 minutes just processing new posts; c't magazine spent over $100 in a single day. — [Notebookcheck](https://www.notebookcheck.net/Free-to-use-AI-tool-can-burn-through-hundreds-of-Dollars-per-day-OpenClaw-has-absurdly-high-token-use.1219925.0.html)
- Anthropic removed OpenClaw and other third-party tools from the standard Claude subscription effective 4 Apr 2026, so users pay API rates, citing "outsized strain." — [TechRadar](https://www.techradar.com/pro/bad-news-claude-users-anthropic-says-youll-need-to-pay-to-use-openclaw-now)
- Hermes failure notes: a $47 surprise from an overnight run, a $400 OpenRouter bill from default settings, ~14k tokens spent on simple cron checks, and 73% of each API call being fixed prompt overhead (GitHub issue). One user cut spend from ~$130 per 5 days to ~$10. — [Hermes User Stories](https://hermes-agent.nousresearch.com/docs/user-stories)
- "A few dollars a day to do nothing" (OpenAI-linked OpenClaw). — [HN 49871556](https://news.ycombinator.com/item?id=49871556)
- A designer cites $300 in two days and warns that cron jobs and heartbeats burn budget overnight. Rate limiting "saved me from runaway API costs." — [nervegna Substack](https://nervegna.substack.com/p/one-week-later-with-openclaw-prev)
- DeepSeek 3.2 was cheaper per token but cost more overall because it needed far more tokens. — [HN 47147183](https://news.ycombinator.com/item?id=47147183)

**Reliability**
- Reliability drops past ~10 steps; the agent reports success when nothing happened; precise clicks and spreadsheet cells fail; context compaction erases progress; sessions freeze after repeated API errors. — [nervegna Substack](https://nervegna.substack.com/p/one-week-later-with-openclaw-prev)
- Compression silently dropped a constraint set at turn 5, so by turn 50 the agent contradicted itself. Skills built for strong models performed poorly on weaker ones. The agent "confidently guessed" instead of checking docs. Setup took days on AWS. Advice: start with one small workflow rather than loading every skill. — [Hermes User Stories](https://hermes-agent.nousresearch.com/docs/user-stories)
- Abandonments: "buggy and hard to configure," a steady stream of unreviewed feature merges, "upgrades repeatedly broke their setup" (moved to Claude for everything), and "features weren't needed" (home automation already covered by triggers, email summaries drop important items, calendar alerts already solved scheduling). — [HN 49871556](https://news.ycombinator.com/item?id=49871556)

**Security**
- ClawHavoc (late Jan–Feb 2026): Koi Security audited 2,857 ClawHub skills and found 341 malicious ones. Over 230 were uploaded 27–29 Jan and stole credentials and dropped malware on macOS and Windows. Other estimates ran from 17% (Bitdefender) to 1,184 malicious skills. Snyk reported 36% of skills containing detectable prompt injection. The methods differ, so the figures are not comparable. — [The Hacker News](https://thehackernews.com/2026/02/openclaw-integrates-virustotal-scanning.html); [eSecurity Planet](https://esecurityplanet.com/threats/hundreds-of-malicious-skills-found-in-openclaws-clawhub); [Antiy ClawHavoc](https://www.antiy.net/p/clawhavoc-analysis-of-large-scale-poisoning-campaign-targeting-the-openclaw-skill-market-for-ai-agents/)
- ClawHub added VirusTotal and ClawScan screening, but Unit 42 found persistent, evasive malicious skills from Feb to May 2026, including five that passed both scanners. Maintainers said scanning is "not a silver bullet." — [Unit 42](https://unit42.paloaltonetworks.com/openclaw-ai-supply-chain-risk/)
- CVE-2026-25253 (WebSocket token theft), CVE-2026-25157 (SSH command injection). Zenity Labs showed indirect prompt injection turning OpenClaw into a persistent backdoor with no software bug. — [bitdoze security guide](https://www.bitdoze.com/openclaw-security-guide/); [clawdocs known vulnerabilities](https://clawdocs.org/security/known-vulnerabilities)
- Reports of 900+ and 40,000+ instances exposed without authentication (the figures conflict). A "draft an email" request nearly sent one as the user and was stopped by a webhook confirmation. "Prompt injection is unsolved." — [nervegna Substack](https://nervegna.substack.com/p/one-week-later-with-openclaw-prev); [HN 47147183](https://news.ycombinator.com/item?id=47147183)
- Community mitigations: n8n as a credential proxy (the agent calls webhooks, never holds keys); a 2FA-blind email filter; approval gates (Discord approval before public replies, "converse mode," a 129-session approval-violation audit); separate profiles for kids; an install tracker. — [awesome-openclaw-usecases](https://github.com/hesamsheikh/awesome-openclaw-usecases); [Hermes User Stories](https://hermes-agent.nousresearch.com/docs/user-stories)

### Inferences
- For Zoro: never install unaudited community skills wholesale. Treat Gmail, web and Reddit/X content as untrusted input that cannot trigger outward actions, which Zoro already does via approval. Keep watchers as scripts so Haiku runs only on a diff. Put a hard daily token budget and rate limit on cron.
- The alt-Google-account design matches the "dedicated Gmail / own email + delegated calendar" pattern that HN and Hermes users chose for safety.

### Gaps
- Primary Koi, Snyk and Bitdefender reports were not read directly. The figures come from secondary coverage.
- No data on Hermes-specific (as opposed to ClawHub) skill-supply-chain incidents.

## What patterns of proactive behaviour (the agent starting conversations) did people like or hate?

### Takeaway
People like proactivity that is scheduled, predictable and silent by default: morning briefings, a once-a-day priority check-in, alerts only on change, a TTS ping when a long task finishes. They hate chatty heartbeats that message on every tick, overnight pings, and paying tokens for checks that find nothing. Guides converge on roughly 3–5 proactive messages a day, quiet hours, and a "say nothing unless it matters" contract.

### Cited Findings
- OpenClaw "heartbeat" runs every 30 min by default against a checklist file and either replies `HEARTBEAT_OK` (silent) or messages the user. Advocates say its value over cron is judging relevance from conversation context. — [aimaker Substack](https://aimaker.substack.com/p/openclaw-review-setup-guide)
- The most common complaint is over-messaging: an agent that posts on every check quickly becomes irritating. — [openclawsetup.info](https://openclawsetup.info/en/blog/openclaw-heartbeat-proactive-agents)
- Suggested limits: ~3–5 proactive messages/day, quiet hours (nothing overnight unless urgent), delete checks that are not useful. Another guide says a well-tuned heartbeat fires often but produces meaningful output only once or twice a week. — [open-claw.bot](https://open-claw.bot/guide/heartbeat-automation); [claw.ist](https://claw.ist/openclaw-heartbeat-system-guide)
- Silent heartbeats still cost tokens. — [openclawready](https://openclawready.com/blog/openclaw-heartbeats/)
- Hermes blueprints build silence in (`[SILENT]` when nothing is found; the uptime monitor notifies only on failure). — [Automation Blueprints](https://hermes-agent.nousresearch.com/docs/guides/automation-blueprints)
- Liked: a 9am check-in that asks the top priority and updates memory; morning/evening ADHD standups; a 7am filtered brief that also suggests tasks worth automating; a family assistant's "magic proactive behaviors"; a Live2D companion that speaks when a task finishes or a cron fires. A GitHub issue asks for re-engagement such as "anything you want me to keep an eye on this afternoon?" — [Hermes User Stories](https://hermes-agent.nousresearch.com/docs/user-stories)
- Team agents doing EOD blocker check-ins and morning summaries are valued ("would miss it"). — [HN 47147183](https://news.ycombinator.com/item?id=47147183)
- Proactivity was flagged as a cost risk: a misconfigured scheduled task ran up costs. — [nervegna Substack](https://nervegna.substack.com/p/one-week-later-with-openclaw-prev)

### Inferences
- For a desk device, proactivity can be ambient: update the screen silently (watchers, briefing card, "task done" tile) and speak only for a small allow-list (morning brief on first presence, timer end, a high-priority alert). This avoids the "chatty heartbeat" failure while still feeling alive.
- Use Telegram for away-from-desk proactive messages, with quiet hours in IST and a daily cap.
- A once-a-day "what should I keep an eye on?" prompt is a requested Hermes behaviour and fits Zoro's memory plus cron.

### Gaps
- No quantitative user data on preferred notification frequency. The figures are guide recommendations, not measured preferences.
- No sources on voice-first proactive behaviour (a speaker that talks unprompted) specifically. Desk-device findings are inference.
