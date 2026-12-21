#!/bin/zsh
# Bring the Chrome tab whose URL contains $1 to the front, in a window sized so the page area is
# 1600x900 (16:9). Usage: stage.sh <url-part> [chrome-ui-height]
part="$1"; ui="${2:-143}"
osascript <<OSA
tell application "Google Chrome"
  repeat with w in windows
    set i to 0
    repeat with t in tabs of w
      set i to i + 1
      if URL of t contains "$part" then
        set active tab index of w to i
        set index of w to 1
        set bounds of w to {0, 34, 1600, 34 + 900 + $ui}
        activate
        return "ok " & i
      end if
    end repeat
  end repeat
  return "tab not found"
end tell
OSA
