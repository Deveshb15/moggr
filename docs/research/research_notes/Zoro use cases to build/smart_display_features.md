# Features of commercial voice assistants and smart displays: what people use, what they love, what is missing (for Zoro)

Scope note: research done 2026-11-14. About 20 searches and fetches. Most "usage survey" numbers on the web are old (pre-2023) and get repeated by 2025 roundup sites. Each item is labelled where its date matters. "Zoro-replicable" means a phone on a desk stand (mic, speaker, always-on screen, front camera) plus a cloud agent (Hermes + Claude Haiku) plus Telegram.

## 1. What do usage surveys say are the most-used voice assistant features?

### Takeaway
The same few features lead every survey: music, weather, timers/alarms, quick questions, then news, smart-home control and reminders. Shopping, intercom and routines come far behind. The best per-feature surveys are old, and the newest data (Edison Infinite Dial 2025) shows smart speaker ownership has stopped growing in the US. So the features that last are the cheap, quick, everyday ones.

### Cited Findings
- SurveyMonkey smart speaker study (599 respondents, **date unclear, probably before 2020**): 86% use the speaker for music, 72% for weather, 56% as an alarm, 40% to control appliances or lights. 57% worry about privacy. — [SurveyMonkey](https://www.surveymonkey.com/curiosity/smart-speaker-study/)
- Adobe Analytics figures (**older, around 2019**, cited secondhand): music 70%, weather 64%, fun questions 53%, online search 47%, news 46%, directions 34%. — [Fortune Business Insights](https://www.fortunebusinessinsights.com/smart-speaker-market-106297)
- A Statista item on **2022** US data ranks "asking general questions" as the most common use, which conflicts with the rankings that put music first. — [Statista](https://statista.com/statistics/1285045/top-smart-speaker-activities-united-states)
- Edison Research, Infinite Dial **2025** (US, age 12+, n=5,020, collected January 2025): about 35% own a smart speaker (about 101M people), up from 34% in 2024 but below the 36% peak in 2023. Ownership has been flat since 2021 (33%). — [Edison/SSRS via search summary](https://ssrs.com/insights/top-10-findings-of-2025-from-edison-research/); [Inside Radio](https://www.insideradio.com/free/smart-speaker-ownership-growth-slows-while-smart-tvs-become-a-household-standard/article_be876951-16c7-4749-9013-7f3469aefc88.html)
- Edison 2025: 22% listened to audio through a smart speaker in the past month and 17-18% in the past week (sources give different weekly numbers). Podcast listening on connected TVs (13%) is far ahead of smart speakers (3%). — [Forbes](https://www.forbes.com/sites/bradadgate/2025/03/26/study-repots-listening-to-digital-audio-platforms-at-an-all-time-high/); [Barrett Media](https://barrettmedia.com/2025/07/11/smart-tvs-emerging-as-key-audio-platform-edison-research-finds/)
- I found no 2025 edition of the NPR/Edison Smart Audio Report. The latest one these searches turned up is from **Spring 2022**. — [Edison Sound Data PDF](https://www.edisonresearch.com/wp-content/uploads/2024/06/Sound-Data-PDF.pdf)
- Amazon India says its most popular Alexa request is "playing music from a particular album or a singer". Its list of main uses: music, questions, news, timers/alarms, calendar, sports scores, lights, video on Echo Show (**2020**, company-reported). — [Amazon India press](https://press.aboutamazon.com/in/2020/9/alexa-in-hindi-turns-one-now-available-on-the-alexa-app)

### Inferences
- Rough ranking from all sources: (1) music, (2) weather, (3) timers/alarms, (4) general questions / quick facts, (5) news briefing, (6) smart-home control, (7) reminders/calendar, (8) sports scores, then a long tail (shopping lists, intercom, routines, recipes).
- Zoro already has items 1, 2, 3, 4 and 7. Of the top uses, it is missing a **news / daily briefing** (Zoro-replicable: a cloud agent writes it and TTS reads it) and **sports scores** (replicable through a cricket-score API or web search; very relevant in India, see section 5).
- The flat ownership numbers suggest that "chatbot features" alone do not keep people using a device. Speed and reliability on the boring top-5 matter more (see the Alexa+ latency complaints in section 2).

### Gaps
- No primary 2024-2026 survey breaks usage down feature by feature (timers vs. reminders vs. intercom vs. shopping lists). Roundup sites from 2025 (16best, ElectroIQ, SERPWatch) recycle older figures, so I left them out.
- Edison's article does not make clear whether "22% past month" means 22% of smart speaker owners or 22% of all Americans; the summaries disagree.
- No usage data on intercom/announcements or routines.

## 2. What are the stand-out new agentic features in Alexa+, Gemini (Home/Live/Android), Siri, Meta, ChatGPT voice, Rabbit R1?

### Takeaway
The new generation adds natural back-and-forth conversation (no repeated wake word), memory of personal facts, document/email/photo understanding ("send it a flyer, it makes a calendar event"), routines built by voice, camera/vision Q&A, summaries of camera events, song ID from vague descriptions, and bookings through partners (OpenTable, Uber). Reviewers like conversational routine-building and memory. They complain about slowness (up to 15 s), flaky basic commands, and subscription paywalls.

### Cited Findings
**Alexa+ (Amazon's official feature list, published Feb 2025, updated Jul 2026)** — [About Amazon](https://www.aboutamazon.com/news/devices/new-alexa-top-features)
- Conversation continues after one wake word. Four personality styles (Brief, Chill, Sweet, Sassy).
- Personalized daily briefings. On-demand AI-generated "podcast" episodes from 200+ news sources (AP, Reuters, WaPo).
- Memory: remembers loyalty numbers, favourite restaurants, recipes, dietary needs. Learns from emailed or uploaded documents, manuals, photos, handwritten notes. Turns study material into quizzes.
- Calendar: summarizes your day, creates events from emails, invites, flyers, or **photos of posters**. Learns preferences like buffer time.
- Email: drafts emails by voice, summarizes forwarded emails, answers questions about them.
- Can recap a conversation and send it to the app or email.
- Song ID from vague descriptions ("the song in the credits of X"). New-release alerts for favourite artists. Moves music between rooms.
- Routines created by voice (multi-step, monthly, weather-based, per-person by voice). Understands indirect commands ("I'm cold").
- Ring: camera event summaries plus "Smart Video Search" (e.g., "dogs in the backyard").
- Bookings: OpenTable reservations, Uber rides (wait time and fare on screen), Grubhub/Uber Eats food with live order updates, Ticketmaster price alerts, Thumbtack, Vagaro.
- Cooking: separate timers per recipe step, adjustable on request.
- Echo Show camera: identifies objects, reorders pantry items, identifies plants and sets watering reminders. Presented as an accessibility feature for blind and low-vision users.
- Visual ID: reminders trigger when the camera recognises a family member.
- Photos: finds Amazon Photos by people, places or events. Photo-frame slideshows with music. Image generation. Song creation via Suno.
- Alexa.com web and app access, so conversations continue across devices.

**Alexa+ reviews**
- The Verge (Jennifer Pattison Tuohy), as summarised by Spyglass (**Sep 30 2025**): praise for building, adjusting and testing smart-home routines conversationally in minutes, and help adding a new device. Complaints: some requests take **up to 15 seconds** ("tiresome" for weather or music); commands that used to work now fail or need new phrasing; "Sure" without acting (fan never turned off); a 15-minute timer turned into a routine that doesn't run; smart-home integration is "surface-level". Siegler points to the core difficulty: "getting a non-deterministic chatbot to perform deterministic tasks reliably". — [Spyglass](https://spyglass.org/broken-alexa-plus/)
- Fortune hands-on (**Jul 2025**): Spotify playback problems, with Alexa claiming music was playing when it wasn't. Reservations limited to OpenTable partners. — [Fortune](https://fortune.com/2025/07/26/amazon-alexa-plus-ai-agent-voice-assistant-hands-on-review-compared-chatgpt/)
- Tom's Guide (after 3 months of family use): positive about natural conversation, recognising a young child's voice, and quick voice-made automations. — [Tom's Guide](https://www.tomsguide.com/ai/ive-been-using-alexa-for-3-months-here-are-my-5-favorite-features-and-one-im-not-a-fan-of)
- A different Tom's Guide reviewer panned it as far from finished. — [Tom's Guide](https://www.tomsguide.com/ai/alexa-reviewer-pans-new-ai-if-this-is-amazons-version-of-intelligent-im-low-key-scared-for-the-future)

**Gemini for Home / Nest (launched Oct 2025)**
- Google's help page: the Gemini for Home voice assistant covers "smart home control, media discovery, information retrieval, and household organization" (base tier appears free). **Gemini Live** ("Ok Google, let's chat") on Nest speakers and displays needs **Google Home Premium**. "Ask Home" controls devices, checks home status and history, and builds automations conversationally (partly free). — [Google Help](https://support.google.com/googlehome/answer/16613534?hl=en)
- Camera AI: AI descriptions in camera notifications (e.g., "dog jumped out of playpen" instead of "person detected"), natural-language search of video history, and a daily evening "Home Brief" digest of camera events. Needs the Premium Advanced plan (reported from $10/month). — [Google Blog](https://blog.google/products-and-platforms/devices/google-nest/gemini-for-home-launch/); [Chrome Unboxed](https://chromeunboxed.com/googles-new-gemini-for-home-is-a-brilliant-ai-upgrade-but-the-best-features-will-cost-you/)
- The new Google Home Speaker has an LED ring that shows listening / thinking / responding / Live-mode states. It was due Spring 2026 at $100. — [GSMArena](https://m.gsmarena.com/google_launches_gemini_for_home_new_nest_cameras_and_google_home_speaker-news-69773.php)
- Reviewers: Gemini made old Nest Hubs useful again and handles alarms, timers and camera feeds well, but depends more heavily on the cloud. It chains several commands in one request. Paywalled features are a common complaint. — [Android Authority](https://www.androidauthority.com/google-assistant-ruined-my-smart-home-gemini-saved-3674394/); [MakeUseOf](https://www.makeuseof.com/nest-hub-with-gemini/)
- Sources conflict on whether Gemini Live is free on Nest devices. — [9to5Google](https://9to5google.com/2025/10/01/gemini-google-home-support/) vs [Yahoo](https://tech.yahoo.com/ai/gemini/articles/google-begins-inviting-users-try-084851938.html)

**Gemini Live on Android (camera and screen sharing; free on all Android in 2025)** — [Tom's Guide](https://tomsguide.com/ai/gemini-live-video-and-screen-sharing-is-now-free-for-android-heres-how-to-use-it); [Google MENA blog](https://blog.google/intl/en-mena/product-updates/explore-get-answers/gemini-live-android-tips/)
- Uses Google promotes: point the camera at clutter for organising advice; point it at a broken device for troubleshooting steps; share your screen while shopping for a "personal shopping assistant"; show your wardrobe for outfit matching; share inspiration images or drafts for feedback.
- No usage statistics found.

**Siri / Apple Intelligence**
- WSJ hands-on (Nicole Nguyen, **Sep 2026**, iOS 27): rebuilt Siri reads the screen, searches personal data (Messages, Mail, Notes, Photos) and acts on it, with camera access and privacy controls including an off switch. Verdict: measured but positive. — [MacDailyNews quoting WSJ](https://macdailynews.com/2026/09/16/wsj-siri-finally-grows-up-apples-new-assistant-can-see-your-screen-search-your-photos-and-get-real-work-done/)
- These features were demoed at WWDC 2024 and shipped about 18 months late. — [ValueAddVC (lower-quality blog)](https://valueaddvc.com/blog/apple-intelligence-2026-what-apples-ai-actually-does-and-what-it-still-cant)

**Meta Ray-Ban AI**
- "Look and ask" visual Q&A (e.g., identify a tree) is the most-discussed everyday feature. Translation gets the most consistent praise. "Live AI" (late 2024, early access) is a continuous video session with no repeated "Hey Meta", and Meta says it will eventually make suggestions before you ask. — [Rolling Stone](https://www.rollingstone.com/product-recommendations/tech/meta-ray-ban-glasses-review-1235367891/); [TechRadar](https://www.techradar.com/computing/virtual-reality-augmented-reality/best-ray-ban-meta-smart-glasses-update-yet-adds-live-ai-tools-in-early-access)
- Engadget's Ray-Ban Display reviewer praised the live-translation caption feed but said they "don't use Meta AI a ton". — [Engadget](https://www.engadget.com/wearables/meta-ray-ban-display-review-chunky-frames-with-impressive-abilities-193127070.html)

**Rabbit R1**
- Good for quick voice queries and lookups, bad for anything that needs reading or typing. Uber booking "pretty impressive when it worked". Camera answers inaccurate. Frequent "establishing connection" delays. Owners use it for recipes, trivia, translation. Treated as a secondary device. — [Tom's Guide](https://www.tomsguide.com/reviews/rabbit-r1); [TechRadar](https://www.techradar.com/phones/rabbit-r1); [Layer3Labs (2026)](https://www.layer3labs.io/gear/reviews/rabbit-r1)

### Inferences
Zoro-replicable new features, roughly ranked by value to a desk developer against build cost:
1. **Conversation follow-up window with no repeated wake word** (Alexa+, Gemini Live, Meta Live AI). Replicable: keep the mic open N seconds after a reply. Probably the biggest feel-improvement.
2. **Memory of personal facts** (Alexa+). Replicable: the agent's memory store, plus "remember that..." by voice.
3. **Daily briefing / on-demand news podcast** (Alexa+). Replicable: a scheduled agent job, TTS on the device, text copy to Telegram.
4. **"Snap a flyer / screenshot → calendar event or reminder"** (Alexa+). Replicable: send a photo via Telegram or hold it to the phone camera; the agent extracts the date and creates the reminder.
5. **Song ID** (Alexa+ from descriptions; Shazam-style from audio). Replicable: the phone mic records 10 s and an audio-fingerprint API or the LLM guesses from lyrics; then queue it on Spotify.
6. **Camera "what is this" / troubleshooting** (Gemini Live, Echo Show, Meta). Replicable: front camera snapshot on a voice command → vision model. Holding things up to a desk phone is awkward but works for labels, components, plants, receipts.
7. **Voice-built routines** (Alexa+, Gemini Ask Home). Replicable as agent-scheduled jobs ("every weekday at 9 start focus mode and play lo-fi").
8. **Email/notification summaries** (Alexa+, Siri). Replicable if the agent can reach mail or notifications. Zoro already has a notifications feature; summarising it is the next step.
9. **Bookings (restaurant, rides, food)**. Weakly replicable. Partners are US-centric, and Zoro would need browser automation on Indian services. Reviewers also call these features flaky, so low priority.
- Lesson from the Alexa+ reviews: route the top-5 deterministic intents (timers, music, weather, volume) **around** the LLM and keep the LLM for open-ended requests. Latency over ~5-10 s was the most-cited pain.

### Gaps
- No Verge or Ars Technica primary review fetched directly; The Verge's view comes secondhand through Spyglass.
- No official usage numbers for any agentic feature (song ID, vision, bookings).
- I found no reliable 2025-2026 source on ChatGPT Advanced Voice usage patterns. The search turned up nothing.
- Siri claims beyond the WSJ summary come from low-quality blogs (battery-drain numbers etc.) and are left out.

## 3. What do smart display owners use the screen for?

### Takeaway
Reviewers and vendor material agree on: an idle photo frame, a glanceable calendar / family organiser, step-by-step recipes with timers, camera / doorbell feeds and smart-home dashboards, and video calls. No survey quantifies how common each is.

### Cited Findings
- Echo Show idle photo-frame slideshows; a family reviewer says it makes the kitchen feel homier. Shared calendars so partners see upcoming events. Recipes with step-by-step guidance. — [Digital Trends](https://www.digitaltrends.com/home/the-echo-show-15-transformed-my-busy-familys-schedule-and-ill-never-look-back/); [Tom's Guide](https://www.tomsguide.com/news/10-coolest-things-the-amazon-echo-show-can-do)
- Echo Show 16 is pitched as a family organiser: colour-coded calendar, to-do area, meal-planning dashboard, cooking library. — [About Amazon](https://www.aboutamazon.com/news/devices/echo-show-16-smart-display)
- Alexa+ adds bigger week and month calendar widgets on Echo Show 15/21, a smart-home widget with Home/Away/Night modes and a camera activity timeline, on-screen Uber fares and food-order tracking, and photo slideshows with soundtrack music. — [About Amazon](https://www.aboutamazon.com/news/devices/new-alexa-top-features)
- Nest Hub reviewers value it as a smart-home control panel and for camera feeds. The 2nd-gen Hub has no camera but does Sleep Sensing. — [Android Authority](https://www.androidauthority.com/google-assistant-ruined-my-smart-home-gemini-saved-3674394/); [Smart Home Assistant UK](https://smarthomeassistant.co.uk/articles/smart-audio/google-nest-hub-review-uk)
- Amazon India lists "watching videos on Echo devices with screens" among the main Indian uses (**2020**). — [Amazon India press](https://press.aboutamazon.com/in/2020/9/alexa-in-hindi-turns-one-now-available-on-the-alexa-app)

### Inferences
Screen ideas for a desk developer, Zoro-replicable as web-UI faces:
- **Calendar / "next meeting" glance face** with a countdown. High value at a desk.
- **Photo-frame face** when idle (Google Photos album or a local folder). Low cost, often loved.
- **Visual answer cards**: show the answer (weather chart, score card, recipe step, search result summary) instead of only speaking it. Alexa+ shows Uber and food status on screen the same way.
- **"For You" / notification-summary card** (Alexa+ widget) built from Zoro's notifications feature.
- **Live sports score face** (see section 5).
- Doorbell/camera feeds, video calls and the smart-home dashboard matter less unless the owner has those devices.

### Gaps
- No owner survey or Reddit data quantifying screen uses; the search found none. The evidence above is reviews plus vendor pages.

## 4. Camera features (presence, "what is this", posture/screen-time nudges) and privacy

### Takeaway
Commercial displays use cameras for four things: identity (Face Match / Visual ID, to personalise and trigger reminders), attention (Look and Talk: look at the device to talk without a wake word), gestures (raise a palm to pause), and vision Q&A (Alexa+ object/plant ID, Gemini Live). Vendors limit privacy risk by processing on the device, giving a physical camera/mic kill switch, showing a light when the camera streams, and making features opt-in. I found no mainstream product that does posture or screen-time nudges.

### Cited Findings
- Nest Hub Max camera features: Face Match, Quick Gestures, Look and Talk. All opt-in at setup and can be disabled anytime. Look and Talk combines Face Match with voice recognition to confirm you meant to talk to it. — [Google Help](https://support.google.com/googlehome/answer/9449279?hl=en&co=GENIE.Platform%3DAndroid)
- Face Match processes on the device (no face images sent to the cloud, per a source citing The Guardian). Up to 6 faces. A physical switch disconnects camera and mic. A green light and on-screen message show while the camera streams. — [ts2.tech](https://ts2.tech/en/nest-hub-vs-nest-hub-max-googles-smart-displays-face-off-in-2025-which-should-you-pick/); [Tom's Guide](https://tomsguide.com/us/nest-hub-max-specs-price,news-29987.html)
- Echo Show 10 tracks and recognises people locally. Visual ID exists on Show 10/15. Alexa+ uses Visual ID to deliver per-person reminders when it sees someone. — [Android Central](https://www.androidcentral.com/amazon-echo-show-10-vs-nest-hub-max); [About Amazon](https://www.aboutamazon.com/news/devices/new-alexa-top-features)
- Alexa+ camera features: object ID, pantry reorder, plant ID with watering reminders, décor/fashion ideas; aimed at blind and low-vision users. — [About Amazon](https://www.aboutamazon.com/news/devices/new-alexa-top-features)
- Rabbit R1's camera answers were judged inaccurate. — [Tom's Guide](https://www.tomsguide.com/reviews/rabbit-r1)
- 57% of smart speaker users worry about privacy (SurveyMonkey, older). — [SurveyMonkey](https://www.surveymonkey.com/curiosity/smart-speaker-study/)

### Inferences
Camera ideas for Zoro, ranked:
1. **Presence-aware screen and greetings**: wake or dim the face when the owner sits down or leaves, greet on arrival, pause focus timers when away. Replicable with on-device face detection on Android (e.g., ML Kit) and no frames leaving the phone.
2. **"Zoro, look at this"** (vision Q&A on demand): a snapshot only on an explicit voice command, sent to the cloud vision model. Lowest privacy risk because it is user-triggered.
3. **Look-to-talk** (skip the wake word when facing the phone): replicable on the device but fiddly. Medium value.
4. **Posture / screen-time / "you've been sitting 90 min" nudges**: no commercial precedent found. Presence detection alone (time at desk) gives most of the value without judging posture.
5. **Gesture pause** (palm up to stop music): replicable on the device. Novelty-level value.
- Privacy design that copies the vendors: keep face/presence processing on the phone; upload only frames the owner explicitly asks about; show an on-screen camera indicator; add a voice/UI camera-off toggle; never store frames on the India droplet by default. The droplet and Telegram are the main exposure points.

### Gaps
- No usage data on how many Nest Hub Max / Echo Show owners keep camera sensing on.
- No sources on posture-nudge products. The search did not cover desk webcams or posture apps.
- Echo Show privacy-control details (shutter, local processing for Visual ID) only partly sourced.

## 5. India-specific assistant features (Hindi/Hinglish, cricket, UPI, PNR, local services)

### Takeaway
Indian Alexa usage centres on Bollywood and devotional music, cricket scores and fixtures, celebrity trivia, Hindi horoscopes and Hindu-calendar dates (Ekadashi), and chai/paneer recipes. Hindi/Hinglish has been supported since 2019. Voice bill payment via Amazon Pay/UPI exists (the UPI PIN is still needed). Train PNR is only a third-party skill. Google says over 40% of Gemini's Indian-language users use voice.

### Cited Findings
- Alexa Hindi/Hinglish launched Sept 2019. Example commands: "cricket score batao", "Bollywood ke latest gane sunao". 30,000+ skills in categories including cricket, education and Bollywood. — [Amazon India press 2019](https://press.aboutamazon.com/in/2019/9/now-interact-with-amazon-alexa-in-hindi-or-hinglish)
- Indian Alexa queries in 2024 (company-reported, no numbers): cricket score / next match; Kohli, Jadeja and Rohit Sharma trivia; Bollywood celebrity heights; GK; **Hindi horoscope ("आज का राशिफल बताओ") and Ekadashi dates**; top artists Arijit Singh, Pritam, Diljit Dosanjh; devotional Hanuman Chalisa / Gayatri Mantra; top recipes chai, chilli paneer, Patiala chicken; stock market status; headache remedies. — [Storyboard18](https://www.storyboard18.com/how-it-works/cricket-celebrities-and-beyond-what-indian-users-asked-alexa-in-2024-50716.htm); [Gizbot](https://www.gizbot.com/news/amazon-shares-what-indians-asked-alexa-the-most-in-2024-107187.html)
- Voice bill payments (electricity etc.) via Alexa + Amazon Pay over UPI; the UPI PIN is still required (**around 2023**; current status unverified). NPCI has a "Bharat BillPay Connect" voice bill-pay initiative. — [About Amazon India](https://www.aboutamazon.in/news/retail/pay-bills-with-voice-payments-on-alexa-and-amazon-pay)
- PNR status by voice exists only as a third-party Alexa skill ("Indian Railway Info"). — [Amazon.in skill listing](https://www.amazon.in/Indian-Railway-Info-PNR-Status/dp/B07C7KFWL3)
- An Alexa UPI / railway-station voice-ticketing plan was reported around 2021, with no confirmation it launched. — [The Ken](https://the-ken.com/story/amazons-alexa-is-building-payments-from-india-for-the-world/)
- Gemini Live in Hindi (Oct 2024), with Tamil, Telugu, Bengali, Marathi, Kannada, Malayalam, Gujarati and Urdu to follow. Over 40% of Gemini's Indian-language users use voice. — [Business Standard](https://www.business-standard.com/technology/tech-news/google-for-india-gemini-live-available-in-hindi-more-languages-to-follow-124100300478_1.html); [Digit](https://www.digit.in/news/general/gemini-live-is-now-available-in-9-indian-languages-including-hindi-everything-announced-at-google-for-india.html)

### Inferences
India features for Zoro, ranked:
1. **Live cricket**: "score kya hai?", a score face that takes over the screen during India matches, wicket/milestone announcements, next-fixture reminders. High value, easy (scores API or web search plus polling).
2. **Hinglish understanding and replies**: Claude handles Hinglish text. The risk is the speech-to-text and TTS chain on the phone, which needs checking with code-mixed speech.
3. **Indian-market/stock glance** (Nifty/Sensex, a watchlist): matches the "stock market status" query category.
4. **PNR / train status, flight status**: replicable through web lookups from the agent's browser. Medium value for occasional travel.
5. **Festival / panchang dates (Ekadashi, holidays) and horoscope**: popular in India generally. Value depends on the owner.
6. **UPI / bill payments**: **do not replicate**. They need the UPI PIN by design, and an agent holding payment credentials is a security risk. At most: "remind me, electricity bill due" by parsing bill emails.
- Note that Zoro's server is in India, which helps latency for Indian APIs.

### Gaps
- No 2025-2026 data on Alexa+ or Gemini for Home availability in India. Searches did not surface it.
- No source on Hinglish (romanised code-mixed) support quality in Gemini or ChatGPT voice.
- No Google Assistant/Gemini India-specific features (PNR, UPI) found. The search returned nothing.
- No Indian tech press (Gadgets 360, Mint) reviews were fetched.

## 6. Ranked use-case list for Zoro (synthesis across the questions above)

### Takeaway
The best features for a desk phone are the high-frequency basics made faster, plus a few agentic features that suit a developer's day: briefings, memory, photo-to-reminder, song ID, on-demand vision, presence, and cricket. Bookings and payments are the weakest fit.

### Cited Findings
- Frequency ranking (music, weather, timers, questions, news, smart home, reminders): see section 1 sources — [SurveyMonkey](https://www.surveymonkey.com/curiosity/smart-speaker-study/); [Fortune Business Insights](https://www.fortunebusinessinsights.com/smart-speaker-market-106297)
- Latency and reliability are the top complaints about LLM assistants — [Spyglass](https://spyglass.org/broken-alexa-plus/); [Fortune](https://fortune.com/2025/07/26/amazon-alexa-plus-ai-agent-voice-assistant-hands-on-review-compared-chatgpt/)
- Agentic feature set — [About Amazon](https://www.aboutamazon.com/news/devices/new-alexa-top-features); [Google Help](https://support.google.com/googlehome/answer/16613534?hl=en)

### Inferences
Ranked list. Status: Have = Zoro already has it; R = replicable on phone + cloud agent; P = partly replicable; N = not a fit.

| # | Feature | Seen in | Evidence of use/love | Zoro status |
|---|---|---|---|---|
| 1 | Fast, reliable timers/music/weather (bypass LLM) | All | Top of every usage survey; Alexa+ panned for slowness | Have; keep fast |
| 2 | Follow-up conversation without re-waking | Alexa+, Gemini Live, Meta Live AI | Praised in Alexa+ reviews | R |
| 3 | Daily briefing (calendar + news + weather + notifications), spoken + on screen | Alexa+, Gemini Home Brief | News is a top-5 use; Alexa+ headline feature | R |
| 4 | Live cricket scores / score face / match alerts | Alexa India | Top Indian query category | R |
| 5 | Personal memory ("remember my…") | Alexa+ | Highlighted by Alexa+ reviewers | R |
| 6 | Photo/screenshot/flyer → reminder or calendar event | Alexa+ | Official feature; no usage data | R (Telegram photo or camera) |
| 7 | Calendar / next-meeting glance face | Echo Show, Nest Hub | Core smart-display use | R |
| 8 | Song ID (audio or description) → play on Spotify | Alexa+ | Official feature; reviewer liked lyric-based ID | R |
| 9 | "Look at this" camera Q&A on demand | Gemini Live, Echo Show, Meta | Most-discussed Meta feature; Gemini promotes it | R (front camera; awkward angle) |
| 10 | Presence detection (wake/dim, greet, pause focus, time-at-desk nudge) | Nest Hub Max, Echo Show Visual ID | Existing product features; no usage data | R (on-device) |
| 11 | Voice-created routines / scheduled agent jobs | Alexa+, Gemini Ask Home | Most-praised Alexa+ capability (Verge) | R |
| 12 | Notification / email summaries | Alexa+, Siri | Official features | P (depends on access) |
| 13 | Photo-frame idle face | Echo Show, Nest Hub | Common, liked by reviewers | R |
| 14 | Hinglish voice I/O | Alexa (2019), Gemini Live Hindi | 40% of Gemini Indian-language users use voice | P (STT/TTS quality unknown) |
| 15 | Stock/market glance, PNR/flight status | Alexa India queries, 3P skills | Indian query categories | R |
| 16 | Look-to-talk / gestures | Nest Hub Max | Niche | P |
| 17 | Bookings (restaurant/ride/food) | Alexa+, Rabbit R1 | Flaky per reviews; US partners | P/N |
| 18 | Voice UPI / bill payment | Alexa India | Needs PIN by design | N (reminders only) |
| 19 | Smart-home control, doorbell feeds, intercom | Alexa, Nest | High use generally | N unless owner adds devices |

### Gaps
- The ranking combines usage frequency (old surveys), reviewer sentiment and fit for one desk user. It is a judgement, not a measured result.
- No data compares desk-specific use (developer at a desk) with kitchen/living-room use.
