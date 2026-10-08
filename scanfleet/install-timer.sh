#!/usr/bin/env bash
# Install a weekly user timer that starts the next scan round.
# User-level (not system) so it needs no root; runs only while you are logged in
# unless lingering is enabled.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
UNIT="$HOME/.config/systemd/user"
mkdir -p "$UNIT"

cat > "$UNIT/artex-scanfleet.service" <<UNIT_EOF
[Unit]
Description=ARTEX scan fleet — start the next round
After=network-online.target

[Service]
Type=oneshot
WorkingDirectory=$HERE
# password is read from scanfleet/.secret (chmod 600); never put it in the unit
ExecStart=/usr/bin/python3 $HERE/fleet.py cycle
UNIT_EOF

cat > "$UNIT/artex-scanfleet.timer" <<UNIT_EOF
[Unit]
Description=Weekly ARTEX scan round

[Timer]
OnCalendar=Mon *-*-* 02:00:00
Persistent=true

[Install]
WantedBy=timers.target
UNIT_EOF

systemctl --user daemon-reload
systemctl --user enable --now artex-scanfleet.timer
echo "installed. next run:"
systemctl --user list-timers artex-scanfleet.timer --no-pager
echo
echo "Keep it running when logged out:  sudo loginctl enable-linger $USER"
