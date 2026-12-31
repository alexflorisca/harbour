#!/usr/bin/env bash
# Sets up instant email: lets Gmail tell your own Harbour when an email arrives. docs/google.md has the command to run
# this with, in Google's Cloud Shell. It makes, in your Google Cloud project, all called harbour-mail:
#   - a Pub/Sub topic, which Gmail may write to
#   - a subscription to it, where the notices wait for Harbour. They say which mailbox and nothing about the email.
#   - a service account that can read that subscription and nothing else, and a key for it
# It then prints the key, as a line for backend/.env. Running it again is safe, and gives a new key.
set -euo pipefail

name=harbour-mail
# The client ID starts with the project's number. The project's own number or ID will do too.
number=${1:-}
[[ $number == *.apps.googleusercontent.com ]] && number=${number%%-*}
say() { printf '%s\n' "$@" >&2; }
fail() { say "" "$@"; exit 1; }

[[ $number =~ ^[a-z0-9-]+$ ]] || fail "End the command with your Google client ID, which looks like 123456-abc.apps.googleusercontent.com."
project=$(gcloud projects describe "$number" --format='value(projectId)') ||
  fail "This Google account can't open the Google Cloud project Harbour uses. Sign in to Cloud Shell with the account that made it, and run this again."
export CLOUDSDK_CORE_PROJECT=$project CLOUDSDK_CORE_DISABLE_PROMPTS=1
account="$name@$project.iam.gserviceaccount.com"

# What was made a moment ago can take some seconds to be known everywhere.
patiently() {
  local tries=0
  until "$@" >/dev/null 2>"$errors"; do
    tries=$((tries + 1))
    if ((tries == 8)); then cat "$errors" >&2; return 1; fi
    sleep 5
  done
}
work=$(mktemp -d)
errors=$work/errors
trap 'rm -rf "$work"' EXIT

say "Setting up instant email in the project $project. This takes about a minute."
gcloud services enable pubsub.googleapis.com iam.googleapis.com ||
  fail "Google wouldn't turn on Pub/Sub, which passes the notices on. What it said is above."
gcloud pubsub topics describe "$name" >/dev/null 2>&1 || patiently gcloud pubsub topics create "$name"
patiently gcloud pubsub topics add-iam-policy-binding "$name" --role=roles/pubsub.publisher \
  --member=serviceAccount:gmail-api-push@system.gserviceaccount.com ||
  fail "Google wouldn't let Gmail write to the topic. An organisation's rules can forbid it (domain restricted sharing)."
# Notices are only worth something for a moment. Without an end, or a Harbour turned off for a month would lose it.
gcloud pubsub subscriptions describe "$name" >/dev/null 2>&1 ||
  patiently gcloud pubsub subscriptions create "$name" --topic="$name" --expiration-period=never --message-retention-duration=10m
gcloud iam service-accounts describe "$account" >/dev/null 2>&1 ||
  patiently gcloud iam service-accounts create "$name" --display-name="Harbour: new email"
patiently gcloud pubsub subscriptions add-iam-policy-binding "$name" --role=roles/pubsub.subscriber --member="serviceAccount:$account"
patiently gcloud iam service-accounts keys create "$work/key.json" --iam-account="$account" ||
  fail "Google wouldn't make a key. An organisation's rules can forbid it, and a service account can have ten at most."

say "" "Done. Add everything between the lines, which is one long line, to backend/.env and restart Harbour. It is a key: don't share it." \
  "----------------------------------------------------------------"
printf 'HARBOUR_GMAIL_PUSH_KEY='
base64 <"$work/key.json" | tr -d '\n'
say "" "----------------------------------------------------------------"
