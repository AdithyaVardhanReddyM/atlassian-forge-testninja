#!/bin/zsh
# front.sh: bring Chrome to the front and report the frontmost app (must be Google Chrome before a take)
osascript -e 'tell application "Google Chrome" to activate' >/dev/null 2>&1
sleep 1
osascript -e 'tell application "System Events" to get name of first process whose frontmost is true'
