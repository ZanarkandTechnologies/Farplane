# Wireframe first

- **Event:** `PostToolUse`, matched to `Write` (Claude) and `apply_patch` (Codex).
- **Entrypoint:** `wireframe_first.py` (five-second timeout, no network, no judge).
- **Purpose:** the first new screen, panel or component file in a user turn
  (`.tsx`, `.jsx`, `.vue`, `.svelte`; not tests or stories), when the thread's
  last 3 user turns show no wireframe, returns one nudge: show a low-fi
  wireframe (grey boxes, real labels and data, one frame per state) where the
  user sees it, then keep building to it in the same turn. It waits for an
  answer only for a look call on a customer-facing screen or someone else's UI.
- **Why:** Kenji, 6 Dec 2026, on the Rooms Debugger thread, which created 5 new
  UI files with no wireframe before any: "it just makes features without
  showing me what its done, and it should automatically propose wiregrames
  instead of waiting on me to do so". Replayed on that transcript, the hook
  fires on all 5.

## What counts as a wireframe shown

An agent `html_render` / `html_preview` call, a published artifact, a FigJam or
Figma diagram call, a `Write` to a file named `*wireframe*`, `*mockup*` or
`*sketch*`, or an embedded image whose alt text or file name says wireframe,
mockup or sketch. A screenshot of a finished result does not count.

## Scope and failure behavior

Edits to existing files never trigger it, so small changes (a grid from 1x4 to
2x2, an icon swap) pass. One nudge per user turn, remembered in
`~/.farplane/wireframe-first/<session>.turn`. Malformed input or any error
returns nothing. Registration lives only in [`hooks/hooks.json`](../hooks.json);
the shown result itself is checked at Stop by the `visual` check in
[stop-gate](../stop-gate/README.md).
