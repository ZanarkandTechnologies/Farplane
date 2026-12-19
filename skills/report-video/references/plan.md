---
title: report-video plan.json
status: active
owner: skills/report-video
kind: reference
---

# plan.json

| Field | Meaning |
| --- | --- |
| `slug` | MP4 file name |
| `voice` | Gemini TTS voice, default `Charon` (about 2.8 words a second) |
| `scenes[].say` | What the voice says in this scene: one or two short sentences |
| `scenes[].media` | Optional `{src, from?, crop?}`: an image or a video (relative to plan.json); `from` is the start second, `crop` is ffmpeg `w:h:x:y`. Shown as a pasted photo on the right |
| `scenes[].labels[]` | Up to 4 `{text, size?: big \| mid \| small, fill?: red \| green \| amber \| ink, at?}`; `at` is the spoken word it lands on, else they land 0.45 s apart |
| `scenes[].stamp` | Optional `{text, color: red \| green \| amber, at?, on_photo?}`: a rubber stamp slammed on, top left or over the photo |

Sizes: `big` 110 px (130 px in a scene with no media), `mid` 76 px, `small` 40 px mono.
A scene fits about four rows; the script refuses one that overflows.
With media the text column is about 800 px wide: keep big labels under 12 characters there.

Two-part reports: one plan.json per part (`p1/plan.json` at diagnosis, `p2/plan.json` at resolution), then `report_video.py --join p1/build/<slug1>.mp4 p2/build/<slug2>.mp4 --to full.mp4`.

Timing comes from the voice: scene N starts at the pause nearest its share of
the words, so keep each scene's `say` whole sentences.

## Example: the rug search report (19 Dec 2026, 24 s)

```json
{
 "slug": "rug-search-fix",
 "scenes": [
  {
   "say": "A teammate searched for rugs. He got junk.",
   "media": {
    "src": "rugs-results.png",
    "crop": "1120:1200:1440:0"
   },
   "labels": [
    {
     "text": "TEAMMATE SEARCHED",
     "size": "small",
     "fill": "ink"
    },
    {
     "text": "“RUGS”",
     "at": "rugs"
    }
   ],
   "stamp": {
    "text": "JUNK",
    "color": "red",
    "on_photo": true,
    "at": "junk"
   }
  },
  {
   "say": "Two bugs. The plural rugs never matched rug. And the slow AI search always went first.",
   "labels": [
    {
     "text": "2 BUGS",
     "fill": "ink"
    },
    {
     "text": "1  RUGS ≠ RUG",
     "fill": "red",
     "at": "plural"
    },
    {
     "text": "2  SLOW AI WENT FIRST",
     "fill": "red",
     "at": "and"
    }
   ]
  },
  {
   "say": "Now the fast search goes first. Rug finds seven thousand rugs in a fifth of a second.",
   "media": {
    "src": "rooms-shop.mp4",
    "from": 1.0,
    "crop": "1120:1200:1440:0"
   },
   "stamp": {
    "text": "FIXED",
    "color": "green"
   },
   "labels": [
    {
     "text": "FAST SEARCH GOES FIRST",
     "size": "small",
     "fill": "ink"
    },
    {
     "text": "7,596 RUGS",
     "size": "mid",
     "fill": "green",
     "at": "seven"
    },
    {
     "text": "0.2 s",
     "at": "fifth"
    }
   ]
  },
  {
   "say": "Rugs, plural, still waits for the next release.",
   "media": {
    "src": "rooms-shop.mp4",
    "from": 9.8,
    "crop": "1120:1200:1440:0"
   },
   "stamp": {
    "text": "NOT YET",
    "color": "amber"
   },
   "labels": [
    {
     "text": "“RUGS”"
    },
    {
     "text": "after the next release",
     "size": "small",
     "fill": "amber",
     "at": "next"
    }
   ]
  },
  {
   "say": "You: nothing to do. Try rug on dev today.",
   "labels": [
    {
     "text": "YOU DO:",
     "size": "small",
     "fill": "ink"
    },
    {
     "text": "NOTHING",
     "at": "nothing"
    },
    {
     "text": "TRY “RUG” ON DEV",
     "fill": "green",
     "at": "try"
    },
    {
     "text": "dev.oures.co · PR #4021",
     "size": "small",
     "at": "dev"
    }
   ]
  }
 ]
}
```
