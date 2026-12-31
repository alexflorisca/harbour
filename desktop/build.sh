#!/usr/bin/env bash
# Builds the installers for the computer it runs on into desktop/dist: a .exe on Windows (from Git Bash), a .deb and a
# .rpm on Linux.
#   HARBOUR_SERVER_URL  address the app suggests on first launch (people can change it)
set -euo pipefail
cd "$(dirname "$0")"
npx --yes @tauri-apps/cli@2.13.1 build
rm -rf dist && mkdir dist
case "$(uname -m)" in aarch64 | arm64 | ARM64) arch=arm64 ;; *) arch=x64 ;; esac
[[ ${RUNNER_ARCH:-} != ARM64 ]] || arch=arm64
for file in target/release/bundle/{nsis/*.exe,deb/*.deb,rpm/*.rpm}; do
  [[ -f $file ]] || continue
  ext=${file##*.}
  if [[ $ext == exe ]]; then name=Harbour-Setup-$arch.exe; else name=Harbour-$arch.$ext; fi
  cp "$file" "dist/$name"
done
ls -l dist
