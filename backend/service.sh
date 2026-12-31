#!/bin/sh
# Runs the Harbour server as a login service (launchd on macOS, systemd on Linux): it starts when you log in and
# restarts if it stops.
#   ./service.sh install    set it up and start it
#   ./service.sh restart    pick up backend code changes
#   ./service.sh logs       follow the log
#   ./service.sh uninstall  stop it and remove it
set -e

LABEL=app.recall.server
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG_DIR="$HOME/Library/Logs/Recall"
BACKEND="$(cd "$(dirname "$0")" && pwd)"
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
DOMAIN="gui/$(id -u)"

if [ "$(uname -s)" = Linux ]; then
  UNIT="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/harbour.service"
  case "$1" in
  installed) [ -f "$UNIT" ] ;;
  install)
    systemctl --user show-environment >/dev/null 2>&1 || {
      echo "systemd isn't running for your user here. Start Harbour with: cd $BACKEND && uv run harbour serve" >&2
      exit 1
    }
    mkdir -p "$(dirname "$UNIT")"
    cat >"$UNIT" <<EOF
[Unit]
Description=Harbour

[Service]
WorkingDirectory=$BACKEND
ExecStart="$UV" run --no-dev harbour serve
Environment="PATH=$(dirname "$UV"):/usr/local/bin:/usr/bin:/bin"
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
EOF
    systemctl --user daemon-reload
    systemctl --user enable --now harbour.service
    echo "Harbour is running as a login service. On a server, keep it going when you log out with: loginctl enable-linger"
    ;;
  restart) systemctl --user restart harbour.service ;;
  logs) journalctl --user -u harbour.service -f ;;
  uninstall)
    systemctl --user disable --now harbour.service 2>/dev/null || true
    rm -f "$UNIT"
    systemctl --user daemon-reload
    echo "Harbour service removed."
    ;;
  *)
    echo "usage: $0 install|restart|logs|uninstall" >&2
    exit 1
    ;;
  esac
  exit
fi

case "$1" in
installed)
  [ -f "$PLIST" ]
  ;;
install)
  mkdir -p "$LOG_DIR" "$(dirname "$PLIST")"
  cat >"$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$UV</string><string>--directory</string><string>$BACKEND</string>
    <string>run</string><string>harbour</string><string>serve</string>
  </array>
  <key>WorkingDirectory</key><string>$BACKEND</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$(dirname "$UV")</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>ProcessType</key><string>Interactive</string>
  <key>StandardOutPath</key><string>$LOG_DIR/server.log</string>
  <key>StandardErrorPath</key><string>$LOG_DIR/server.log</string>
</dict>
</plist>
EOF
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  launchctl bootstrap "$DOMAIN" "$PLIST"
  echo "Harbour is running as a login service. Log: $LOG_DIR/server.log"
  ;;
restart)
  launchctl kickstart -k "$DOMAIN/$LABEL"
  ;;
logs)
  tail -f "$LOG_DIR/server.log"
  ;;
uninstall)
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  echo "Harbour service removed."
  ;;
*)
  echo "usage: $0 install|restart|logs|uninstall" >&2
  exit 1
  ;;
esac
