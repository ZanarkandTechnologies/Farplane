#!/usr/bin/env bash
# Deploy the WhatsApp relay to the home box and (re)start its systemd user service.
# Usage: deploy.sh [ssh-host]   (default: $FARPLANE_WHATSAPP_HOST or kenji-jetson)
# Needs on the host: Node 22 at ~/.local/node (user install, no sudo) and systemd user lingering.
set -euo pipefail
HOST="${1:-${FARPLANE_WHATSAPP_HOST:-kenji-jetson}}"
SRC="$(cd "$(dirname "$0")" && pwd)"

rsync -a --delete --exclude node_modules "$SRC/" "$HOST:farplane-whatsapp-relay/"
ssh "$HOST" 'bash -s' <<'REMOTE'
set -euo pipefail
export PATH="$HOME/.local/node/bin:$PATH"
cd ~/farplane-whatsapp-relay
npm install --omit=dev --no-audit --no-fund --loglevel=error
mkdir -p ~/.config/systemd/user ~/.local/bin
cat > ~/.config/systemd/user/farplane-whatsapp-relay.service <<'UNIT'
[Unit]
Description=Farplane WhatsApp relay (read main account, notify from bot account)
After=network-online.target

[Service]
ExecStart=%h/.local/node/bin/node %h/farplane-whatsapp-relay/relay.mjs serve
Restart=always
RestartSec=10
UMask=0077

[Install]
WantedBy=default.target
UNIT
cat > ~/.local/bin/wa-relay <<'WRAP'
#!/usr/bin/env bash
exec "$HOME/.local/node/bin/node" "$HOME/farplane-whatsapp-relay/relay.mjs" "$@"
WRAP
chmod +x ~/.local/bin/wa-relay
systemctl --user daemon-reload
systemctl --user enable --now farplane-whatsapp-relay.service
systemctl --user restart farplane-whatsapp-relay.service
sleep 3
systemctl --user is-active farplane-whatsapp-relay.service
REMOTE
