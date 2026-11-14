# Getting a WORK Google Workspace calendar (and email) into a personal AI assistant without direct Workspace access

Research date: 2026-11-14. 17 tool calls. Primary Google pages fetched were "Last updated 2026-11-10" (calendar admin). Note that support.google.com/a/* now 301-redirects to knowledge.workspace.google.com/*.

## 1. Calendar: sharing the Workspace calendar to a personal Gmail account (external sharing levels, defaults, what the viewer sees)

### Takeaway
Workspace admins set a cap on how much a user can share outside the domain. There are four levels, from "free/busy only" up to "allow managing". A personal Gmail viewer gets event titles and details only if the admin allows "Share all information" externally. Under free/busy it sees opaque "busy" blocks, with no titles and no Meet links. Google's current admin page does not state the default external level for new tenants, so the user has to try sharing (or ask IT) to find out what their org allows.

### Cited Findings
- Admin path: Admin console > Apps > Google Workspace > Calendar > Sharing settings. The external sharing options for primary calendars are: "Only free/busy information (hide event details)", "Share all information, but outsiders cannot change calendars", "Share all information, and outsiders can change calendars", and "Share all information, and allow managing of calendars". — [Set Google Calendar sharing options (Workspace Admin Help, updated 2026-11-10)](https://knowledge.workspace.google.com/admin/calendar/set-google-calendar-sharing-options)
- Free/busy lets outsiders "Check when your calendar is booked and when it has free time, but not the names or details of your events." — [Workspace Admin Help](https://knowledge.workspace.google.com/admin/calendar/set-google-calendar-sharing-options)
- "Share all information, but outsiders cannot change calendars" shows "details for all events except those marked as private." The "can change" level also shows private events and allows editing and deleting. — [Workspace Admin Help](https://knowledge.workspace.google.com/admin/calendar/set-google-calendar-sharing-options)
- Once external sharing is limited, "users can't exceed these limits when sharing individual events." If the org is limited to free/busy and a calendar is shared externally, outsiders "will only see events as 'busy'". Lowering the level can remove access outsiders already had. Changes can take up to 24 hours. — [Workspace Admin Help](https://knowledge.workspace.google.com/admin/calendar/set-google-calendar-sharing-options); search-summary of the same page via [support.google.com/a/answer/60765](https://support.google.com/a/answer/60765)
- The admin page documents a configurable default for *internal* sharing (No sharing / Free/busy / Share all information), which applies "if a user doesn't customize their own calendar settings". It does not name the factory default for *external* sharing. — [Workspace Admin Help](https://knowledge.workspace.google.com/admin/calendar/set-google-calendar-sharing-options)
- A third-party training module (Salesforce Trailhead) says internal "Share all information" is the default for new users. This is a secondary source, and it covers internal sharing only. — [Trailhead: Manage Google Calendar](https://trailhead.salesforce.com/content/learn/modules/google-workspace-service-management/manage-google-calendar)
- External sharing for secondary calendars is set separately (Calendar > General), with the same options, and cannot be set per OU. — [Workspace Admin Help](https://knowledge.workspace.google.com/admin/calendar/set-google-calendar-sharing-options)

### Inferences
- Free/busy alone **can** support a basic "you have something starting in 5 minutes" reminder. The busy blocks still carry start and end times, so a server that can read them (for example, the personal account's view of the shared calendar via the Calendar API or the browser) knows when a block begins. It **cannot** say what the meeting is, give the Meet link, or tell a real call from a focus-time block, an OOO block or a personal hold. Tentative or declined invites may also show as busy or not, depending on how Google renders them (not verified).
- Meet links and titles reach an external viewer only at "Share all information" or above. Even then, events the user marks private stay hidden at the "cannot change" level.
- Sharing a work calendar to a personal account at full detail is itself an external disclosure of meeting titles, attendees and descriptions. At a fintech, these can include customer, deal or MNPI-adjacent information (see section 5).

### Gaps
- No authoritative source found for the factory-default *external* sharing level for new Workspace tenants. It was historically believed to be free/busy, but this is unconfirmed here. The user should test by sharing to the personal account and seeing which options are greyed out.
- I did not verify exactly how free/busy renders for an external viewer: whether a bare "busy" block in the UI or API shows tentative events, all-day events, or working-location entries.

## 2. Calendar: "Secret address in iCal format" (ICS URL) for Workspace users, and server polling

### Takeaway
The Secret Address exists for Workspace users. Google says it may be missing if "your admin might've changed the sharing settings". A vendor guide says it appears only once the admin's external sharing level is set to a "Share all information" option, so in an org capped at free/busy, expect it to be absent. Where it exists, it is a full-detail, read-only ICS feed that a server can poll directly (any interval it likes). Google Calendar's own *subscription* to ICS feeds is slow (commonly cited 8-24 h), so Zoro should fetch the URL itself rather than subscribe via the personal Google Calendar.

### Cited Findings
- Location: Calendar Settings > Settings for my calendars > [calendar] > Integrate calendar > "Secret address in iCal format". It gives a view-only link. "Only you should know the Secret Address... Do not share this address with other people." It can be reset to invalidate old links. — [Google Calendar Help: Sync your calendar with computer programs](https://support.google.com/calendar/answer/37648)
- For org accounts: "your admin might've changed the sharing settings for your calendar. If you can't find the Secret Address, ask your admin for help." — [Google Calendar Help](https://support.google.com/calendar/answer/37648)
- Secondary (vendor) source: the Private Address (iCal/XML) links appear for end users only after the admin changes the external sharing default to an option that shares all information with outsiders. — [Bookem help: Enable Private iCal Addresses for Google Workspace Calendars](https://bookem.com/help/enable-private-ical-addresses-for-google-workspace-calendars) (undated; treat as secondary)
- Google Calendar's refresh of subscribed ICS feeds is not documented by Google. Third-party sources put it at roughly 8-24 h, with outliers of 4-24 h and 24-48 h, and no manual refresh. — [usecarly blog](https://usecarly.com/blog/google-calendar-ics-refresh-rate/); [nocal.app](https://nocal.app/help/ics-and-subscriptions/why-subscribed-calendars-dont-update-instantly); [Cheqroom help](https://help.cheqroom.com/en/articles/1000547-how-often-does-google-update-its-calendar-feeds) (all secondary, they disagree)

### Inferences
- If the Secret Address is available, it is the simplest technical route. A cron on the droplet `GET`s the ICS every few minutes, parses VEVENTs (titles, times, and usually the Meet link in the description or conference fields), and schedules the reminders. No Google login or browser is needed.
- But the Secret Address is a bearer credential to the full work calendar, stored on a third-party droplet. Anyone with the URL reads everything, and corporate security would likely see it the same way as sharing the calendar externally at full detail. The fact that admins gate it through the external sharing level signals that the org decides this, not the user.
- Polling frequency for a direct fetch is set by the client. Google may rate-limit very aggressive polling (not verified). Every 5-15 min is a reasonable guess.

### Gaps
- No first-party Google statement found that explicitly ties Secret Address availability to the external sharing level. That link comes only from a vendor guide plus Google's vague "admin might've changed sharing settings".
- Whether the ICS feed includes Meet links or conferenceData for Workspace events was not verified from a source.

## 3. Other calendar routes: invite forwarding, email notifications, Apps Script webhook, phone-side calendar

### Takeaway
Apps Script running inside the Workspace account can read the user's own calendar and push only "next meeting at HH:MM, title, Meet link" to a webhook. This is often technically allowed by default: the URL allowlist is optional, and "If an allowlist is not established, no URLs will be restricted". It is still a user-created data egress, though, visible in Drive audit logs and blockable by admins. A phone-side source (the work calendar already synced to the user's phone, with the phone's own reminders) needs no data to leave the corporate boundary and is the lowest-risk option. Forwarding only invitation emails is possible with a Gmail filter, but it misses updates, cancellations and events created elsewhere.

### Cited Findings
- Workspace admins can restrict which external URLs Apps Script (UrlFetchApp) and Sheets IMPORT functions reach. The setting is Apps > Google Workspace > Drive and Docs > Features and Applications > "Importing and fetching from URLs". "If an allowlist is not established, no URLs will be restricted"; non-allowlisted calls return an error. — [Workspace Admin Help: Allow only certain external connections for Apps Script and Sheets](https://knowledge.workspace.google.com/admin/drive/allow-only-certain-external-connections-for-apps-script-and-sheets)
- The feature launched July 2024 for Business Plus, Enterprise Standard/Plus, Enterprise Essentials Plus and Education Standard/Plus, along with audit logs of the URLs Apps Script and Sheets fetch (Drive log events). Older than 2025: launch post, but the current admin page above still documents it. — [Workspace Updates blog, July 2024](https://workspaceupdates.googleblog.com/2024/07/allowlist-and-audit-logs-for-urls-from-google-sheets-google-apps-script.html)
- Script projects can also declare `urlFetchWhitelist` in `appsscript.json`. It is required for versioned deployments, optional for test deployments, and takes https prefixes only. — [Apps Script docs: Allowlist URLs](https://developers.google.com/apps-script/manifest/allowlist-url)
- Gmail filters can forward only messages matching criteria (e.g., invitations), instead of all mail. — [Gmail Help: Automatically forward Gmail messages](https://support.google.com/mail/answer/10957)

### Inferences
- Apps Script pattern: a time-driven trigger every 5-10 min calls `CalendarApp.getDefaultCalendar().getEvents(now, now+2h)` and `UrlFetchApp.fetch(zoroWebhook, {payload: minimal JSON})`. Sending only start time plus a short label (or even just "meeting at 14:00") keeps titles and attendees inside Workspace. It is still policy-sensitive: IT will see Drive audit events for the external URL, and some orgs block Apps Script or third-party OAuth entirely.
- Invite-email forwarding (a filter on `invite.ics` / "Invitation:" subjects to the personal Gmail) gives titles and Meet links per invite. It misses edits, recurring-series changes, events the user creates, and events added by assistants. It is also auto-forwarding work email (see section 4), so the admin setting and policy still apply.
- Google Calendar "notifications by email" go to the account's own (work) address, so on their own they don't help without forwarding. Not verified against a source.
- Phone-side option: if the work calendar is already on the user's iPhone or Android phone through the company-approved app or MDM, the phone's native alerts, or a phone-side shortcut that sends Zoro only "meeting in 5 min" with no content, keep the data on a managed device. This is the least compliance-sensitive path. On iOS, automation on calendar events is limited, so a Shortcut would need a time-based automation that reads "next event". Feasibility not verified.

### Gaps
- No source checked on whether Workspace admins can disable Apps Script entirely for users or block it via API controls by default. My belief: it is controllable through API Controls / app access settings, but this is unverified.
- No source on Google Calendar email notification behavior for external addresses, or on iOS Shortcuts calendar triggers as of 2026.

## 4. Email: Gmail auto-forwarding in Workspace (admin setting, default, verification, filters, banner, admin visibility)

### Takeaway
"Allow users to automatically forward incoming email" is **on by default**, and admins can restrict it to internal addresses only or turn it off. When it is allowed, the user verifies the external address by clicking a link sent to it, and Gmail shows a "You are forwarding your email to..." notice for the first week. Out-of-domain forwarding generates a specific login audit event (`email_forwarding_out_of_domain`) that common SIEM and detection rules flag as a data-exfiltration indicator (MITRE T1114.003). The security team can see it even if no one is notified automatically.

### Cited Findings
- Admin setting: Gmail > End User Access > Automatic forwarding > "Allow users to automatically forward incoming email". "The option is on by default." When on, admins can allow forwarding to any address or to "internal email addresses only". When off, "the forwarding option isn't available in Gmail settings." Spam isn't forwarded. Admins can check forwarded messages with Email Log Search. — [Workspace Admin Help: Let users automatically forward their own Gmail emails](https://knowledge.workspace.google.com/admin/gmail/let-users-automatically-forward-their-own-gmail-emails)
- The admin page does not say what happens to forwarding that already exists when the setting is turned off, and does not mention alerts. — [same](https://knowledge.workspace.google.com/admin/gmail/let-users-automatically-forward-their-own-gmail-emails)
- User flow: add the forwarding address, then "A verification message is sent to the forwarding email address". Click the link, refresh, enable. Notice: "You are forwarding your email to [address]" for the first week. Filter-based forwarding shows "...and your filters are also forwarding some of your email" for the first week. To forward only some messages, turn off automatic forwarding and create a filter, one filter per destination. — [Gmail Help: Automatically forward Gmail messages](https://support.google.com/mail/answer/10957)
- `email_forwarding_out_of_domain` is a Workspace login-audit event for a user setting up forwarding outside the domain. Sigma, Datadog and Palo Alto Cortex ship default detection rules on it, mapped to MITRE ATT&CK T1114.003. — [Sigma rule via detection.fyi](https://detection.fyi/sigmahq/sigma/cloud/gcp/gworkspace/login/gcp_gworkspace_out_of_domain_email_forwarding/); [Datadog default rule](https://docs.datadoghq.com/security/default_rules/gsuite-forwarding-email-non-workspace-domain/); [Palo Alto Cortex XDR alert](https://docs-cortex.paloaltonetworks.com/r/Cortex-XDR/Cortex-XDR-Analytics-Alert-Reference-by-Alert-name/A-mail-forwarding-rule-was-configured-in-Google-Workspace)
- Workspace activity and reporting rules can alert on log events after the fact (they can't block). Alert center alerts are on by default for a reporting rule an admin creates. — [Workspace Admin Help: Create and manage activity rules](https://support.google.com/a/answer/9275024); [Create and manage reporting rules](https://knowledge.workspace.google.com/admin/reports/create-and-manage-reporting-rules)

### Inferences
- Technically, "forward all work mail to personal Gmail" will work at many companies, since the default is on. But a security-conscious fintech is likely to have set "internal only" or off. Even if it hasn't, the out-of-domain forwarding event is a standard detection, so the security team may well see it and ask about it.
- Narrower option: a filter forwarding only calendar invitations (or a handful of senders) cuts the data exposure a lot, but it is still out-of-domain forwarding and produces the same kind of audit trail.

### Gaps
- No Google-documented built-in alert-center alert that fires automatically on user out-of-domain forwarding was found. Detection depends on whether the org built a rule or uses a SIEM.
- The behavior of existing forwards when an admin later disables forwarding was not documented on the fetched page.

## 5. Risk and compliance: company policy, DLP, SEC/FINRA recordkeeping, AI-agent prompt injection, and what a careful employee should do

### Takeaway
At a US fintech or social-investing company, especially one with a broker-dealer or adviser affiliate, moving work email to a personal account is the exact pattern behind years of "off-channel communications" enforcement under SEC Rule 17a-4 and FINRA Rule 4511. Individuals have been fined and suspended for using personal email for business. On top of that, giving the mail to an AI agent with a browser and its own credentials adds a documented prompt-injection exfiltration risk. The careful path: ask IT or security first, and prefer a design where no work content leaves Workspace (phone-side reminders, or at most free/busy or minimal start-time-only signals).

### Cited Findings
- FINRA treats Exchange Act Rule 17a-4(b)(4), FINRA Rule 4511 and Rule 2210(b)(4) as requiring member firms to preserve business-related communications, including off-channel ones. Older than 2025 (2024 report). — [FINRA 2024 Annual Regulatory Oversight Report: Books and Records](https://www.finra.org/rules-guidance/guidance/reports/2024-finra-annual-regulatory-oversight-report/books-and-records)
- A registered representative was fined $10,000 and suspended 45 days for conducting client business from a personal email account, which caused the firm's recordkeeping violations. — [Global Relay](https://www.globalrelay.com/resources/thought-leadership/10000-fine-continues-finras-off-channel-communications-crackdown) (vendor summary; check FINRA's disciplinary database)
- Other recordkeeping fines include $5,000 for failing to retain emails under FINRA rules and 17a-4, and $65,000 for multiple recordkeeping and Reg BI failures including off-channel use. A violation can also be charged under FINRA Rule 2010. — [Smarsh](https://smarsh.com/?p=577514); [Global Relay](https://www.globalrelay.com/?p=46328) (vendor summaries)
- Vendors report more than $3.5B in SEC and FINRA texting/off-channel fines since 2021. A law-firm update (March 2025) says large SEC off-channel sweeps appear to be winding down while FINRA individual cases continue. — [Jatheon, May 2026](https://jatheon.com/blog/finra-and-sec-texting-fines/); [Holland & Knight, Futures & Derivatives Law Report, March 2025](https://www.hklaw.com/-/media/files/insights/publications/2025/03/futures_derivatives_law_report_march.pdf)
- Prompt injection against email-reading agents is documented. In ShadowLeak (Radware, disclosed June 2025, patched by early August 2025), a crafted email made ChatGPT's Deep Research agent exfiltrate inbox data with zero clicks, using instructions hidden in the email HTML. — [Radware: ShadowLeak](https://www.radware.com/blog/threat-intelligence/shadowleak/)
- Agentic-browser hijacks through hidden page or email content (Brave's Comet research, CometJacking, and 2026 "PleaseFix" zero-click browser-agent hijacking) show that agents with the user's logged-in sessions can be steered into leaking email and calendar data. The problem is described as not solved. — [CSA Research Note: PleaseFix (2026)](https://labs.cloudsecurityalliance.org/research/csa-research-note-pleasefix-agentic-browser-exploits-2026032/); [The Hacker News, Feb 2026](https://thehackernews.com/expert-insights/2026/02/when-your-browser-becomes-attacker-ai.html)

### Inferences
- Even if the user isn't a registered rep, forwarding all work mail to a personal account and an AI droplet likely violates a typical acceptable-use or data-handling policy at a fintech. That covers customer PII, regulated communications, and possibly MNPI. If the firm has broker-dealer or RIA entities, it can create the firm's own books-and-records problems. Calendar titles and attendees are less sensitive than email, but still corporate data.
- Zoro-specific risk: Zoro's Chrome is signed in to the personal Gmail and reads that inbox. Anyone who emails the work address could then put instructions into Zoro's context via the forwarded mail. Zoro has tools (browser, Telegram, cron, report search), so a forwarded phishing or injection email could try to make it send data out. That widens the attack surface well beyond "reminders".
- Ranked options for the careful employee:
  1. Ask IT or security what is allowed, and say exactly what is needed: meeting start times plus join links for reminders.
  2. Phone-side reminders, or a phone-side relay of only "meeting in N min", with no work content leaving managed devices.
  3. External sharing at free/busy to the personal account. Zoro reminds "something starts at 14:00" without a title or link. Likely within default policy if the org permits external free/busy.
  4. Apps Script webhook sending only start times (and perhaps the Meet link), with IT's OK.
  5. Secret iCal address or full-detail sharing, only with explicit approval.
  6. Forwarding all work email: avoid. If anything, a narrow invite-only filter, and only with approval.

### Gaps
- Primary FINRA disciplinary orders for the cited individual cases were not fetched. Amounts come from vendor blogs.
- No source checked on how Google Workspace DLP rules (Gmail DLP) interact with auto-forwarding, e.g., whether DLP scans forwarded copies. Workspace DLP for Gmail exists, but its forwarding behavior is unverified here.
- I could not determine the user's company's actual regulatory status (broker-dealer or RIA affiliates) or its internal policy. Neither was searched, by design.
