#!/bin/bash
# Removes Dip'n'Dive from this Mac. Your history and transcripts in "~/Dip and Dive" are kept.
set -u
app="$HOME/Library/Application Support/Dip and Dive"; user="$HOME/Dip and Dive"; label="com.dipndive.helper"
echo; echo "This removes Dip'n'Dive, its sign-in to Codex and its saved web pages."
echo "Your history and transcripts in \"$user\" are kept. Claude and Codex themselves are not touched."
if [ "${1:-}" != "--yes" ]; then read -r -p "Remove it? Type yes: " answer; [ "$answer" = "yes" ] || { echo "Nothing was changed."; exit 0; }; fi
launchctl bootout "gui/$(id -u)/$label" 2>/dev/null; sleep 1
rm -f "$HOME/Library/LaunchAgents/$label.plist"
for part in app bin cache data env python; do rm -rf "${app:?}/$part"; done
rm -f "$app/config.json"; rmdir "$app" 2>/dev/null
rm -rf "${user:?}/Extension" "${user:?}/Queue"; rm -f "$user/Uninstall Dip and Dive.command"; rmdir "$user" 2>/dev/null
echo; echo "Removed. Last step: in Chrome, open chrome://extensions and click Remove under Dip'n'Dive."; echo
