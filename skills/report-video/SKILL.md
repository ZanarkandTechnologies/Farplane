---
name: report-video
description: "Use for \"make a bug report video\", \"show the team the fix\", \"feature update clip\" or the recap film owed after 30 min of work: a short voiced Vox-style paper-collage clip around real app footage."
source: local
template_uses:
  skill-template: "0.6.9"
allowed-tools: Read, Write, Bash
---

# Report Video

## Context

Use this to tell teammates about a bug fix or a new feature in a clip they will
actually watch: about 20 s, one idea per scene, a voice that reads each scene,
big paper labels that land on the spoken word, and the real app recording as
the proof. Built for a team with ADHD: no intro, no logo, colour carries the
state. It owns the clip, not the fix, the recording (use the project's preview
or walk tool) or the Slack post (sending under the operator's name needs their
OK). Outsider-facing videos go to `vox-video` or `hyperframes` instead.

A **recap film** (30 min of work since the last one) has its own story and
folder: read [recap](references/recap.md) before N2.

## Skill Signature

```text
report_video(recording_or_screenshots, story: broke | fixed | not_yet | you_do, audience?)
  -> final.mp4 + sheet.png + plan.json | blocked
reads: the real recording or screenshots, the PR or issue for facts and numbers
does: writes plan.json, runs scripts/report_video.py (voice, timing, scenes, check, render)
writes: <bundle>/plan.json, <bundle>/build/ (HyperFrames project, vo.wav, final MP4, sheet)
returns: MP4 path, contact sheet, transcript match, check result, spend
```

<!-- BEGIN FARPLANE_IMPORTANT_CHECKLIST -->
## Todo List

- [ ] **N1 — Get real footage of both states.**
  `change -> recording/screenshots of the broken and the fixed state | blocked`

  Rule: Every claim on screen needs a real frame behind it: record the live
  app (T3 preview recording, `tools/walk.mjs`, a screenshot tool), never AI
  images or mock-ups. Show what is still broken too; a report that hides the
  "not yet" part misleads the viewer. Note the second where each state shows.

  Example: `"rug" works on dev, "rugs" needs the release -> one recording typing both, rug at 1.0 s, rugs at 9.8 s`

  Point at it: a bug scene stops on the failure and boxes it with `marks`, dashed
  for something that should be there and is not. One plain cause and effect is
  `rows` of arrows. How something works (a rule, an algorithm, a race) is a
  moving drawing: a `scene` with `teaches`, its facts read from the code that
  decides ([scene](references/scene.md)). Neither is told as code. A plan with no screen recording is
  refused unless `no_ui` says why.

  Assert:
  - Each media scene names a file and a start second that shows its claim.
- [ ] **N2 — Write plan.json: one idea per scene, 3-7 scenes.**
  `facts + footage -> plan.json {slug, voice?, scenes[{say, media?, labels, stamp?}]}`

  Rule: Story order is hook (what the person saw) -> cause -> fixed (green
  stamp, real clip, the number) -> not yet (amber) -> what you do (usually
  "nothing" plus one thing to try). `say` is one or two short sentences, about
  2.8 words a second, about 55 words in all for 20 s. Labels: at most 4 a
  scene, 26 characters each, the number or noun the voice says, with `at` = the
  spoken word it lands on. Colour is state: red broke, green fixed, amber not
  yet, ink for neutral headers. Crop media to the part that changed (`crop`
  as ffmpeg `w:h:x:y`). Schema and a full example: [plan](references/plan.md).

  Assert:
  - Every number on a label appears in the PR, issue or footage.
  - The last scene says what the viewer does.
  - A film that explains how something works has at least one `scene` drawing.
- [ ] **N3 — Build, check and render.**
  `plan.json -> scripts/report_video.py -> final.mp4 + sheet.png | fix plan`

  Rule: Run `python3 <skills>/report-video/scripts/report_video.py plan.json`.
  It records one TTS take through treg (about $0.005), checks the transcript
  with whisper-cli, sets each scene start at the pause nearest its share of
  the words, cuts the footage, writes one HyperFrames scene file per scene,
  runs `hyperframes check` and renders. A refusal (too many labels, label too
  long, labels overflow, no pause between scenes) is fixed in plan.json, not
  in the script. Changing only labels or media: rerun with `--reuse-voice`.

  Two-part reports (a bug filed now, fixed later, as in auto-fix): part 1 is
  made at diagnosis and ends on what is still open (amber stamp, e.g.
  LOOKING INTO IT); part 2 is its own plan.json, made at resolution, and
  starts on the answer (green or red stamp). Each part keeps 3-7 scenes and
  the same voice. Join them with
  `report_video.py --join part1.mp4 part2.mp4 --to full.mp4`.

  Assert:
  - The script prints `check: passed`, a transcript match of at least 0.85, and the MP4 path.
- [ ] **N4 — Look at the sheet, then hand back.**
  `sheet.png + one frame per stamp -> deliver | fix plan`

  Rule: Read sheet.png and the frame just after each stamp: labels readable,
  nothing covering the part of the footage that proves the claim, the stamp on
  its word. Log the spend (`farplane spend add`). Posting it to a person or a
  channel is the operator's call unless they already asked for it.

  A bug or fix film also passes `report_video.py --blind FILM.mp4`: a fresh Claude
  that sees only silent frames must name what is wrong and where, and explain
  each drawing well enough to match its `teaches`. If not YES, fix the drawing.

  Assert:
  - The reply leads with the sheet, names the MP4 path, length, transcript match and spend.
<!-- END FARPLANE_IMPORTANT_CHECKLIST -->

## Gotchas

- A 4 s title card made the first rug report feel like a slide deck; the voiced
  version starts on the complaint in frame one.
- Showing only "rug" working would have hidden that "rugs" still failed until
  the release; the amber NOT YET scene kept the report honest.
- The rage-click report on the country flag (19 Dec) was built in two parts:
  12.7 s made when the issue came in, 17.3 s made once it turned out to be a
  bot, joined into one 30 s clip.
- Putting every scene in one HTML file failed `hyperframes check` (videos in
  timed wrappers show the wrong frames); the script writes one file per scene.

## Reference Map

- [recap](references/recap.md) - the film a thread owes after 30 min of work.
- [plan](references/plan.md) - N2: plan.json schema, label sizes, the rug
  report example plan.
- [scene](references/scene.md) - a drawing that teaches how something works.

## Output

```yaml
final: <bundle>/build/<slug>.mp4 (<seconds> s, 1920x1080, voiced)
sheet: <bundle>/build/sheet.png
transcript: <match> word match
check: passed
spend: <USD> logged
next: send to <who> | operator decides
```
