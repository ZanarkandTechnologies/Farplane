---
schema: farplane_project_automation
framework_template_version: 1.0.0
owner: kenji
id: farplane-whatsapp-digest
name: Daily WhatsApp Digest
kind: cron
status: active
runtime: t3
runtime_task: Daily WhatsApp digest
target:
  workspace: /Users/kenjipcx/Zanarkand Technologies/projects/Farplane
schedule:
  type: daily
  timezone: Europe/Amsterdam
  time: "08:00"
---

Morning digest of what came in on Kenji's main WhatsApp in the last 24 hours, delivered to him on
WhatsApp from his second account. Relay, linking and recovery: `skills/notify/references/whatsapp-relay.md`.

## Steps

1. Check the relay: `ssh kenji-jetson '~/.local/bin/wa-relay status'`. If `main` or `bot` is not
   connected, stop and report the `last_event` of each in this thread (no digest, no other channel).
2. Read: `ssh kenji-jetson 'TZ=Europe/Amsterdam ~/.local/bin/wa-relay read --since 24h'`.
3. Write one phone-readable digest, at most ~15 lines, most important first:
   - **Needs a reply:** people waiting on Kenji (a question, a request, a plan), each with one line of what they asked.
   - **Commitments and dates:** anything Kenji promised or a time someone set.
   - **FYI:** the rest, one line per chat that matters; skip groups with only chatter.
   Use names as the relay shows them. Never quote long passages; never include phone numbers.
4. Send it: `python3 skills/notify/scripts/send_message.py --channel whatsapp --file <digest file in the session scratchpad>`.
   With nothing in the 24 hours, send one line saying so.
5. Report the relay's message id (or the exact failure) in this thread. Never write message contents
   into the repo, tickets, memory or shared artifacts.
