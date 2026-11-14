# Everyday-life integrations in India for a hobbyist AI assistant (Zoro), late 2026

Scope note: research done 2026-11-14 with about 17 tool calls. Areas marked "not searched" in Gaps list what I know from training data (cutoff mid-2026) and have not checked. The report writer should treat those as leads, not facts.

Zoro's own channels, which decide most access routes:
- The droplet: holds API keys, runs cron jobs, serves MCP tools.
- The Android desk phone: can read SMS and notifications through an app built for it.
- Its own Chrome: signed in to an alt Google account, with human approval for outward actions.
- Telegram: the owner's chat channel.
- The owner's iPhone cannot forward SMS to a server without user action (inference).

---

## 1. Food and quick commerce: Swiggy, Zomato, Instamart, Zepto, Blinkit

### Takeaway
These are the strongest official routes in this list. Swiggy and Zomato both run official remote MCP servers with OAuth, and Swiggy also covers Instamart, Dineout and Scenes. Both gate production access and limit which clients can connect. A personal Hermes client probably needs Swiggy's localhost path or an allowlist request to Zomato. I found no official API or MCP for Zepto or Blinkit.

### Cited Findings
- Swiggy runs four MCP servers with 62 tools in total: Food `mcp.swiggy.com/food` (20 tools: discovery, menus, ordering, tracking), Instamart `mcp.swiggy.com/im` (16), Dineout `mcp.swiggy.com/dineout` (11, table reservations), and Scenes `mcp.swiggy.com/scenes` (15, events and ticket booking). The servers do not share carts or sessions. — [Swiggy: What is Swiggy MCP](https://mcp.swiggy.com/builders/docs/start/what-is-swiggy-mcp/)
- Swiggy MCP auth is OAuth 2.1 with PKCE over Streamable HTTP. A consumer install guide covers Claude Desktop, ChatGPT, Cursor, VS Code and Windsurf. Production access is "invite-based whitelist onboarding", rate limits and SLAs sit in the partner contract, and the service is India-only. — [Swiggy docs](https://mcp.swiggy.com/builders/docs/start/what-is-swiggy-mcp/)
- Swiggy launched "Builders Club" in April 2026, opening MCP servers, APIs and skills to outside developers. It is built on AWS Bedrock and AgentCore. — [Swiggy Builders blog, 2026-04-17](https://mcp.swiggy.com/builders/blog/2026-04-17-builders-club-launch/); [YourStory](https://yourstory.com/2026/04/swiggy-opens-ai-commerce-stack-to-external-developers-with-builders-club)
- A search summary says you need no approval to start because everything works on localhost, and production needs an application. I did not confirm this on the page I fetched. — [Swiggy Builders](https://mcp.swiggy.com/builders)
- Swiggy added its Swiggy Money wallet to MCP for agent payments. This is a third-party report and I did not read it in full. — [Stellagent](https://stellagent.ai/insights/swiggy-money-mcp-agentic-payment)
- Community clients exist: a PHP wrapper covers Food, Instamart, Dineout and Scenes — [Packagist jigar-dhulla/swiggy-mcp](https://packagist.org/packages/jigar-dhulla/swiggy-mcp). There is also a swiggy-cli skill — [skills.sh](https://www.skills.sh/hktitan/swiggy-cli/swiggy-mcp)
- Zomato's MCP endpoint is `https://mcp-server.zomato.com/mcp`. It supports restaurant discovery, menus, carts, ordering, order tracking and QR-code payment. — [GitHub Zomato/mcp-server-manifest](https://github.com/Zomato/mcp-server-manifest)
- Zomato limits access in four ways. Only allowlisted OAuth redirect URIs work, such as `claude.ai/api/mcp/auth_callback` and `vscode.dev/redirect`, and other clients must "reach out to us to enable your client". Access needs a reviewed request form. It is "for personal use only" and "only for testing purposes". The repo says: "We are not allowing any third party apps to be built on top of Zomato MCP right now." — [GitHub Zomato/mcp-server-manifest](https://github.com/Zomato/mcp-server-manifest)
- Zomato's MCP launched around 22 Oct 2025. — [DEV Community](https://dev.to/aryanirani123/integrating-zomatos-mcp-server-into-gemini-cli-ai-powered-food-ordering-in-your-terminal-6fc); [Analytics Vidhya, Nov 2025](https://www.analyticsvidhya.com/blog/2025/11/zomato-mcp-server/)

### Inferences
- **Swiggy, best first build.** Hermes connects as an MCP client. Use cases: "what's my order ETA", reorder the usual, an Instamart grocery list built by voice, and a Dineout table booking. Each ends in Zoro's existing approval step before checkout. Cost: free as far as found. ToS risk: low, since this is the official channel. Effort: low to medium. The OAuth PKCE flow from a headless droplet needs a one-time browser login, and the droplet's OAuth callback may not be allowlisted.
- **Zomato, harder.** Hermes is not an allowlisted client, so it needs Zomato to enable the client, or Zoro's Chrome has to use Claude.ai as the client, which is clumsy. Its QR-code payment fits the approval model: show the QR on the desk phone and the owner pays on the iPhone.
- **Zepto, Blinkit, Instamart without MCP.** No official route was found. Options are browser automation in Zoro's Chrome, which carries ToS risk and breaks easily, or reading order-confirmation emails and SMS for tracking only.

### Gaps
- Zepto and Blinkit agent APIs: not searched in depth, and nothing surfaced.
- Whether Swiggy's consumer path works for a self-built MCP client such as Hermes without whitelisting. The consumer install page was not fetched.
- Swiggy MCP payment methods (COD, Swiggy Money, UPI) and whether checkout completes inside the agent or hands off to the app.
- Whether Zomato's MCP is still live and taking requests as of Nov 2026. The repo shows 2026 activity but no dates.

---

## 2. Money: bank and UPI alerts, Account Aggregator, cards, Splitwise, investments

### Takeaway
An individual cannot be a production Account Aggregator FIU, because that needs RBI, SEBI, IRDAI or PFRDA regulation. Sandboxes only return mock data. The practical routes are:
- SMS and notification parsing on the Android desk phone, which needs bank alerts to reach that phone or its SIM.
- Email parsing of bank and card alerts and statements.
- CAS PDF parsing for mutual funds and demat holdings.
- Zerodha Kite Connect Personal, which is free for portfolio data but has no market data.

### Cited Findings
- Only entities registered with and regulated by RBI, SEBI, IRDAI or PFRDA may be FIPs or FIUs in the Account Aggregator network. — [Sahamati AA Hackathon Tech FAQ](https://sahamati.org.in/account-aggregator-hackathon-tech-faq/)
- Setu offers an AA sandbox with configurable mock data for building PFM and lending use cases. Its AA services run through licensed NBFC-AA partners. — [Setu docs](https://docs.setu.co/data/account-aggregator/quickstart); [YourStory 2021, older](https://yourstory.com/2021/08/setu-launches-sandbox-account-aggregator-api-fintech-developers-startups)
- Finvu hosts an FIU sandbox that is always available. — [Finvu sandbox](https://finvu.github.io/sandbox/get_started)
- Zerodha Kite Connect has two tiers. "Personal" is free and covers orders, GTT, alerts, margins and portfolio, with no historical or live market data. "Connect" costs ₹500/month per API key and adds WebSocket live data and historical candles. — [Zerodha support](https://support.zerodha.com/category/trading-and-markets/kite-api/articles/what-are-the-charges-for-kite-apis); [Marketcalls](https://www.marketcalls.in/fintech/zerodha-makes-trading-api-free-for-personal-use-bundles-historical-data-with-connect-api.html)
- Sources conflict on fee waivers. Community posts dated Oct 2026 say Connect fees are waived for active traders. — [TradingQnA](https://tradingqna.com/t/kite-connect-api-subscription-fee-to-be-waived-off-for-active-traders/198633.md). Zerodha support instead describes 500 Developer Credits for users who generate ₹2,000+ in monthly brokerage. — [Zerodha support](https://support.zerodha.com/category/trading-and-markets/kite-api/articles/what-are-the-charges-for-kite-apis)
- Placing orders through Kite Connect needs a whitelisted static IP, since 1 Apr 2025. This is a secondary source. — [jayadevrana.com](https://jayadevrana.com/zerodha-kite-connect-api-pricing-rate-limits-2026/)
- The Groww Trade API v1.0 was released Dec 2025 and covers equities, F&O and MTF. — [Groww changelog](https://groww.in/trade-api/docs/curl/changelog); [Marketcalls](https://www.marketcalls.in/fintech/groww-enters-the-algo-arena-with-powerful-trading-apis.html). It costs ₹499 + tax per month, per a third-party source. — [AlgoTest docs](https://docs.algotest.in/broker/groww/)
- Two open-source CAS parsers exist. `casparser` (PyPI) parses CAMS and KFintech mutual fund CAS PDFs to JSON or CSV — [PyPI casparser](https://pypi.org/project/casparser/). `cas2json` parses CAMS, NSDL and CDSL, but early versions read NSDL and CDSL holdings only — [PyPI cas2json](https://pypi.org/project/cas2json/)
- CASParser.in is a hosted paid API covering CDSL, NSDL, CAMS and KFintech. — [cas-parser-python](https://github.com/CASParser/cas-parser-python)

### Inferences
- **Bank and UPI alerts.** The best low-risk route is an Android NotificationListener or SMS receiver on the desk phone. This works only if the bank SIM is in that phone, which it usually is not, since the owner uses an iPhone. The other route is email: most Indian banks and card issuers send transaction alert emails. A Gmail filter can forward them to the alt account, and Zoro reads them by IMAP or the Gmail API and parses them with regex or the LLM. Cost: free. ToS risk: none. Effort: medium, because each bank uses its own format. This unlocks a daily spend digest, alerts on unusual spends, and subscription detection.
- **Credit card statements.** Statements arrive as password-protected PDF emails. Parse them with pdfplumber plus the known password scheme, often name plus DOB. This unlocks due-date reminders and totals per category. It is the same pipeline as bill-due reminders.
- **Account Aggregator.** Not realistic for a hobbyist in production. Consumer apps that use AA (for example Fold, INDmoney, or Finvu's own consumer app) do not expose the data back out.
- **Investments.** Kite Connect Personal (free) gives holdings, P&L and alerts, but needs a daily login and token refresh, so it is not fully headless. Mutual funds: request a CAS by email each month (CAMS, KFintech or MF Central) and parse it with casparser.

### Gaps
- Splitwise API: not searched. From prior knowledge, it has a public REST API with OAuth or personal API keys at secure.splitwise.com. Unverified for 2026.
- MF Central CAS API: none found. The CAS email request flow is the documented route.
- Whether RBI rules or bank DLT templates changed SMS alert formats in 2026: not searched.
- Bill due reminders through BBPS for an individual: not searched. Bharat Connect (formerly BBPS) needs an agent institution.

---

## 3. Travel and commute: ride-hailing, metro, bus, Maps, trains, flights

### Takeaway
Google Maps Platform is the reliable official route for commute time. Since Mar 2025 it gives about 10,000 free Essentials calls per SKU each month, which is plenty for a single owner. IRCTC has no public PNR API, and third-party PNR APIs are fragile because of CAPTCHAs. Ride-hailing, Namma Metro and BMTC were not researched in this pass.

### Cited Findings
- Google Maps Platform replaced the $200 monthly credit with per-SKU free usage caps on 1 Mar 2025: 10,000 free billable events a month for most Essentials SKUs, 5,000 for Pro, and 1,000 for Enterprise. — [Google Maps billing FAQ](https://developers.google.com/maps/billing-and-pricing/faq); [March 2025 changes](https://developers.google.com/maps/billing-and-pricing/march-2025)
- I did not find the exact free cap for Routes "Compute Routes Essentials". Traffic-aware routing may sit in the Pro tier. Check the pricing sheet. — [Pricing overview](https://developers.google.com/maps/billing/overview/)
- No official public IRCTC PNR API was found. The `irctc-connect` npm SDK routes through a hosted backend and now shows a deprecation notice pointing to `railkit`. — [unpkg irctc-connect README](https://unpkg.com/irctc-connect@3.3.2/README.md). An Apify scraper says PNR lookup needs a CAPTCHA solver and an India residential proxy. — [Apify Indian Railways scraper](https://apify.com/jungle_synthesizer/indian-railways-timetable-scraper.md)

### Inferences
- **Commute.** A morning cron job calls the Routes API with traffic for home to office and pushes a "leave now" alert to the desk phone and Telegram. Cost: about ₹0 at personal volume. This is the highest value-to-effort item in the section.
- **Trains.** IRCTC booking emails and SMS carry the PNR. Zoro can extract it and remind the owner of the journey date. Live PNR status needs a third-party API (fragile, grey ToS) or the owner checking it. Option: open the PNR page in Zoro's Chrome and let a human solve the CAPTCHA.
- **Flights.** Parse airline booking emails for itinerary reminders. A flight status API is listed under gaps.

### Gaps (not searched; prior knowledge, unverified)
- Uber: the public Rides API was restricted to approved partners years ago. Ola and Rapido have no public consumer APIs. Ride receipts by email are the realistic route.
- Namma Metro (BMRCL) and BMTC: possible GTFS or open data (BMTC has published GTFS through hackathons). Live train timing APIs are unknown. Not verified.
- Flight status: AeroDataBox (RapidAPI), FlightAware AeroAPI and AviationStack have free or cheap tiers. Not verified.
- DigiYatra: no public API is known. The data stays on the user's device by design.

---

## 4. Health: wearables, sleep, reminders, air quality

### Takeaway
Wearables now offer real personal access:
- Garmin opened a free personal API key in Oct 2026: pull-only, own data, activity and health.
- Coros already has an MCP connector, and one is visible in this Claude environment.
- Whoop has an OAuth developer platform.
Apple Health has no server API and needs an export or an iOS shortcut. Air quality for Bangalore comes from WAQI, using CPCB data, through a free token-based API.

### Cited Findings
- Garmin reopened its Connect Developer Program in Oct 2026. The Personal tier lets a user get a personal API key from Garmin Connect account settings with "no application or approval step". It is pull-only, limited to the owner's account, and returns activity JSON plus .FIT files and health summaries. Courses and Training APIs are business-only, so no pushing workouts to the watch. The article does not state a price. — [the5krunner, 22 Oct 2026](https://the5krunner.com/2026/10/22/garmin-personal-api/); [Garmin developer program](https://developer.garmin.com/gc-developer-program/overview)
- API-delivered .FIT files may be missing VO2 max, recovery time and performance condition, per a Runalyze report cited in the same article. — [the5krunner](https://the5krunner.com/2026/10/22/garmin-personal-api/)
- Garmin forum posts report TLS fingerprinting that blocks unofficial third-party clients. Scraper-based libraries are therefore risky. — [Garmin forums](https://forums.garmin.com/apps-software/mobile-apps-web/f/garmin-connect-web/433892/tls-fingerprinting-blocks-third-party-clients/2022823)
- The Whoop developer platform uses OAuth 2.0 and returns cycle, recovery, sleep, workout and body data. Whoop does not sync Recovery, Strain, Sleep Performance or HRV to Apple Health. — [gneta guide](https://www.gneta.app/blog/export-whoop-data-guide); [sensai](https://www.sensai.fit/blog/wearable-apple-health-integration-what-syncs-oura-whoop-garmin)
- The WAQI API needs a registered token. Its station feeds use `https://api.waqi.info/feed/@<id>/?token=...`. Bangalore stations include Saneguravahalli (@8687), BTM (@8190), BWSSB (@8191), Peenya (@3758) and Jayanagar (@11276). The data comes from CPCB but is converted to the US EPA AQI scale, which differs from India's NAQI. — [aqicn Bangalore](https://aqicn.org/city/bangalore); [WAQI API station page](https://aqicn.org/data-platform/api/H8687/)

### Inferences
- **Coros.** This Claude environment exposes a Coros MCP connector with sleep, HRV, stress, recovery, training load and workout scheduling tools (observed in the session's tool list). That suggests Coros offers an official MCP or OAuth path. Zoro could do a morning "recovery plus sleep" briefing and schedule workouts. Whether Hermes can connect to the same server directly was not verified.
- **Garmin Personal API.** Free and official, so ToS risk is low. It suits a morning readiness card on the desk phone.
- **Apple Health.** The owner uses an iPhone. A Shortcuts automation can POST daily HealthKit numbers to the droplet, or the owner can do a periodic export.xml. Effort: low. There is no server API.
- **Water and medicine reminders.** Pure Zoro cron jobs speaking through the desk phone. No integration is needed.
- **AQI.** WAQI is free and fits a "should I run outside" check. Convert to India's NAQI if the owner expects Indian numbers.

### Gaps
- Coros API or MCP official status and pricing: not searched.
- WAQI token cost and rate limits; CPCB or data.gov.in direct AQI API: not found.
- Whoop developer approval process in 2026: not confirmed.

---

## 5. Home: smart plugs and lights

### Takeaway
Many Indian smart plugs and bulbs (Wipro, Syska, Havells and other white-label brands) are Tuya-based (prior knowledge, unverified for 2026). Home Assistant can now link Tuya by QR scan without a developer account. The Tuya IoT developer cloud trial expires and has to be renewed, sometimes at a paid tier. Recommended path: run Home Assistant and expose it to Zoro over its REST API or an MCP server.

### Cited Findings
- From Home Assistant Core 2024.2.0, the Tuya integration links through a QR scan in the Tuya Smart or Smart Life app, with no Tuya developer account. — [GitHub home-assistant/core #80278](https://github.com/home-assistant/core/issues/80278)
- Tuya IoT Core trials expire. Reports range from 1 month to 6 months to 1 year, with renewal needed. Some users were quoted thousands of USD a year to re-subscribe; others re-created the free trial. These are forum reports, and I found no official 2026 terms. — [HA community](https://community.home-assistant.io/t/tuya-iot-account-expired-unstable-operation/369202); [renewal steps](https://community.home-assistant.io/t/tuya-dev-account-renewal-steps/685268); [Node-RED forum](https://discourse.nodered.org/t/tuya-based-sensors-is-there-a-way-to-avoid-the-costly-cloud-api-signup/101666); [Raycast Tuya](https://www.raycast.com/andresmorelos/tuya-smart)
- LocalTuya controls devices over the LAN, but needs each device's ID and local key. — [HA community](https://community.home-assistant.io/t/local-tuya-and-cloud-account-expiring/510495)

### Inferences
- The droplet is in a datacenter, not on the home LAN, so local control needs one of three setups: Home Assistant on a home device (a Pi, or the always-on Android phone can't easily run it) reached over Tailscale; cloud Tuya through HA's QR integration; or HA's Nabu Casa remote access.
- Use cases: "turn off the desk lamp", a sleep routine, a "leaving home" check.
- Cost: free plus hardware. ToS risk: low. Effort: medium.

### Gaps (not searched)
- Wipro Smart and other Indian brands: whether they still run on Tuya in 2026.
- Philips Hue: the local bridge API is free and well documented (prior knowledge).
- Home Assistant's official MCP server integration: added in 2025 per prior knowledge; status not verified.
- Matter adoption in Indian retail devices.

---

## 6. Information: cricket, news, holidays, weather

### Takeaway
Cricket scores are easy to get: CricketData.org (formerly CricAPI) has a permanent free tier of 100 hits a day. There is no official Cricbuzz API, and Cricbuzz-sourced APIs are unofficial. News, holidays and IMD weather were not researched in this pass.

### Cited Findings
- CricketData.org has a free plan of 100 hits a day with the same data as paid. Paid plans reportedly start around $5.99/month for 2,000 hits a day (third-party listing). Fantasy endpoints cost 10 credits per hit on the free plan. — [cricketdata.org pricing](https://cricketdata.org/pricing/); [FAQ](https://cricketdata.org/some-frequently-asked-questions-about-the-cricket-data-api-and-cricapi/); [freeapihub listing](https://freeapihub.com/apis/cricketdata-api)
- I found no official Cricbuzz API. Unofficial Cricbuzz-sourced APIs exist on API.market (about $19.99/month Pro) and Apify (about $1 per 1,000 requests). — [api.market blog](https://api.market/blog/veer-hanuman-1/sports/best-cricket-api-2026); [Apify superapis/cricbuzz](https://apify.com/superapis/cricbuzz)
- SportScore offers a free cricket API with no key, about 10,000 requests per 24 hours per IP, and a required attribution link. — [sportsapis.dev](https://sportsapis.dev/apis/sportscore)

### Inferences
- 100 hits a day is enough to poll a live India match every 5 to 10 minutes for one match. Use cases: wicket and milestone announcements spoken on the desk phone, and a score card on the screen.

### Gaps (not searched; prior knowledge, unverified)
- Indian holidays: Google Calendar's public "Holidays in India" calendar, readable through the alt Google account. Also the Calendarific and Nager.Date APIs. Karnataka state holidays come from the state gazette.
- IMD weather alerts: IMD publishes nowcasts and warnings on mausam.imd.gov.in, and some API endpoints may need IP whitelisting. Open-Meteo is a free, keyless fallback for forecasts.
- News: RSS from The Hindu, Moneycontrol, Inc42 and others is free and the least risky. NewsAPI's free tier is for development only.

---

## 7. Communication: WhatsApp, Telegram, SMS

### Takeaway
WhatsApp is the risky one:
- The official Cloud API is meant for businesses. Per one secondary source, Meta has barred general-purpose AI chatbots on it since 15 Jan 2026.
- Unofficial libraries such as Baileys and whatsapp-web.js break WhatsApp's ToS. Reported ban risk is low for bots that only reply, on a low-volume aged number, and high for bots that message first.
Telegram, which Zoro already uses, stays the safe primary channel.

### Cited Findings
- WhatsApp's ToS prohibit unofficial clients and automated or bulk messaging. — [checkleaked comparison](https://whatsapp.checkleaked.cc/es/blog/whatsapp-cloud-api-vs-unofficial)
- Starting 15 Jan 2026, Meta bars general-purpose AI chatbots on the WhatsApp Business Platform. This comes from a single secondary source; verify it against Meta policy. — [Zylos research, Jan 2026](https://zylos.ai/research/2026-01-26-whatsapp-api-automation)
- A vendor-written developer blog says unofficial bots that only reply to incoming messages had under 2% bans over 12 months, while bots that message new contacts first saw 15 to 30%. Since H2 2025, a single complaint can trigger monitoring. — [DEV Community](https://dev.to/achiya-automation/ive-deployed-50-whatsapp-bots-heres-how-the-spam-detection-algorithm-actually-works-in-2026-69a); [chatdaddy](https://help.chatdaddy.tech/article/ban-type-distribution). Vendor sources; treat the numbers as anecdotal.
- Anecdotal reports describe ban waves every 2 to 3 months on unofficial libraries. — [Zylos](https://zylos.ai/research/2026-01-26-whatsapp-api-automation)

### Inferences
- If WhatsApp is wanted, run Baileys on a spare, dedicated number, never the owner's main number, in reply-only mode. Or read WhatsApp notifications on the Android desk phone through the NotificationListener, which is read-only and does not log in to WhatsApp, so ban risk is far lower.
- SMS: the Android desk phone can receive SMS on its own SIM, for OTPs and alerts sent to that number. Sending SMS from it is possible but subject to telecom DLT rules for bulk use, which do not apply to personal person-to-person sends (prior knowledge).

### Gaps
- Meta's own policy text on AI chatbots on the WhatsApp Business Platform: not fetched.
- Telegram Bot API: not re-checked. Prior knowledge: free, official, and no ToS risk for personal bots.

---

## 8. Developer life: GitHub, uptime, deploys

### Takeaway
Not searched in this pass. These are all official, free and low-risk (prior knowledge), so they are the easiest wins after commute and food.

### Cited Findings
- None. No searches were run for this area.

### Inferences
- GitHub: the official GitHub MCP server or the `gh` CLI with a fine-grained PAT, for a morning "PRs awaiting your review" summary and CI failure alerts. Pull notifications through the REST notifications endpoint.
- Uptime: UptimeRobot or Better Stack free tiers send webhooks to Zoro, or Zoro curls endpoints from cron. On the same droplet this does not detect a droplet-wide outage, so use an external monitor.
- Deploys: Vercel, Netlify, Railway or DigitalOcean webhooks go to a Zoro endpoint and are announced on the desk phone.

### Gaps
- All items here are unverified for late 2026 pricing and quotas: GitHub MCP server status, UptimeRobot free tier limits, and Better Stack free tier.

---

## 9. Shopping: Amazon.in orders and price tracking

### Takeaway
Not searched. Prior knowledge: Amazon has no consumer order API. The Product Advertising API needs an Associates account with qualifying sales, and its newer Creators API is in the same position. Order tracking is best done by parsing order and shipping emails. Price tracking can use an existing tracker's alerts by email, or Zoro's Chrome on a schedule, which carries scraping ToS risk.

### Cited Findings
- None. No searches were run for this area.

### Inferences
- An email-parsing pipeline (section 2) covers Amazon.in, Flipkart, Myntra and courier tracking in one place. Use cases: "what's arriving today" and return-window reminders.

### Gaps
- Amazon PA-API or Creators API access rules in 2026; the Keepa API price for India (paid); Flipkart affiliate API status.

---

## Cross-cutting summary (inference)

Best value for effort, all on official or no-ToS-risk routes:
1. Google Maps commute alerts.
2. Swiggy MCP, covering Food, Instamart and Dineout, with approval before checkout.
3. An email-parsing pipeline for bank, card, order, train and flight emails.
4. Garmin or Coros morning readiness, plus WAQI AQI.
5. CricketData free-tier live scores.
6. GitHub notifications.

Medium effort:
- Home Assistant plus Tuya via QR, behind Tailscale.
- Kite Connect Personal holdings, which needs a daily login.
- Monthly CAS parsing.

Avoid or keep read-only:
- WhatsApp unofficial clients.
- IRCTC PNR scraping.
- Account Aggregator production access, which is not possible for an individual.
- Browser automation of Zepto or Blinkit checkout.
