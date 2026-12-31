#!/usr/bin/env bash
# Installs Harbour on this computer, or updates it: run it again after `git pull`.
#
#   ./install.sh            macOS or Linux, asking before it installs anything outside this folder
#   ./install.sh --yes      the same without asking, and start Harbour whenever you log in
#   ./install.sh --docker   build and start it in Docker instead
set -euo pipefail
cd "$(dirname "$0")"

YES=false
DOCKER=false
for arg in "$@"; do
  case "$arg" in
  -y | --yes) YES=true ;;
  --docker) DOCKER=true ;;
  -h | --help) sed -n '2,6s/^# \{0,1\}//p' "$0"; exit ;;
  *) echo "Unknown option $arg. Try ./install.sh --help" >&2; exit 1 ;;
  esac
done

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
warn() { printf '\033[33m%s\033[0m\n' "$*" >&2; }
die() { warn "$*"; exit 1; }
has() { command -v "$1" >/dev/null 2>&1; }
ask() { # ask "Question?": yes with --yes, and no where nobody is there to answer
  $YES && return 0
  [[ -t 0 ]] || return 1
  local answer
  read -r -p "$1 [Y/n] " answer
  [[ -z $answer || $answer == [Yy]* ]]
}

ENV_FILE=backend/.env
make_env() {
  if [[ ! -f $ENV_FILE ]]; then
    cp backend/.env.example "$ENV_FILE"
  fi
  chmod 600 "$ENV_FILE"
}

# --- Docker -----------------------------------------------------------------------------------------------------

if $DOCKER; then
  has docker || die "Docker isn't installed. Get it from https://docs.docker.com/get-started/get-docker/"
  docker compose version >/dev/null 2>&1 || die "This needs Docker Compose: https://docs.docker.com/compose/install/"
  make_env
  # In a container Harbour can be reached from outside, so it won't start without a token.
  token=$(sed -n 's/^\(HARBOUR\|RECALL\)_APP_TOKEN=//p' "$ENV_FILE" | tail -1)
  if [[ -z $token ]]; then
    token=$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')
    printf '\nHARBOUR_APP_TOKEN=%s\n' "$token" >>"$ENV_FILE"
  fi
  say "Building Harbour (the first time takes several minutes)"
  docker compose up -d --build
  say "Harbour is starting at http://localhost:8000"
  echo "Sign in with this token, which is kept in $ENV_FILE:"
  echo "  $token"
  exit
fi

# --- What Harbour needs from the system -------------------------------------------------------------------------

OS=$(uname -s)
case "$OS" in
Darwin | Linux) ;;
*) die "Harbour runs on macOS and Linux. On Windows, use WSL or Docker (./install.sh --docker)." ;;
esac

if ! has uv; then
  # Where uv's own installer puts it, when this shell hasn't been restarted since.
  export PATH="$HOME/.local/bin:$PATH"
fi
if ! has uv; then
  ask "Harbour needs uv, which runs its server (https://docs.astral.sh/uv/). Install it for your user?" ||
    die "Install uv, then run this again."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  has uv || die "uv was installed but isn't on the PATH. Open a new terminal and run this again."
fi

missing=()
has tesseract || missing+=(tesseract)
has ocrmypdf || missing+=(ocrmypdf)
has ffmpeg || missing+=(ffmpeg)
if ((${#missing[@]})); then
  install=()
  if has brew; then
    install=(brew install "${missing[@]}")
  else
    sudo=()
    [[ $(id -u) == 0 ]] || sudo=(sudo)
    if has apt-get; then
      install=("${sudo[@]+"${sudo[@]}"}" apt-get install -y "${missing[@]/#tesseract/tesseract-ocr}")
    elif has dnf; then
      install=("${sudo[@]+"${sudo[@]}"}" dnf install -y "${missing[@]/#ffmpeg/ffmpeg-free}")
    elif has pacman; then
      install=("${sudo[@]+"${sudo[@]}"}" pacman -S --needed --noconfirm "${missing[@]}")
      if [[ " ${missing[*]} " == *" tesseract "* ]]; then install+=(tesseract-data-eng); fi
    fi
  fi
  say "Reading scans and recordings needs: ${missing[*]}"
  if ((${#install[@]})) && ask "Run \`${install[*]}\`?"; then
    if [[ " ${install[*]} " == *" apt-get "* ]]; then
      "${sudo[@]+"${sudo[@]}"}" apt-get update -q || true
    fi
    "${install[@]}" || warn "That didn't work. Harbour runs without them, but won't read scans or recordings."
  else
    warn "Carrying on without them: Harbour runs, but won't read scans or recordings until they're installed."
  fi
fi

# --- The web app ------------------------------------------------------------------------------------------------

node_ok() { has node && node -e 'const [a, b] = process.versions.node.split(".").map(Number)
  process.exit((a === 20 && b >= 19) || (a === 22 && b >= 12) || a > 22 ? 0 : 1)'; }
if ! node_ok; then
  # Only the build needs Node, so a private copy will do, without touching any other on this computer.
  say "Getting Node.js for the build (kept in .node, in this folder)"
  [[ -x .node/bin/node ]] || uv venv -q --allow-existing .node
  VIRTUAL_ENV="$PWD/.node" uv pip install -q 'nodejs-wheel>=24,<25'
  export PATH="$PWD/.node/bin:$PATH"
fi

say "Building the web app"
pnpm=(npx --yes "$(node -p 'require("./frontend/package.json").packageManager')")
(cd frontend && "${pnpm[@]}" install --frozen-lockfile && "${pnpm[@]}" build)

say "Installing the server (the first time downloads about 1 GB)"
(cd backend && uv sync --no-dev)
make_env

# --- Starting it ------------------------------------------------------------------------------------------------

if backend/service.sh installed; then
  backend/service.sh restart
elif ask "Start Harbour now, and whenever you log in?"; then
  backend/service.sh install
else
  say "Harbour is installed. Start it with:"
  echo "  cd backend && uv run --no-dev harbour serve"
  echo "then open http://localhost:8000"
  exit
fi

say "Waiting for Harbour to start"
for _ in $(seq 60); do
  if curl -fs -o /dev/null http://localhost:8000/api/health; then
    say "Harbour is running at http://localhost:8000"
    echo "Next: README.md says how to connect Google and an AI, and how to reach it from your phone."
    exit
  fi
  sleep 1
done
die "It hasn't answered yet. See what it says with: backend/service.sh logs"
