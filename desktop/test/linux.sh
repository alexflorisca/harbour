#!/usr/bin/env bash
# Installs the .deb or .rpm on a clean Linux (a container, as root), tries it with try.mjs, and removes it:
#   desktop/test/linux.sh <folder with the packages> <server address> <token>
set -euo pipefail
package=$1; shift
export PATH=/node/bin:$PATH DISPLAY=:7 HOME=/tmp/home XDG_RUNTIME_DIR=/tmp/run DBUS_SESSION_BUS_ADDRESS=unix:path=/tmp/run/bus
mkdir -p "$HOME" && mkdir -pm 700 "$XDG_RUNTIME_DIR"

if command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q >/dev/null
  # On its own first, to see that it brings everything it needs.
  apt-get install -y -q "$(realpath "$package"/*.deb)" >/tmp/install.log || { tail -20 /tmp/install.log; exit 1; }
  apt-get install -y -q xvfb openbox xdotool imagemagick dbus pulseaudio procps webkit2gtk-driver >/tmp/tools.log || { tail -20 /tmp/tools.log; exit 1; }
  remove() { apt-get remove -y -q harbour >/dev/null; }
else
  dnf install -y -q "$(realpath "$package"/*.rpm)" >/tmp/install.log || { tail -20 /tmp/install.log; exit 1; }
  dnf install -y -q --allowerasing xorg-x11-server-Xvfb openbox xdotool ImageMagick dbus-daemon pulseaudio pulseaudio-utils procps-ng /usr/bin/WebKitWebDriver >/tmp/tools.log || { tail -20 /tmp/tools.log; exit 1; }
  remove() { dnf remove -y -q harbour >/dev/null; }
fi
grep -q 'harbour-desktop' /usr/share/applications/*arbour*.desktop

Xvfb "$DISPLAY" -screen 0 1440x900x24 >/dev/null 2>&1 &
dbus-daemon --session --address="$DBUS_SESSION_BUS_ADDRESS" --nofork >/dev/null 2>&1 &
sleep 2
openbox >/dev/null 2>&1 &
# A pretend microphone, as a clean machine has none.
pulseaudio --exit-idle-time=-1 --load='module-null-sink sink_name=n' --load='module-remap-source master=n.monitor source_name=mic' >/dev/null 2>&1 &
sleep 2

node desktop/test/try.mjs /usr/bin/harbour-desktop "$@"
remove
if [[ -e /usr/bin/harbour-desktop ]]; then echo 'still installed' >&2; exit 1; fi
