# Farplane hooks

Each active hook has one folder containing its Python entrypoint and usage guide.
[`hooks/hooks.json`](hooks.json) is the only registration source; folder READMEs
explain behavior without maintaining duplicate registration snippets.

| Folder | Codex event | Responsibility |
| --- | --- | --- |
| [stop-gate](stop-gate/README.md) | Stop | The one blocking Stop gate: spec line, notes size, menu asks, a visual on work replies, and a keep-working push while the operator is asleep; length and format checks are off by default |
| [continuation](continuation/README.md) | Stop (via stop-gate) | Bounded Jev continuation advice |
| [response-length](response-length/README.md) | Stop (via stop-gate) | Deterministic final-answer prose limits |
| [lifecycle-telemetry](lifecycle-telemetry/README.md) | UserPromptSubmit, Stop, SubagentStart, SubagentStop | Classified lifecycle observations |
| [skill-length](skill-length/README.md) | PostToolUse | Repair feedback for oversized edited skills |
| [wireframe-first](wireframe-first/README.md) | PostToolUse | The first new UI file in a turn, with no wireframe shown, gets one nudge to show a low-fi wireframe and build to it |
| [skill-invocation](skill-invocation/README.md) | PostToolUse | Records real skill invocations for skill heat |
| [foreground-wait](foreground-wait/README.md) | PreToolUse | Denies a Claude Bash call that sleeps or polls in the foreground, with the background rerun to use |
| [after-reset](after-reset/README.md) | SessionStart (compact) | Hands a thread its notes and the user's own words right after a context reset, without using the summary. |
| [worktree-guard](worktree-guard/README.md) | PreToolUse | Denies `git worktree add` and a session with its own worktree unless Kenji asked (`FARPLANE_WORKTREE_OK=1`) |
| [spend-approval](spend-approval/README.md) | PreToolUse | A Modal run or a release needs Kenji's phone code; $1 or less opens at once, up to $10 a day |
| [turn-clock](turn-clock/README.md) | PostToolUse | Every 45 minutes since the user's message, tells a Claude thread to ship and report the smallest finished ask |
| [evidence-mode](evidence-mode/README.md) | UserPromptSubmit | States the evidence switch (awake: minimal proof, asleep: maximum) in every turn |
| [user-turn](user-turn/README.md) | UserPromptSubmit | User-intent capture and optional skill suggestion |

## Install and inspect

From the primary Farplane checkout:

```sh
farplane hooks install
farplane hooks list
farplane hooks doctor
```

Installation links each complete folder under `~/.codex/hooks/` and preserves
unrelated hooks. Temporary installed-only migration links keep old flat command
paths working for active Codex sessions with cached registrations. Source files
live only in the new folders; `hooks/hooks.json` uses their new paths. Remove the
migration links only after old sessions have retired or reloaded. Review/trust changed
command paths in Codex `/hooks`; installation does not grant trust.
`farplane hooks list` shows only Farplane-managed commands, not Codex's effective
trust decisions or plugin hooks; Codex `/hooks` owns trust and enable/disable. One Stop gate
blocks; `FARPLANE_STOP_CHECKS` selects its checks. The continuation and
response-length entrypoints stay installed for sessions with cached commands. Hook code lives in its hook's folder;
code two hooks share lives once in [`shared/`](shared/README.md), and code the CLI
also uses lives in `bin/core/`.

## Rules for a new hook

- Detect or capture cheaply; stay path-scoped and deterministic.
- Write only small, bounded runtime records; route judgment to skills, tickets,
  or reviewers.
- Never auto-rewrite durable memory or context files from a hook.
- Stop hooks never do completion review; that lives in the issue's
  `Done / Proof`.

See the [runtime guide](../docs/guides/hooks-and-runtime.md) for
cross-hook contracts, configuration precedence, and telemetry state boundaries.
