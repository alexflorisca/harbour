#!/usr/bin/env bash
# Makes the key that signs the Android app, and gives it to GitHub, which signs each release with it
# (.github/workflows/android.yml). Run it once, on your own computer. If the key is already there, it only gives it to
# GitHub. Nothing it makes goes in the repository, and the password is never shown or written to a file.
set -euo pipefail
umask 077

key="${HARBOUR_KEY:-$HOME/Harbour signing key/harbour.p12}"
repo="${HARBOUR_REPO:-alexflorisca/harbour}"
place=android-release

die() { echo "$*" >&2; exit 1; }

find_keytool() {
  local at
  for at in "${JAVA_HOME:-}/bin/keytool" \
    /opt/homebrew/opt/openjdk*/bin/keytool /usr/local/opt/openjdk*/bin/keytool \
    "/Applications/Android Studio.app/Contents/jbr/Contents/Home/bin/keytool" \
    "$(command -v keytool || true)"; do
    # macOS has a keytool that only says Java is missing, so try it.
    if [ -x "$at" ] && "$at" -help >/dev/null 2>&1; then echo "$at"; return; fi
  done
  return 1
}
keytool=$(find_keytool) || die "This needs Java. On a Mac: brew install openjdk@21"

if [ -e "$key" ]; then
  echo "Using the key you already have: $key"
  read -rsp "Its password: " HARBOUR_KEY_PASSWORD; echo
else
  echo "This makes the key that signs Harbour for Android."
  echo "Choose a password of 12 characters or more, and save it in your password manager first."
  read -rsp "Password: " HARBOUR_KEY_PASSWORD; echo
  [ "${#HARBOUR_KEY_PASSWORD}" -ge 12 ] || die "That's shorter than 12 characters. Nothing was made; run this again."
  read -rsp "The same again: " again; echo
  [ "$HARBOUR_KEY_PASSWORD" = "$again" ] || die "Those weren't the same. Nothing was made; run this again."
  export HARBOUR_KEY_PASSWORD
  mkdir -p "$(dirname "$key")"
  # The name goes in every copy of the app, so it says nothing about who made it.
  "$keytool" -genkeypair -keystore "$key" -storetype PKCS12 -alias harbour -keyalg RSA -keysize 4096 \
    -validity 10950 -dname "CN=Harbour" -storepass:env HARBOUR_KEY_PASSWORD 2>/dev/null || die "The key couldn't be made."
  echo "Made the key: $key"
fi
export HARBOUR_KEY_PASSWORD
"$keytool" -list -keystore "$key" -alias harbour -storepass:env HARBOUR_KEY_PASSWORD >/dev/null 2>&1 \
  || die "That password doesn't open the key. Run this again."

echo
if command -v gh >/dev/null && gh auth status --hostname github.com >/dev/null 2>&1; then
  read -rp "Give the key to GitHub, for $repo? [Y/n] " answer
  case "$answer" in [nN]*) echo "Not given to GitHub. Run this again when you want to."; exit ;; esac
  # Only what is on main can use it, so nothing in a pull request can.
  gh api -X PUT "repos/$repo/environments/$place" --silent --input - \
    <<<'{"deployment_branch_policy":{"protected_branches":false,"custom_branch_policies":true}}'
  branches() { gh api "repos/$repo/environments/$place/deployment-branch-policies" --jq '.branch_policies[].name'; }
  [ -n "$(branches)" ] || gh api -X POST "repos/$repo/environments/$place/deployment-branch-policies" --silent -f name=main -f type=branch
  [ "$(branches)" = main ] || die "Other branches than main can use $place. Fix that first: https://github.com/$repo/settings/environments"
  base64 <"$key" | tr -d '\n' | gh secret set ANDROID_KEY --repo "$repo" --env "$place"
  printf %s "$HARBOUR_KEY_PASSWORD" | gh secret set ANDROID_KEY_PASSWORD --repo "$repo" --env "$place"
  echo "GitHub can now sign the app."
else
  cat <<EOF
To give the key to GitHub, either sign in with "gh auth login" and run this again, or do it by hand:
  1. Open https://github.com/$repo/settings/environments and make an environment called $place.
  2. Under "Deployment branches and tags", choose "Selected branches and tags" and add main.
  3. Add two environment secrets:
     ANDROID_KEY           what this copies on a Mac:  base64 < "$key" | tr -d '\n' | pbcopy
     ANDROID_KEY_PASSWORD  the password you chose
EOF
fi

echo
echo "Now back up the file and its password somewhere safe. Without both, nobody can update the app people have:"
echo "  $key"
