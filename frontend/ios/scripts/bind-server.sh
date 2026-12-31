#!/bin/sh
# A build phase of the app. Offline opening relies on a service worker, which iOS allows only on the addresses named in the
# app's Info.plist, and an app that names any can use no others. So an app built for a server (HARBOUR_SERVER_URL) is bound
# to it and opens offline; one built for none can be pointed at any server, and needs a connection to open.
set -eu
plist="$TARGET_BUILD_DIR/$INFOPLIST_PATH"
buddy=/usr/libexec/PlistBuddy

"$buddy" -c 'Delete :WKAppBoundDomains' "$plist" 2>/dev/null || true
url=$(plutil -extract server.url raw -o - "$SRCROOT/App/capacitor.config.json" 2>/dev/null) || url=
host=$(printf '%s' "$url" | sed -E 's|^[a-z]+://([^/:]+).*$|\1|')
if [ -n "$host" ]; then
  # localhost is where the app's own "can't reach Harbour" page is.
  "$buddy" -c 'Add :WKAppBoundDomains array' -c "Add :WKAppBoundDomains:0 string $host" -c 'Add :WKAppBoundDomains:1 string localhost' "$plist"
fi

# In the simulator the server can be the Mac itself, over plain http.
"$buddy" -c 'Delete :NSAppTransportSecurity' "$plist" 2>/dev/null || true
if [ "$PLATFORM_NAME" = iphonesimulator ]; then
  "$buddy" -c 'Add :NSAppTransportSecurity dict' -c 'Add :NSAppTransportSecurity:NSAllowsLocalNetworking bool true' "$plist"
fi
