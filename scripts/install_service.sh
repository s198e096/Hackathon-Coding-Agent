#!/bin/zsh
# Run the Dilution Watchdog agents in the background: starts at login, restarts if it crashes,
# keeps the Mac from idle-sleeping while it runs. Undo with scripts/uninstall_service.sh
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="com.dilutionwatchdog.agents"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

[[ -f "$ROOT/.env" ]] || { echo "Missing $ROOT/.env: cp .env.example .env, fill it in, chmod 600 .env"; exit 1; }
chmod 600 "$ROOT/.env"
grep -q '^ASI_ONE_API_KEY=..*' "$ROOT/.env" || echo "Note: ASI_ONE_API_KEY is empty in .env (agents will run rules-only)."

if pgrep -f "run_agents.py" >/dev/null; then
  echo "run_agents.py is already running (probably in a terminal). Stop it with Ctrl+C first, then rerun this."
  exit 1
fi

mkdir -p "$HOME/Library/LaunchAgents" "$ROOT/data"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>/usr/bin/caffeinate</string><string>-i</string>
    <string>$ROOT/.venv/bin/python</string><string>$ROOT/run_agents.py</string>
  </array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>$ROOT/data/service.log</string>
  <key>StandardErrorPath</key><string>$ROOT/data/service.log</string>
</dict></plist>
PL

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Started. Logs: tail -f '$ROOT/data/service.log'"
echo "Dashboard: http://127.0.0.1:8765   Stop for good: scripts/uninstall_service.sh"
sleep 8
tail -n 15 "$ROOT/data/service.log"
