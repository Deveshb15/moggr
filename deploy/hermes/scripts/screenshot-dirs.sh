#!/bin/sh
# Hermes refuses to send files from ~/.config, where browser-harness saves shot.png, but trusts
# ~/.hermes/browser_screenshots and resolves symlinks first. Runs before every gateway start so an
# update or a recreated dir can't quietly bring back undelivered screenshots.
S="$HOME/.hermes/browser_screenshots"
link() {
  src=$1 dst=$S/$2
  mkdir -p "$dst"
  [ -L "$src" ] && [ -d "$src" ] && return
  if [ -d "$src" ] && [ ! -L "$src" ]; then cp -a "$src"/. "$dst"/ && rm -rf "$src"; fi
  rm -f "$src"
  mkdir -p "$(dirname "$src")"
  ln -s "$dst" "$src"
}
link "$HOME/.config/browser-harness/tmp" bh-config
link "$HOME/.hermes/bot-desktop/xdg/browser-harness/tmp" bh-xdg
