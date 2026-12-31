#!/bin/bash
# Builds mac/build/Harbour.app. Needs only the Xcode Command Line Tools.
#   HARBOUR_SERVER_URL     address the app suggests on first launch (people can change it)
#   HARBOUR_SIGN_IDENTITY  a "Developer ID Application" identity to sign with; ad-hoc when unset
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build
APP=build/Harbour.app

# Command Line Tools 26 ships two module maps that both define SwiftBridging, which breaks every AppKit build.
# Hiding the duplicate with an overlay avoids editing files under /Library.
DUP=/Library/Developer/CommandLineTools/usr/include/swift/module.modulemap
FLAGS=()
if [[ -f $DUP && -f /Library/Developer/CommandLineTools/usr/include/swift/bridging.modulemap ]]; then
  : > build/empty.modulemap
  cat > build/overlay.yaml <<YAML
{"version": 0, "case-sensitive": "false", "roots": [{"type": "directory", "name": "$(dirname "$DUP")",
 "contents": [{"type": "file", "name": "module.modulemap", "external-contents": "$PWD/build/empty.modulemap"}]}]}
YAML
  FLAGS=(-vfsoverlay build/overlay.yaml -Xcc -ivfsoverlay -Xcc build/overlay.yaml)
fi
# The bash that comes with macOS takes an empty list for an unset variable.
swiftc_() { swiftc -swift-version 5 ${FLAGS[@]+"${FLAGS[@]}"} "$@"; }

echo "Compiling…"
swiftc_ -O -target arm64-apple-macos13 -o build/Harbour-arm64 Sources/Recall/*.swift -framework WebKit -framework Carbon -framework ScreenCaptureKit -framework AVFoundation -framework CoreMedia -framework UserNotifications
swiftc_ -O -target x86_64-apple-macos13 -o build/Harbour-x86_64 Sources/Recall/*.swift -framework WebKit -framework Carbon -framework ScreenCaptureKit -framework AVFoundation -framework CoreMedia -framework UserNotifications
swiftc_ -O -o build/make-icon scripts/icon.swift

echo "Packaging…"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
lipo -create build/Harbour-arm64 build/Harbour-x86_64 -output "$APP/Contents/MacOS/Harbour"
cp Info.plist "$APP/Contents/Info.plist"
VERSION=$(/usr/libexec/PlistBuddy -c "Print CFBundleShortVersionString" Info.plist)
/usr/libexec/PlistBuddy -c "Set CFBundleVersion $(git rev-list --count HEAD 2>/dev/null || echo 1)" "$APP/Contents/Info.plist"
if [[ -n ${HARBOUR_SERVER_URL:-} ]]; then
  /usr/libexec/PlistBuddy -c "Add RecallDefaultServer string ${HARBOUR_SERVER_URL%/}" "$APP/Contents/Info.plist"
fi

ICONSET=build/Harbour.iconset
rm -rf "$ICONSET" && mkdir -p "$ICONSET"
build/make-icon build/icon-1024.png
for s in 16 32 128 256 512; do
  sips -z $s $s build/icon-1024.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  sips -z $((s * 2)) $((s * 2)) build/icon-1024.png --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/Harbour.icns"

if [[ -n ${HARBOUR_SIGN_IDENTITY:-} ]]; then
  # Hardened runtime, which notarisation requires; the entitlements keep the microphone and camera working.
  codesign --force --options runtime --timestamp --entitlements Harbour.entitlements --sign "$HARBOUR_SIGN_IDENTITY" "$APP"
else
  # Ad-hoc signature: enough to run on this Mac and to keep the microphone permission between launches.
  codesign --force --sign - "$APP"
fi
echo "Built $PWD/$APP ($VERSION)"
