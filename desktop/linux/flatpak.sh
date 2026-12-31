#!/usr/bin/env bash
# Wraps the built .deb's app as a Flatpak, for Linux systems that take neither .deb nor .rpm (Arch, SteamOS, Fedora
# Silverblue): desktop/linux/flatpak.sh <Harbour.deb> <Harbour.flatpak>. Needs flatpak, dpkg-deb and the libraries that
# draw the tray icon, which the GNOME runtime leaves out.
set -euo pipefail
deb=$(realpath "$1") out=$(realpath -m "$2")
ID=app.harbour.Harbour RUNTIME=50 FLATHUB=https://dl.flathub.org/repo/flathub.flatpakrepo
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

flatpak remote-add --user --if-not-exists flathub "$FLATHUB"
flatpak install --user --noninteractive flathub "org.gnome.Platform//$RUNTIME" "org.gnome.Sdk//$RUNTIME"
flatpak build-init "$work/app" "$ID" org.gnome.Sdk org.gnome.Platform "$RUNTIME"

dpkg-deb -x "$deb" "$work/deb"
files=$work/app/files
install -D "$work/deb/usr/bin/harbour-desktop" "$files/bin/harbour-desktop"
mkdir -p "$files/lib" "$files/share/applications"
for lib in ayatana-appindicator3 ayatana-indicator3 ayatana-ido3-0.4 dbusmenu-glib dbusmenu-gtk3; do
  cp -L "/usr/lib/$(uname -m)-linux-gnu/lib$lib".so.[0-9] "$files/lib/"
done
sed "s/^Icon=.*/Icon=$ID/" "$work/deb/usr/share/applications/"*.desktop >"$files/share/applications/$ID.desktop"
for icon in "$work"/deb/usr/share/icons/hicolor/*/apps/harbour-desktop.png; do
  size=$(basename "$(dirname "$(dirname "$icon")")")
  install -Dm644 "$icon" "$files/share/icons/hicolor/$size/apps/$ID.png"
done

flatpak build-finish "$work/app" --command=harbour-desktop --share=network --share=ipc --device=dri \
  --socket=wayland --socket=fallback-x11 --socket=pulseaudio --filesystem=xdg-download \
  --talk-name=org.kde.StatusNotifierWatcher --filesystem=xdg-run/tray-icon:create
flatpak build-export --arch="$(flatpak --default-arch)" "$work/repo" "$work/app"
flatpak build-bundle --runtime-repo="$FLATHUB" "$work/repo" "$out" "$ID"
ls -l "$out"
