---
title: Mechanism drawings
status: active
owner: skills/report-video
kind: reference
---

# Draw the thing working

Kenji, 22 Dec 2026, on a film made of labels and arrows: "this video is miising detailed animations explaining the
concepts like i was expecting animations showcasing the technical details". Labels tell; a moving drawing teaches.

Use a `scene` whenever the film says **how** something works (a rule, an algorithm, a flow of data, a race). `rows` stay
for one plain cause and effect ("nobody pressed it -> no file sent").

## Before drawing

1. **Read the code that decides**, never an older film or a PR's summary. Write each number and rule with its
   file. The first #4107 film said things the scanner's code does not do.
2. **Write `teaches`**: the idea as one sentence of cause and effect. If you cannot, the scene is not ready.
3. **One real example, followed all the way**: this wall, this ledge, these ten-centimetre tiles.
4. **One drawing that grows.** Later scenes reuse the same drawing (one file, chosen by `args.part`), so the viewer
   only learns what is new. To compare two rules, run both on the same example, side by side.

## While drawing

- **Work it out, do not fake it.** Put the real rule in the script (where a ray hits, which row matches) and let the
  picture follow from it. A hand-placed result can be wrong and look right.
- Something moves on every idea the voice says, at the word that says it.
- Name each part beside it, in at least 30 px type. No legend.
- Colour is state, as everywhere: red blocked or wrong, green counted or right, ink neutral, amber open.
- Show the failure happening (the ray stops here), then its result (this tile stays empty).
- Show the limit too: a rule that is better at one thing and worse at another says both.

## The file

An HTML fragment: markup, then one `<script>`. It sits under the scene's title label, 1920 px wide and 810 px high (980
with no label). The script may use:

| Name | What |
| --- | --- |
| `tl` | The film's paused GSAP timeline, in seconds from the start of this scene. All movement goes on it |
| `at("word")` | The second that word is spoken. Fails the check if the scene never says it |
| `dur` | The scene's length in seconds |
| `args` | The scene's `args` from plan.json, so one file serves several scenes |
| `$("css")` | An element of this drawing |

Every frame is drawn on its own, so nothing may depend on time passing outside `tl`: no `setTimeout`, no
`Math.random`, no `onUpdate` that adds up. Use `tl.fromTo` when the start value matters. Fonts on the page:
`Archivo Black`. Ids are shared by the whole film: use `$`, or put `{{sid}}` in an id.

```json
{"say": "A point on the wall fills that tile. But the ledge stops the laser, so tiles behind it stay empty.",
 "scene": "ledge.html", "args": {"part": "laser"},
 "teaches": "A laser ray fills the tile it lands on; the ledge blocks the lower rays, so the tiles behind it are never filled.",
 "labels": [{"text": "HOW THE LASER COUNTS", "size": "mid", "fill": "ink"}]}
```

```html
<svg viewBox="0 0 1920 810" width="100%" height="100%"><line class="ray" x1="300" y1="300" x2="300" y2="300" stroke="#d7262b" stroke-width="6"/></svg>
<script>tl.to($(".ray"), { attr: { x2: 1100, y2: 520 }, duration: 0.3, ease: "none" }, at("stops"));</script>
```

## Prove it teaches

`report_video.py --blind build/<slug>.mp4` shows a fresh Claude twelve silent frames of each drawing and asks how the
thing works; a second one compares that answer with `teaches`. Anything but YES means the drawing does not teach yet:
fix the drawing, not the sentence.
