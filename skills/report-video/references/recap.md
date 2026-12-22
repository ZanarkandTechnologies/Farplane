---
title: Recap film
status: active
owner: skills/report-video
kind: reference
---

# Recap film: teach the user what this thread did

Kenji, 22 Dec 2026: "i want all thread that has run something for more than 30 mins to always gen a video to
summarize what it has worked on, kinda for teaching me what happened vox style you know?"

Due when a thread has 30 minutes of work since its last recap film; the Stop gate asks. It covers only the work since
then. The viewer was away and remembers nothing.

1. **Folder:** `~/.farplane/recaps/<YYYY-MM-DD>-<slug>/plan.json`, with `slug` naming the subject.
2. **Story, 4 to 6 scenes, 30 to 60 s (80 to 150 words):**

| Scene | Says | Shows |
| --- | --- | --- |
| Ask | What you asked for, or what annoyed you | Your own words on a label, or the screen you complained about |
| Why | The one cause or idea to learn | How it works: a moving [`scene`](scene.md) drawing. One plain cause and effect: `rows`. Never code |
| Change | What works now that did not | Before and after pictures, or the app recorded |
| Proof | The number or the check | The chart, render or recording that shows it |
| Surprise | What broke or turned out untrue, if anything | The picture of it, red |
| Left | What is not done, and what you do | Amber stamp; `YOU DO: NOTHING` when that is true |

3. **Teach one thing.** Pick the finding he would retell to a friend. Skip file names, commit counts, tool names and
   the order you did things in. Explain any term the first time, in the voice.
4. **Pictures:** ones the thread already made (screenshots, renders, charts, clips); no new recording and no AI
   images. Work with a screen shows a clip of it. With no screen, set `no_ui` to the reason and use charts, drawings and `rows`.
5. **Honest:** a failed or unfinished part is in the film, not only in the text. No secrets, customers or home photos
   from customers.
6. **Build** in the background: `python3 <skills>/report-video/scripts/report_video.py plan.json` (about $0.005 and
   3 minutes; films on one machine queue by themselves). Look at `sheet.png`, fix the plan if a label covers the
   proof, log the spend.
7. **Hand over:** first line of the reply is `![<what it teaches>](/Users/.../.farplane/recaps/<folder>/build/<slug>.mp4)`.
