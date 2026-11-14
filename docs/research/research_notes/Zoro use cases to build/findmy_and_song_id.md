# Find My iPhone ringing and room song ID + Spotify play for Zoro (late 2026)

Scope: (A) make the owner's iPhone ring or locate it from the desk assistant; (B) identify a song playing in the room and play it on Spotify. Research date: 2026-11-14. Items marked "unverified" come from background knowledge and no source fetched in this session confirmed them. They belong to the report writer's caution list.

## A1. Does Apple offer an official API for Find My / play sound?

### Takeaway
No official source found. Every documented programmatic route goes through the private iCloud web endpoints (pyicloud, Home Assistant's iCloud integration) using the owner's Apple Account password and 2FA. No sanctioned developer API turned up.

### Cited Findings
- Home Assistant's iCloud integration logs in with your regular Apple Account password plus a six-digit 2FA code from a trusted device or phone number. It is a "cloud polling" integration. — [Home Assistant iCloud docs](https://www.home-assistant.io/integrations/icloud)
- The maintained pyicloud package describes itself as a library for the iCloud web service. Its Find My service can "list devices and locate, ring, lock, or erase them". — [pyicloud on PyPI](https://pypi.org/project/pyicloud/)

### Inferences
- Since every route uses the web-session endpoints behind icloud.com, Apple can break it at any time and nothing in its terms allows it. Treat it as an unofficial integration.

### Gaps
- No Apple developer page was fetched that says outright "no Find My API". The "no official API" conclusion rests on the absence of one plus every integration using the private web API. Apple's Find My Network Accessory Program (unverified) is for accessory makers. It does not offer remote control of your own iPhone.

## A2. Unofficial routes: pyicloud, icloud.com/find in a browser, Home Assistant

### Takeaway
pyicloud is actively maintained in late 2026 through the timlaing fork (v2026.11.2, released 13 Nov 2026), and it supports ringing a device. Home Assistant wraps the same capability as `icloud.play_sound`, which rings even on mute or DND. Reliability is the weak point: forum reports describe play_sound breaking for months, and logins cause Apple sign-in prompts. The security cost is large. The same session that rings the phone can also lock it, put it in Lost Mode, or erase it.

### Cited Findings
- **pyicloud status:** the latest PyPI release is 2026.11.2 (13 Nov 2026), MIT-licensed, Python 3.10+, with one listed maintainer (timlaing). Releases carry GitHub Actions provenance attestations. — [PyPI pyicloud](https://pypi.org/project/pyicloud/)
- **Fork and docs:** the repo github.com/timlaing/pyicloud is a fork of picklepete/pyicloud with 813 commits, CI and Sonar badges, a CHANGELOG and a CalVer compatibility guide. A separate Authentication guide covers the 2SA/2FA flow, `pause_2fa`, China-mainland accounts and "long-running daemon settings". The CLI can keep the password in the system keyring. — [GitHub timlaing/pyicloud](https://github.com/timlaing/pyicloud)
- **Auth flow (older pyicloud docs):** check `api.requires_2fa` / `api.requires_2sa`, call `api.validate_2fa_code(code)`, then `api.trust_session()` if the session isn't trusted. `api.iphone.play_sound()` rings the device and takes an optional subject message. — [pyicloud README mirror (0.9.x, possibly outdated)](https://code.brothertec.eu/simono41/pyicloud/raw/tag/0.9.7/README.rst); [PyPI pyicloud older page](https://pypi.org/project/pyicloud/0.5.0/)
- **Apple's SRP login change:** an openHAB thread on the iCloud binding's auth failures says "the pyicloud python module has also solved this issue using srp". Someone reimplementing it reported "no helpful error messages and different srp variants". — [openHAB community thread](https://community.openhab.org/t/icloud-binding-authentication-problem/159739?page=5)
- **Session length:** a third-party summary says trusted sessions expire on Apple's interval, "currently about two months". This is secondary and unverified. — [coconote summary](https://coconote.app/notes/64acf50c-9649-4bee-a895-d772f3f59c16)
- **Home Assistant actions:** `icloud.play_sound` plays the Lost device sound and "the device rings even when it is set to Mute or Do not disturb". The integration also has `display_message`, `lost_device` (Lost Mode) and `update`. If it is misconfigured you get repeated Apple login alerts. Fix: tap "Don't Allow", then re-enter credentials. — [HA iCloud integration](https://www.home-assistant.io/integrations/icloud); [HA play_sound action](https://www.home-assistant.io/actions/icloud.play_sound/)
- **Reliability reports:** one HA user said play_sound "used to work but since last couple of months it is giving me error and has stopped working". A second said play_sound and message fail on Apple Watch but work on iPhone. — [HA community: Find My iPhone script](https://community.home-assistant.io/t/find-my-iphone-script/907442)
- **2026 regression:** a forum thread title reads "After upgrading to 2026.5.4 my iCloud integration no longer pops a auth request on my phone". It references GitHub issue #166833, "iCloud Core integration not working in new beta". — [HA community 2026.5.4 thread](https://community.home-assistant.io/t/after-upgrading-to-2026-5-4-my-icloud-integeration-no-longer-pops-a-auth-request-on-my-phone/1011886)
- **Older complaint (pre-2025, possibly outdated):** the integration keeps triggering Apple ID sign-in pop-ups on iOS devices. — [HA community thread (2020-era)](https://community.home-assistant.io/t/icloud-integration-keeps-popping-up-apple-id-sign-in-request-on-ios-devices/219007?page=2)

### Inferences
- **Security risk:** pyicloud's Find My service exposes lock and erase alongside ring ([PyPI](https://pypi.org/project/pyicloud/)). An agent holding a trusted iCloud session could, through prompt injection or a bug, wipe or lock the owner's only phone, or read its location and iCloud data. To limit this, expose only a single `ring_iphone` MCP tool that calls `play_sound`, never ship erase or lock to the model, and keep the session cookie on the server outside Hermes' reach. Even so, the session file itself is a full-account credential at rest on a cloud droplet.
- **icloud.com/find in the agent's Chrome:** this would need the owner's real Apple Account signed into a browser the agent controls. That is the same exposure as pyicloud, plus browser automation that breaks easily. The Chrome is signed in to an *alt* Google account, so it has no Apple session. Not recommended.
- **Datacenter login:** logging in from a datacenter IP in Bangalore may trigger extra Apple security friction. Not verified.
- **Effort:** low (an hour or so to wire up pyicloud). Upkeep is moderate: re-running 2FA every time the session expires (reportedly about every 2 months) and fixing breakage when Apple changes its endpoints.

### Gaps
- No primary source on exactly how long a trusted session lasts in 2026, or whether Apple's 2024–2026 auth changes still break pyicloud. The PyPI and GitHub pages didn't state this, and I didn't fetch the Authentication guide.
- Exact method names in the 2026 fork (`play_sound` vs. something renamed) weren't confirmed in the fetched README.
- Whether Advanced Data Protection blocks Find My web control wasn't confirmed. HA's docs mention ADP only for Reminders.

## A3. Ringing the phone without Apple ID credentials

### Takeaway
The cheapest, safest and most robust option is a phone call to the iPhone from a calling API, with **Emergency Bypass** set on that caller's contact card so it rings through Focus. An Indian individual can't easily get a domestic Indian caller number: Plivo India numbers are for India-registered businesses only, and Exotel requires TRAI KYC. A Twilio international number calling the Indian mobile costs about $0.05/min. A Pushover "emergency" (priority 2) Critical Alert is the second-best option. It is the only route found that sounds even with the hardware Silent switch on.

### Cited Findings
- **Twilio pricing:** calls to India mobiles cost $0.0496/min. Calls to India landlines and major cities cost $0.0699/min. International numbers start at $1.15/mo. The page gives no India-specific number price or regulatory notes. — [Twilio India voice pricing](https://www.twilio.com/en-us/voice/pricing/in)
- **Third-party Twilio figures conflict:** quoted rates range from about $0.0075–0.0085/min to ₹1.20/min. These look dated or unofficial. Trust the official page. — [edesy Twilio pricing](https://edesy.in/ai-voice-assistant/compare/twilio-pricing)
- **Plivo India rules:**
  - Only India-registered businesses can rent Indian numbers or make domestic calls in India, and KYC comes first.
  - Businesses outside India "must use international routes", billed at international rates with a US/international Caller ID.
  - "Both legs of a call must originate and terminate within India" on domestic routes.
  - Cold calling is prohibited. The 140 series is for promotional calls and 160 for BFSI.
  — [Plivo India calling docs](https://docs.plivo.com/docs/voice/concepts/india-calling)
- **Plivo India rates (secondary):** a third-party blog puts them at ₹0.38/min and ₹200/mo for a number (checked Oct 2026). Not verified on Plivo's rate card. — [caller.digital](https://caller.digital/blog/twilio-alternatives-india-2026)
- **Exotel:** KYC is "a mandatory verification process required by Indian telecom regulations (TRAI) before you can use Exotel services in production". Trial accounts get a limited number of outbound minutes and no production ExoPhones. — [Exotel KYC FAQ](https://developer.exotel.com/docs/faqs/account-setup)
- **Emergency Bypass setup:** Contacts → contact → Edit → Ringtone → turn on Emergency Bypass. "Sounds and vibrations will come through even when all other notifications have been silenced". — [Apple: Allow or silence notifications for a Focus](https://support.apple.com/en-mn/guide/iphone/iph21d43af5b/ios)
- **Silent switch caveat:** with Silent mode on, iPhone "doesn't ring or play alerts or other sound effects (but iPhone may still vibrate)". Apple's pages don't clearly state that Emergency Bypass overrides the hardware Silent mode. — [Apple: Silence iPhone](https://support.apple.com/guide/iphone/silence-iphone-iph81c7fd7d1/ios)
- **Pushover Critical Alerts:**
  - Pushover added Critical Alerts for iOS in 2020. They are off by default and need a one-time iOS approval dialog.
  - Because they bypass the mute switch, they play at a volume set in Pushover rather than the device volume.
  — [Pushover blog (2020, possibly outdated)](https://blog.pushover.net/posts/2020/2/ios-critical-alerts)
- **Pushover split setting:** newer releases split the setting into separate toggles for high (1) and emergency (2) priority. — [Pushover support i148](https://support.pushover.net/i148-option-to-have-critical-alerts-on-ios-for-emergency-priority-messages-only-not-high-priority-and-emergency-priority-as-it-is-now)
- **Pushover issues:** reported problems include P2 critical alerts ignoring quiet hours and P2 failures to iPhone. — [Pushover support i310](https://support.pushover.net/i310-critical-alerts-sounding-through-pushover-quiet-hours-despite-override); [UDI forum](https://forum.universal-devices.com/topic/46484-priority-2-pushover-alerts-fail-to-iphone)
- **Pushsafer:** a similar service that also supports iOS Critical Alerts. — [Pushsafer critical alerts](https://pushsafer.com/en/critical-alerts)

### Inferences
- **Option 1: Twilio call (recommended baseline)**
  - Buy a cheap Twilio number (US or other international) and call the iPhone through the REST API with a short TwiML ("Zoro is looking for you"). Save that number as a contact "Zoro" with Emergency Bypass on.
  - **Cost:** roughly $1.15/mo for the number plus about $0.05 per ring of a minute or less, so under $2/mo for a hobby. Twilio account verification for India destinations and geo-permissions need checking.
  - **Security risk:** minimal, since the agent only gets "call this one hard-coded number".
  - **Reliability:** high. Calls work through Focus when the contact is bypassed, but the hardware Silent switch probably only gives a vibration.
  - **Risk:** international calls to Indian mobiles can arrive with odd or blank caller IDs, or be filtered as spam by carriers or the iOS "Silence Unknown Callers" setting. Saving the exact incoming number as a contact mitigates the iOS side. Unverified.
- **Option 2: Pushover emergency priority (P2)**
  - One-time app purchase (price not verified in this session). The API call is one HTTP POST.
  - It sounds as a Critical Alert even when silenced or in Focus, and repeats until acknowledged.
  - **Security risk:** minimal.
  - **Best "find it in the couch" behaviour** because it bypasses the Silent switch.
- **Option 3: pyicloud play_sound.** Strongest ring (the Lost-device sound, works on mute or DND) but the highest security risk and upkeep (see A2).
- **Telegram bot call:** not viable as far as known. The Bot API has no method to place voice calls. Unverified in this session, see Gaps. A user-account client (MTProto userbot, e.g. pyrogram plus a VoIP library) could call, but that needs a second Telegram user account and is fragile.
- **iOS Shortcuts automations:** no trigger found that lets an outside server make the iPhone ring on demand. Personal automations fire on device events, so they're not a remote trigger. Unverified.
- **Apple Watch "Ping iPhone":** only works from the owner's own Watch. It isn't a remote API, so it doesn't help Zoro.
- **Exotel/Plivo domestic numbers:** they'd give an Indian caller ID (better deliverability) but need business registration or KYC. That's overkill for one personal ring.
- **Most practical for a hobby project:** Pushover P2 Critical Alert as the default "ring my phone", with a Twilio call as a fallback or second channel. Keep pyicloud out unless real location data is needed, and if it is used, expose only the ring call.

### Gaps
- Didn't find an Apple statement on whether Emergency Bypass overrides the hardware Silent switch. Apple's wording suggests it does not; only vibration is assured.
- No primary source on Telegram Bot API voice calls (bots can't call, per background knowledge).
- No source on ntfy's iOS Critical Alert support. Critical Alerts need Apple's restricted entitlement (`com.apple.developer.usernotifications.critical-alerts`), which Apple grants only on request (unverified).
- Twilio's verification and geo-permission requirements for dialling India from a new account weren't checked. Neither were TRAI rules on international CLI shown to Indian subscribers.
- Pushover's current one-time price wasn't fetched.

## B1. Song identification APIs (2026)

### Takeaway
AudD is the simplest paid API: 300 free requests, then $5/mo for 1,000, takes up to about 12 s of audio, and can return Spotify IDs directly. ACRCloud is the stronger engine and the only one confirmed to support **humming / cover** recognition. It has a 14-day free trial, and pricing sits behind a login. shazamio is an unofficial, reverse-engineered Shazam client, so it's free but carries ToS and breakage risk. Gemini can be prompted with audio but has no documented song-ID feature, and reports call it weaker than dedicated fingerprinting.

### Cited Findings
- **AudD pricing:**
  - 300 free requests with no card.
  - $5/mo includes 1,000 requests, plus $5 per extra 1,000.
  - Larger tiers: $450 for 100k, $850 for 200k, $1,800 for 500k.
  - The FAQ cites about $2 per 1,000 at scale.
  — [AudD](https://audd.io/)
- **AudD input and output:**
  - The standard endpoint analyses up to about 12 seconds of audio, and the app guidance says "a few seconds" is enough.
  - `return=apple_music,spotify` (also deezer, musicbrainz) returns provider IDs and links.
  - ISRC/UPC are included on a "Startup plan or higher", and the enterprise endpoint returns ISRC, UPC and label.
  - Humming isn't mentioned.
  — [AudD](https://audd.io/)
- **ACRCloud trial:** 14 days after registration, open to all new users. Full pricing requires a login (the "ACRCloud Music bucket" and "3rd Party ID Integration" pages). — [ACRCloud docs: recognize music](https://docs.acrcloud.com/tutorials/recognize-music); [ACRCloud contact](https://www.acrcloud.com/contact)
- **ACRCloud input and engines:**
  - The SDKs use 10 seconds of audio per recognition request.
  - The "Cover Song (humming) Identification" engine "detects covers, live performances, or humming" and can be combined with audio fingerprinting.
  — [ACRCloud docs](https://docs.acrcloud.com/tutorials/recognize-music)
- **ACRCloud metadata:** "3rd Party ID Integration" adds ISRC, UPC, and Spotify/Deezer/YouTube IDs. — [ACRCloud docs](https://docs.acrcloud.com/tutorials/recognize-music)
- **ACRCloud pricing (third-party view):** per-recognition metering, with prices not published. — [apis.io ACRCloud plans](https://apis.io/plans/acrcloud/acrcloud-plans-pricing/)
- **shazamio:**
  - A "free asynchronous library from reverse engineered Shazam API" (Python, asyncio/aiohttp).
  - Core recognition moved to a Rust module (shazamio_core), and `recognize_song` is deprecated.
  - The cached org page shows the last update as Oct 29, 2024, which is probably stale and may not reflect 2026.
  - Issue tracker: 47 issues and 32 PRs, including install failures on macOS.
  — [shazamio GitHub](https://github.com/shazamio/ShazamIO); [safetycli changelog](https://data.safetycli.com/changelogs/shazamio); [ecosyste.ms issues](https://issues.ecosyste.ms/hosts/GitHub/repositories/dotX12%2FShazamIO)
- **Gemini API:** audio understanding takes audio files plus a text prompt, and files over 20 MB go through the Files API. There is no dedicated song-recognition endpoint. — [Gemini API audio docs](https://ai.google.dev/gemini-api/docs/interactions/audio)
- **Gemini consumer app:**
  - Gemini on Android gained song search, but it hands off to Google's Song Search rather than staying in the app. — [getcoai](https://about.getcoai.com/news/google-adds-song-identification-to-gemini-but-kicks-users-out-of-the-app)
  - A hands-on tester found it weaker than Google Song Search, with accuracy improving on longer clips. — [ccstartup](https://ccstartup.com/blog/?p=320668)
  - A May 2026 blog tested LLM-based song ID from lyrics or description. — [Raymond Camden 2026-05-13](https://www.raymondcamden.com/2026/05/13/what-was-that-song-the-one-with-the-words)
- **Mureka:** sells a recognize-song API claiming short or partial samples work. This is vendor marketing only. — [eachlabs Mureka](https://www.eachlabs.ai/mureka/mureka/mureka-recognize-song/llms.txt)

### Inferences
- **For Zoro:** the Android desk device records about 10–12 s of room audio after "what's this song". The FastAPI server sends it to AudD, or to ACRCloud if humming matters.
  - Hobby cost is effectively $0 (300 free AudD calls), or $5/mo for 1,000.
  - Likely latency is about 10–12 s of capture plus a 1–3 s API round trip. The round-trip figure isn't sourced.
- **Noisy rooms:** fingerprinting services are designed for this. No independent accuracy numbers were found.
- **Gemini or Claude:** an LLM given raw audio can't do reliable fingerprint matching, so use it only as a fallback (e.g. "they sang 'xyz'", then lyric search). Claude Haiku is the agent's model and isn't used for audio here.
- **shazamio:** fine for a personal hack (free, high accuracy since it's Shazam's backend). It is unsanctioned, though: if Shazam changes its endpoints or blocks datacenter IPs, the feature dies without notice.
- **ShazamKit (unverified):** Apple's official ShazamKit has an Android SDK that needs an Apple Developer token. It could run on the Android desk device and is the sanctioned way to use Shazam's catalogue. Worth checking. Not verified in this session.
- **AcoustID / Chromaprint:** identifies exact digital recordings (file tagging), not mic-captured room audio. Not suitable. Not re-verified in this session.

### Gaps
- No published ACRCloud price per 1,000 requests, since it's behind a login.
- No independent benchmarks of accuracy in noisy rooms or latency for any service.
- AudD humming support isn't stated, so treat it as unsupported.
- shazamio's real 2026 commit and release activity wasn't confirmed.
- ShazamKit-for-Android availability, requirements and pricing weren't fetched.

## B2. Playing the identified track on Spotify, and 2025–2026 API restrictions

### Takeaway
It works for a single-user app, but Spotify tightened Development Mode heavily:
- the app owner must have Premium
- one Development Mode Client ID per developer
- at most 5 allowlisted users
- search `limit` capped at 10
- many batch, browse and other-user endpoints removed (Feb 11 for new apps, Mar 9 2026 for existing ones)

Extended Quota is closed to individuals: since May 15 2025 it's organisations only, with 250k+ MAU. For Zoro (one user, Premium), the best path is to take the Spotify track ID from AudD/ACRCloud directly and call the playback endpoint. Fall back to searching by ISRC or title + artist with limit 1–5.

### Cited Findings
- **Development Mode rules:** up to 5 authenticated users, each allowlisted. "The app owner must have a Spotify Premium account for apps in development mode to function". Users not on the allowlist get 403. Exceeding quota returns 429 `QUOTA_EXCEEDED`. — [Spotify quota modes](https://developer.spotify.com/documentation/web-api/concepts/quota-modes)
- **Extended Quota eligibility:** "as of May 15th 2025, Spotify only accepts applications from organizations (not individuals)". It requires a registered business, a launched service, 250k+ MAU, and availability in key markets. Review takes up to six weeks. — [Spotify quota modes](https://developer.spotify.com/documentation/web-api/concepts/quota-modes); [Spotify blog 2025-04-15](https://developer.spotify.com/blog/2025-04-15-updating-the-criteria-for-web-api-extended-access)
- **February 2026 announcement:** Development Mode needs Premium, each developer gets one Development Mode Client ID, each Client ID has up to five users, and fewer endpoints are supported. It took effect Feb 11 2026 for new Client IDs and Mar 9 2026 for existing ones. — [Spotify blog 2026-02-06](https://developer.spotify.com/blog/2026-02-06-update-on-developer-access-and-platform-security)
- **Migration guide:**
  - **Removed:** batch `GET /tracks`, `/albums`, `/artists`; `/browse/new-releases`; categories; `/artists/{id}/top-tracks`; `GET /users/{id}`; type-specific library save endpoints (replaced by `/me/library`); `/playlists/{id}/tracks` (replaced by `/items`).
  - **Search:** max `limit` drops from 50 to 10 and the default from 20 to 5.
  - **Playback:** Start/Resume Playback and Currently Playing aren't in the removed list.
  — [Spotify Feb 2026 migration guide](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide)
- **Premium lapse:** the app stops working if the owner's Premium lapses and resumes on resubscribing. — reported in search summary of the [migration guide](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide)
- **July 23 2026 update (third-party, single source):** reportedly raised the limit to 25 Client IDs per developer and moved to a shared per-account quota. — [vorplabs Spotify API changes](https://vorplabs.com/agent-tools/spotify-api-changes)
- **Exemption (forum claim):** Extended Quota apps are exempt from the Feb 2026 Dev Mode restrictions. — [Spotify community thread](https://community.spotify.com/t5/Spotify-for-Developers/February-2026-Spotify-for-Developers-update-thread/m-p/7332239/highlight/true)
- **Recognition-side Spotify IDs:** AudD (`return=spotify`) and ACRCloud ("3rd Party ID Integration") both return Spotify track IDs, so a search call can often be skipped. — [AudD](https://audd.io/); [ACRCloud docs](https://docs.acrcloud.com/tutorials/recognize-music)

### Inferences
- **Zoro already controls Spotify,** so it's presumably already a Development Mode app owned by a Premium account. Adding song-ID → play takes no new Spotify permissions. Pipeline:
  1. Recognize the song and get the Spotify track ID.
  2. `PUT /me/player/play` with `uris: ["spotify:track:<id>"]`.
  3. If there's no ID, search with `q=isrc:<ISRC>&type=track&limit=1`, or `track:<title> artist:<artist>`.
- **ISRC field filter** in search `q` is unverified: the migration guide doesn't mention it either way.
- **Indian catalogue:** the Spotify ID returned by AudD/ACRCloud may point to a version unavailable in the IN market. Searching by ISRC with `market=IN`, or "from_token", would get a playable version (unverified).
- **Ops risk:** if the owner's Premium lapses, all Spotify features in Zoro stop, not just this one.
- **Effort:** about half a day: a mic capture endpoint, the recognition API call, and reuse of the existing Spotify play tool.

### Gaps
- No official full list of endpoints still available in Development Mode after March 2026 was fetched. Playback and currently-playing are presumed available, since they're absent from the removed list.
- The July 2026 Client-ID and quota change is single-source and unconfirmed by Spotify.
- `isrc:` search-filter support and its behaviour under the new limit=10 cap weren't verified in this session.
