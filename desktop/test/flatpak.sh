#!/usr/bin/env bash
# Tries the Flatpak with a keyboard, as nothing can see into its sandbox to drive it as try.mjs does:
#   desktop/test/flatpak.sh <Harbour.flatpak> <server address> <token>. Needs a display, a window manager and xdotool.
set -euo pipefail
bundle=$1 server=$2 token=$3 ID=app.harbour.Harbour shots=${HARBOUR_SHOTS:-$(mktemp -d)}
shot() { import -window root "$shots/$1.png"; }
notes() { curl -fsS -H "Authorization: Bearer $token" "$server/api/items"; }

flatpak install --user --noninteractive "$bundle"
flatpak run "$ID" >"$shots/app.log" 2>&1 &
timeout 60 xdotool search --sync --onlyvisible --name '^Harbour$' >/dev/null
sleep 6; shot 1-first-launch
xdotool key ctrl+a type --delay 30 "$server"; xdotool key Return
sleep 8; shot 2-sign-in
xdotool type --delay 30 "$token"; xdotool key Return
sleep 6; shot 3-home
flatpak run "$ID" recall://capture
timeout 30 xdotool search --sync --onlyvisible --name '^Quick note$' >/dev/null
sleep 4; xdotool type --delay 30 'A quick note from the Flatpak'; shot 4-quick-note
xdotool key ctrl+Return
sleep 4
notes | grep -q 'A quick note from the Flatpak'
echo 'ok  first launch, signing in and a quick note'
flatpak kill "$ID"
flatpak uninstall --user --noninteractive "$ID"
