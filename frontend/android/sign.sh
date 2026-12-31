#!/usr/bin/env bash
# Signs the app: sign.sh <unsigned.apk> <signed.apk>, with the key (base64) in ANDROID_KEY and its password in
# ANDROID_KEY_PASSWORD. Neither is printed or passed where another program could see it.
set -euo pipefail
umask 077
tools=$(ls -d "$ANDROID_HOME"/build-tools/*/ | sort -V | tail -1)
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
printf %s "$ANDROID_KEY" | base64 -d >"$dir/key.p12"
"${tools}zipalign" -f -P 16 4 "$1" "$dir/aligned.apk"
"${tools}apksigner" sign --ks "$dir/key.p12" --ks-type PKCS12 --ks-key-alias harbour --ks-pass env:ANDROID_KEY_PASSWORD \
  --v4-signing-enabled false --out "$2" "$dir/aligned.apk"
"${tools}apksigner" verify --verbose --print-certs "$2"
chmod 644 "$2"
