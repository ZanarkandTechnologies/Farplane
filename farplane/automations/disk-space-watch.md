---
schema: farplane_project_automation
framework_template_version: 1.0.0
owner: automation-advisor
id: disk-space-watch
name: Disk space watch
kind: cron
status: active
runtime: t3
runtime_task: scheduled-task:c258c994-5dba-4c30-8103-3fc6898feddb
target:
  workspace: /Users/kenjipcx/Zanarkand Technologies/projects/Farplane
schedule:
  type: interval
  interval_minutes: 60
---
Tell Kenji on Telegram when his Mac runs low on disk, and which agent folder
grew. A T3 Code automation (Kenji, 25 Dec 2026: "worth being a t3 automation")
runs `bin/disk-space-watch.py` every hour; the script decides and sends, and
nothing is ever deleted. On 25 Dec 2026 free space had gone from 61 GB to 1 GB
in three days, and the weekly `disk-review` job was off.

Lines: 40, 20, 10 and 5 GB free. Each fires once, and again only after free
space was back 10 GB above it. The first message has the free space and goes at
once; a second names what grew since the last daily measurement, which takes
minutes. Sizes come from `du`, which counts cloned files in full, so they can
read higher than what deleting would free.

Limit: it runs only while T3 Code runs, and an hourly check can miss a fast
drop (7 GB went in half an hour on 25 Dec); the 40 GB line leaves room for that.

The task is bound to one thread (Haiku) that works in this checkout. Do not make
it open a new thread per run: T3 then prepares a worktree first, and both tries
on 25 Dec were still doing that minutes later.

Check the phone route: `python3 bin/disk-space-watch.py --test`. See the first
message without sending: `--free-gb 9`. State:
`~/.farplane/disk-space-watch/state.json`.
