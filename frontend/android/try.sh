#!/usr/bin/env bash
# Installs a release build on the phone that adb sees, and checks that it opens, asks for a server, says when it can't
# reach one, and offers its widgets: try.sh <Harbour.apk>. Pictures go in shots/.
set -euo pipefail
id=app.harbour.android
widgets=7
mkdir -p shots

screen() { adb exec-out uiautomator dump /dev/tty 2>/dev/null || true; }
shot() { adb exec-out screencap -p >"shots/$1.png"; }
sees() {
  for _ in $(seq 45); do
    if screen | grep -qF "$1"; then echo "Shows: $1"; return; fi
    sleep 2
  done
  shot missing
  echo "Never showed: $1"; screen; adb logcat -d -b crash
  exit 1
}
tap() {
  local at
  at=$(screen | grep -oi "text=\"$1\"[^>]*bounds=\"\[[0-9]*,[0-9]*\]\[[0-9]*,[0-9]*\]\"" | head -1 | sed 's/.*bounds="\[\([0-9]*\),\([0-9]*\)\]\[\([0-9]*\),\([0-9]*\)\]"/\1 \2 \3 \4/')
  read -r l t r b <<<"$at"
  adb shell input tap $(((l + r) / 2)) $(((t + b) / 2))
}

adb logcat -c || true
adb install "$1"
adb shell am start -W -n "$id/.MainActivity"
sees 'Your Harbour server'
shot asks

adb shell input text nowhere.invalid
tap Connect
sees 'Change server address'
shot unreachable

# The link a browser comes back with after signing in with Google.
adb shell input keyevent HOME
adb shell am start -W -a android.intent.action.VIEW -c android.intent.category.BROWSABLE -d "'harbour://signed-in?code=ABCD-2345'" | tee /dev/stderr | grep -qF "$id/.MainActivity"

found=$(adb shell dumpsys appwidget | grep -o "$id/$id\.[A-Za-z]*Widget" | sort -u)
echo "$found"
test "$(wc -l <<<"$found")" = "$widgets"

if adb logcat -d -b crash | grep -F "$id"; then echo "It crashed"; exit 1; fi
