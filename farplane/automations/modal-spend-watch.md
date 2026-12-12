---
schema: farplane_project_automation
framework_template_version: 1.0.0
owner: automation-advisor
id: modal-spend-watch
name: Modal spend watch
kind: cron
status: active
runtime: launchd
runtime_task: com.farplane.modal-spend-watch
target:
  workspace: /Users/kenjipcx/Zanarkand Technologies/projects/Farplane
schedule:
  type: interval
  interval_minutes: 60
---
Tell Kenji on Telegram when Modal spends more than a normal day. No agent runs:
launchd runs `bin/modal-spend-watch.py` every hour. The script reads Modal's
own billing report for the workspaces kenji and kenjipcx, so it sees every
call however it was made (CLI, Python SDK, Node's JS SDK). The spend-approval
hook sees only Modal CLI commands typed in a shell. From 1 to 11 Dec 2026,
$179 of scan2room research reached Modal through Node, and nothing told Kenji.

Lines (each fires once a day, UTC): today's total past $10, then every further
$10; $4 or more in the last two full hours (again every 3 hours while it
lasts); one app in one environment past $5 today. The message names the top
apps and says when dev-lane apps (Mac research) are the cause.

Install or reinstall: `python3 bin/modal-spend-watch.py install`. Check the
phone route: `python3 bin/modal-spend-watch.py --test`. Log:
`~/.farplane/logs/modal-spend-watch.log`; state:
`~/.farplane/modal-spend-watch/state.json`.
