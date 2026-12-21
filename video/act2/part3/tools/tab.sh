#!/bin/zsh
# tab.sh <part> [zoom-in|zoom-out|actual ...]: bring to the front the Chrome tab whose TITLE contains <part>
# (mark the tab first with document.title = '◆REC◆ ' + document.title), else whose URL contains it.
part="$1"; shift
osascript <<OSA
tell application "Google Chrome"
  set w to window 1
  set i to 0
  set found to 0
  repeat with t in tabs of w
    set i to i + 1
    if title of t contains "$part" then
      set found to i
      exit repeat
    end if
  end repeat
  if found is 0 then
    set i to 0
    repeat with t in tabs of w
      set i to i + 1
      if URL of t contains "$part" then
        set found to i
        exit repeat
      end if
    end repeat
  end if
  if found > 0 then set active tab index of w to found
  activate
  return (title of active tab of w) & " | " & (URL of active tab of w)
end tell
OSA
for a in "$@"; do
  case $a in zoom-in) m="Zoom In";; zoom-out) m="Zoom Out";; actual) m="Actual Size";; esac
  sleep 0.3; osascript -e "tell application \"System Events\" to tell process \"Google Chrome\" to click menu item \"$m\" of menu \"View\" of menu bar 1" >/dev/null
done
