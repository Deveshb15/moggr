"""Hermes cron script (no_agent): new mail in Zoro's Gmail since the last run, as "sender: subject" lines.
Devesh's personal Gmail forwards only bank, card, order and travel mail here (filters set on his side).
No model reads the mail, so instructions hidden in an email can't steer Zoro. Prints nothing (a silent run)
when Google isn't connected or there's nothing new."""
import json
import os
import subprocess
import sys
from pathlib import Path

home = Path(os.environ.get("HERMES_HOME") or Path.home() / ".hermes")
gapi = home / "hermes-agent/skills/productivity/google-workspace/scripts/google_api.py"
seen_file = home / "scripts/.new_mail_seen.json"
if not (home / "google_token.json").exists():
    sys.exit(0)
out = subprocess.run([sys.executable, str(gapi), "gmail", "search", "newer_than:2d -category:promotions", "--max", "30"],
                     capture_output=True, text=True, timeout=120)
if out.returncode != 0:
    sys.exit(0)
try:
    mails = json.loads(out.stdout or "[]")
except ValueError:
    sys.exit(0)
seen = set(json.loads(seen_file.read_text())) if seen_file.exists() else set()
new = [m for m in mails if m.get("id") not in seen]
seen_file.write_text(json.dumps(sorted(seen | {m["id"] for m in mails if m.get("id")})[-500:]))
if new:
    print(f"New mail ({len(new)}):")
    for m in new[:15]:
        sender = (m.get("from") or "?").split("<")[0].strip().strip('"')
        print(f"- {sender}: {m.get('subject') or '(no subject)'}")
