#!/bin/zsh
# Stop the background agents and remove them from login startup.
LABEL="com.dilutionwatchdog.agents"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null && echo "Stopped." || echo "Wasn't running."
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist" && echo "Removed from login startup."
