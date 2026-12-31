#!/bin/bash
# Builds Harbour.app and wraps it in mac/build/Harbour.dmg: open it and drag Harbour to Applications.
#   Same settings as build.sh (HARBOUR_SERVER_URL, HARBOUR_SIGN_IDENTITY), plus
#   HARBOUR_NOTARY_PROFILE  a `xcrun notarytool store-credentials` profile; notarises and staples the dmg
set -euo pipefail
cd "$(dirname "$0")"
./build.sh

DMG=build/Harbour.dmg
STAGE=build/dmg
rm -rf "$STAGE" "$DMG" build/Harbour-rw.dmg
mkdir -p "$STAGE"
cp -R build/Harbour.app "$STAGE/"
ln -s /Applications "$STAGE/Applications"

# Build read-write, lay out the window (app on the left, Applications on the right), then compress.
hdiutil create -quiet -volname Harbour -srcfolder "$STAGE" -fs HFS+ -format UDRW -ov build/Harbour-rw.dmg
MOUNT=$(hdiutil attach -readwrite -noverify -noautoopen build/Harbour-rw.dmg | awk -F'\t' '/\/Volumes\//{print $NF}')
cp build/Harbour.app/Contents/Resources/Harbour.icns "$MOUNT/.VolumeIcon.icns"
SetFile -a C "$MOUNT" 2>/dev/null || true
# Finder may need permission to be scripted; the dmg still works without the layout.
osascript <<APPLESCRIPT || echo "Skipped the window layout (Finder automation not allowed)."
tell application "Finder"
  tell disk "$(basename "$MOUNT")"
    open
    set current view of container window to icon view
    set toolbar visible of container window to false
    set statusbar visible of container window to false
    set the bounds of container window to {200, 120, 740, 460}
    set opts to the icon view options of container window
    set arrangement of opts to not arranged
    set icon size of opts to 112
    set text size of opts to 13
    set position of item "Harbour.app" of container window to {140, 160}
    set position of item "Applications" of container window to {400, 160}
    close
  end tell
end tell
APPLESCRIPT
sync
hdiutil detach -quiet "$MOUNT"
hdiutil convert -quiet build/Harbour-rw.dmg -format UDZO -imagekey zlib-level=9 -o "$DMG"
rm -f build/Harbour-rw.dmg
rm -rf "$STAGE"

if [[ -n ${HARBOUR_SIGN_IDENTITY:-} ]]; then
  codesign --force --timestamp --sign "$HARBOUR_SIGN_IDENTITY" "$DMG"
  if [[ -n ${HARBOUR_NOTARY_PROFILE:-} ]]; then
    xcrun notarytool submit "$DMG" --keychain-profile "$HARBOUR_NOTARY_PROFILE" --wait
    xcrun stapler staple "$DMG"
  fi
fi
echo "Built $PWD/$DMG"
