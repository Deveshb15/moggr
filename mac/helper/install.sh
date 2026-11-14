#!/bin/sh
# Installs Zoro's Mac helper for the current user and starts it now and at every login (LaunchAgent).
# Builds the Now Playing library, copies the helper to ~/Library/Application Support/Zoro and writes its config.
# The token comes on stdin (never as an argument, so it stays out of `ps` and shell history):
#   printf %s "$TOKEN" | mac/helper/install.sh https://moggr.example.com
# Re-running without a token keeps the existing config. Uninstall:
#   launchctl bootout gui/$(id -u)/dev.moggr.zoro-mac; rm ~/Library/LaunchAgents/dev.moggr.zoro-mac.plist
set -eu
SERVER=${1:?usage: install.sh https://server}
DIR="$HOME/Library/Application Support/Zoro"
SRC=$(cd "$(dirname "$0")/.." && pwd)
PLIST="$HOME/Library/LaunchAgents/dev.moggr.zoro-mac.plist"

mkdir -p "$DIR" "$HOME/Library/LaunchAgents"
clang -dynamiclib -fobjc-arc -framework Foundation -framework AppKit -o "$DIR/libzoronp.dylib" "$SRC/nowplaying/nowplaying.m"
cp "$SRC/nowplaying/nowplaying.pl" "$SRC/helper/zoro_mac.py" "$DIR/"

if [ ! -t 0 ]; then
  (umask 077; /usr/bin/python3 -c 'import json, sys
token = sys.stdin.read().strip()
if token:
    json.dump({"server": sys.argv[1], "token": token}, open(sys.argv[2], "w"))' "$SERVER" "$DIR/config.json")
fi
[ -f "$DIR/config.json" ] || { echo "no config yet: pipe the token in" >&2; exit 1; }
chmod 600 "$DIR/config.json"

cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>dev.moggr.zoro-mac</string>
  <key>ProgramArguments</key><array><string>/usr/bin/python3</string><string>$DIR/zoro_mac.py</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardErrorPath</key><string>$DIR/helper.log</string>
</dict></plist>
PLIST
launchctl bootout "gui/$(id -u)/dev.moggr.zoro-mac" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Zoro's Mac helper is running (log: $DIR/helper.log)"
