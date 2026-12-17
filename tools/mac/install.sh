#!/bin/bash
# Installs the daily free Google Flights scan on this Mac.
#
#   bash tools/mac/install.sh            # install / update, daily at 08:00
#   bash tools/mac/install.sh 7 30       # custom time (hour minute, Mac's clock)
#   bash tools/mac/install.sh uninstall
#
# What it sets up:
#   ~/.flight-scanner/repo   dedicated clone (outside ~/Documents, which macOS
#                            blocks for background jobs), Python venv inside
#   ~/.flight-scanner/scan.log
#   ~/Library/LaunchAgents/com.flightscanner.google.plist  (launchd job; if the
#                            Mac is asleep at the set time it runs on wake)
# Pushes go over HTTPS with the GitHub CLI's login (gh auth git-credential).
set -euo pipefail

LABEL=com.flightscanner.google
HOME_DIR="$HOME/.flight-scanner"
REPO="$HOME_DIR/repo"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
URL=https://github.com/lezerito/flight-price-scanning.git

if [[ "${1:-}" == "uninstall" ]]; then
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Removed the launchd job. Delete $HOME_DIR yourself if you want."
  exit 0
fi
HOUR=${1:-8}
MINUTE=${2:-0}

GH=$(command -v gh || echo /opt/homebrew/bin/gh)
[[ -x "$GH" ]] || { echo "GitHub CLI (gh) not found — brew install gh && gh auth login"; exit 1; }
"$GH" auth status >/dev/null 2>&1 || { echo "Run: gh auth login"; exit 1; }

PY=""
for p in /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
         /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
  [[ -x "$p" ]] && { PY=$p; break; }
done
[[ -n "$PY" ]] || { echo "No python3 found"; exit 1; }

mkdir -p "$HOME_DIR"
if [[ ! -d "$REPO/.git" ]]; then
  git clone -q "$URL" "$REPO"
fi
git -C "$REPO" config credential.helper ""
git -C "$REPO" config --add credential.helper "!$GH auth git-credential"
git -C "$REPO" config user.name "flight-scanner-mac"
git -C "$REPO" config user.email "actions@users.noreply.github.com"
git -C "$REPO" pull -q --rebase

[[ -d "$REPO/.venv" ]] || "$PY" -m venv "$REPO/.venv"
"$REPO/.venv/bin/pip" install -q --disable-pip-version-check -r "$REPO/requirements.txt"

mkdir -p "$(dirname "$PLIST")"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$REPO/.venv/bin/python</string>
    <string>$REPO/tools/mac_google_scan.py</string>
  </array>
  <key>WorkingDirectory</key><string>$REPO</string>
  <key>StartCalendarInterval</key>
  <dict><key>Hour</key><integer>$HOUR</integer><key>Minute</key><integer>$MINUTE</integer></dict>
  <key>EnvironmentVariables</key>
  <dict><key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string></dict>
  <key>StandardOutPath</key><string>$HOME_DIR/scan.log</string>
  <key>StandardErrorPath</key><string>$HOME_DIR/scan.log</string>
</dict>
</plist>
EOF
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

printf 'Installed: daily at %02d:%02d (Mac clock).\n' "$HOUR" "$MINUTE"
echo "Run it now:   launchctl kickstart gui/$(id -u)/$LABEL"
echo "Log:          tail -f $HOME_DIR/scan.log"
echo "Uninstall:    bash $REPO/tools/mac/install.sh uninstall"
