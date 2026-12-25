# WhatsApp relay

One always-on Node process on the home box (`kenji-jetson`, Ubuntu arm64) holds
two linked WhatsApp accounts through Baileys:

| Account | Role | Writes |
| --- | --- | --- |
| `main` | Kenji's own account, read side | every message it sees to `~/.farplane/whatsapp-relay/messages/<day>.jsonl` (kept 14 days) |
| `bot` | Kenji's second account, notify side | sends only to the `main` account; no recipient argument exists |

Source: `skills/notify/scripts/whatsapp-relay/relay.mjs`. Service: systemd user
unit `farplane-whatsapp-relay` (lingering on, so it runs without a login).
API on `127.0.0.1:8790` only; nothing listens on the network.

```text
Mac (T3 / Farplane)                       kenji-jetson
notify --channel whatsapp  --ssh-->  wa-relay send  -> bot account -> Kenji's phone
daily digest task          --ssh-->  wa-relay read  <- messages/*.jsonl <- main account
```

## Commands

```bash
# from the Mac
python3 skills/notify/scripts/send_message.py --channel whatsapp --text "..."   # or --photo x.png
ssh kenji-jetson 'TZ=Europe/Amsterdam ~/.local/bin/wa-relay read --since 24h'                   # --chat name, --json
ssh kenji-jetson '~/.local/bin/wa-relay status'
skills/notify/scripts/whatsapp-relay/deploy.sh                               # rsync, npm install, restart
```

## Linking (Kenji scans; once per account)

1. `ssh kenji-jetson '~/.local/bin/wa-relay link main'` (or `bot`; `--fresh` replaces a live link).
2. Tunnel and open: `ssh -N -L 8790:127.0.0.1:8790 kenji-jetson`, then
   `http://127.0.0.1:8790/link/main`. The page refreshes itself as WhatsApp rotates the code
   (~20 s) and shows "linked ✓" when done. Codes are made while the page is open
   and for 10 minutes after.
3. Scan with the matching phone: WhatsApp → Settings → Linked devices → Link a device.

## Recovery

- `status` shows `logged out by WhatsApp`: the session was moved aside; link again.
- `replaced by another copy`: two processes used one session; keep only the service.
- Logs: `journalctl _SYSTEMD_USER_UNIT=farplane-whatsapp-relay.service` on the Jetson (no message text is logged).
- Node lives at `~/.local/node` (user install, no sudo); `deploy.sh` expects it there.
- Times: the Jetson runs on Malaysia time, so pass `TZ=` for where Kenji is when reading.

## Privacy

Saved messages contain other people's words: they stay on the Jetson (owner-only `0700` folder),
are read only for Kenji's own digest, and never go into repos, tickets or shared artifacts.
