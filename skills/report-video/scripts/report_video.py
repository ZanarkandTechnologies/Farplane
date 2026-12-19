#!/usr/bin/env python3
"""Build a voiced paper-collage report clip from plan.json.

usage: report_video.py plan.json [--out DIR] [--no-render] [--reuse-voice]
       report_video.py --join PART1.mp4 PART2.mp4 [...] --to FULL.mp4

Steps: TTS take (treg, Gemini Flash TTS) -> transcript check (whisper-cli)
-> scene starts from the voice's own pauses -> footage cuts (ffmpeg)
-> HyperFrames project (one scene file per scene) -> check -> render
-> contact sheet. Stdlib only; needs treg, ffmpeg, whisper-cli, npx.
"""
import argparse
import base64
import difflib
import json
import os
import random
import re
import shutil
import subprocess
import sys

COLORS = {"red": "#d7262b", "green": "#1f8a4c", "amber": "#b57b12", "ink": "#1d1a16"}
WHISPER_MODEL = os.path.expanduser("~/.cache/whisper-cpp/ggml-small.en.bin")
TEAR = 0.32
ROW = {"big": 200, "mid": 150, "small": 100}


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, text=True, capture_output=True, **kw)


def fail(msg):
    sys.exit(f"report_video: {msg}")


# ---------- plan ----------

def load_plan(path):
    plan = json.load(open(path))
    scenes = plan.get("scenes") or fail("plan has no scenes")
    if not 3 <= len(scenes) <= 7:
        fail(f"{len(scenes)} scenes; use 3-7 (one idea each)")
    base = os.path.dirname(os.path.abspath(path))
    for i, s in enumerate(scenes):
        if not s.get("say", "").strip():
            fail(f"scene {i + 1} has no 'say' line")
        if len(s.get("labels", [])) > 4:
            fail(f"scene {i + 1} has {len(s['labels'])} labels; 4 at most")
        for lab in s.get("labels", []):
            if len(lab["text"]) > 26:
                fail(f"label too long for one glance: {lab['text']!r}")
        if s.get("media"):
            m = s["media"]
            m["src"] = os.path.join(base, os.path.expanduser(m["src"]))
            if not os.path.exists(m["src"]):
                fail(f"scene {i + 1} media missing: {m['src']}")
    return plan


# ---------- voice ----------

def make_voice(plan, out, reuse):
    wav = os.path.join(out, "assets", "vo.wav")
    if reuse and os.path.exists(wav):
        return wav
    text = " ".join(s["say"].strip() for s in plan["scenes"])
    body = {"contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": plan.get("voice", "Charon")}}}}}
    bpath = os.path.join(out, "work", "tts.json")
    json.dump(body, open(bpath, "w"))
    r = run(["treg", "call", "google-ai.voice-gen.gemini-3-8-flash-tts", "--method", "POST",
             "--query", "model=gemini-3.8-flash-tts", "--file", bpath])
    print(r.stderr.strip().splitlines()[0] if r.stderr.strip() else "treg: tts done")
    d = json.loads(r.stdout)
    d = d.get("body", d)
    raw = base64.b64decode(d["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
    if raw[:4] == b"RIFF":
        open(wav, "wb").write(raw)
    else:
        pcm = os.path.join(out, "work", "vo.pcm")
        open(pcm, "wb").write(raw)
        run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", pcm, wav])
    return wav


def duration(path):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                      "-of", "csv=p=0", path]).stdout.strip())


def pauses(wav):
    r = subprocess.run(["ffmpeg", "-i", wav, "-af", "silencedetect=noise=-35dB:d=0.22", "-f", "null", "-"],
                       text=True, capture_output=True)
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    return list(zip(starts, ends))


def transcript_check(plan, wav, out):
    if not os.path.exists(WHISPER_MODEL) or not shutil.which("whisper-cli"):
        return "skipped (no whisper-cli or model)"
    w16 = os.path.join(out, "work", "vo16.wav")
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-ar", "16000", "-ac", "1", w16])
    heard = run(["whisper-cli", "-m", WHISPER_MODEL, "-f", w16, "-np", "-nt"]).stdout
    norm = lambda t: re.sub(r"[^a-z0-9 ]", " ", t.lower()).split()
    said = norm(" ".join(s["say"] for s in plan["scenes"]))
    ratio = difflib.SequenceMatcher(None, said, norm(heard)).ratio()
    open(os.path.join(out, "work", "transcript.txt"), "w").write(heard)
    return f"{ratio:.2f} word match"


def scene_starts(plan, total, gaps):
    """Each scene boundary = the pause nearest its word-count share of the take."""
    words = [len(s["say"].split()) for s in plan["scenes"]]
    starts, used, acc = [0.0], set(), 0
    for w in words[:-1]:
        acc += w
        guess = total * acc / sum(words)
        cands = [(abs((a + b) / 2 - guess), i) for i, (a, b) in enumerate(gaps)
                 if i not in used and b > starts[-1] + 1.0]
        if not cands:
            fail("could not find a pause between scenes; shorten or split the lines")
        _, i = min(cands)
        used.add(i)
        starts.append(round(gaps[i][1] - 0.05, 3))
    return starts


# ---------- media ----------

def prep_media(scene, idx, dur, out):
    m = scene.get("media")
    if not m:
        return None
    src = m["src"]
    vf = (f"crop={m['crop']}," if m.get("crop") else "") + "scale=-2:900"
    if src.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
        name = f"m{idx}.png"
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-vf", vf, os.path.join(out, "assets", name)])
        return {"kind": "img", "src": f"assets/{name}"}
    name = f"m{idx}.mp4"
    run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(m.get("from", 0)), "-t", f"{dur + 0.6:.2f}",
         "-i", src, "-vf", vf + ",fps=30", "-an", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p",
         os.path.join(out, "assets", name)])
    return {"kind": "video", "src": f"assets/{name}"}


# ---------- HyperFrames ----------

rng = random.Random(7)


def torn(edges, jag, steps):
    j = lambda: rng.uniform(0, jag)
    pts = [(i * 100 / steps, j() if "t" in edges else 0) for i in range(steps + 1)]
    pts += [(100 - (j() if "r" in edges else 0), i * 100 / steps) for i in range(1, steps + 1)]
    pts += [(i * 100 / steps, 100 - (j() if "b" in edges else 0)) for i in range(steps - 1, -1, -1)]
    pts += [(j() if "l" in edges else 0, i * 100 / steps) for i in range(steps - 1, 0, -1)]
    return "polygon(" + ",".join(f"{x:.2f}% {y:.2f}%" for x, y in pts) + ")"


CSS = """
#root { position:absolute; inset:0; font-family:'Archivo Black', sans-serif; color:#1d1a16; }
.sheet { position:absolute; inset:0; clip-path:%s; background:
  radial-gradient(circle at 20%% 30%%, rgba(255,255,255,.35), transparent 40%%),
  radial-gradient(circle at 80%% 70%%, rgba(120,90,50,.10), transparent 45%%), #efe4cc; }
.photo { position:absolute; top:90px; right:150px; width:840px; height:900px; background:#fff;
  box-shadow:0 18px 40px rgba(60,40,10,.35); }
.photo video, .photo img { position:absolute; left:16px; top:16px; width:808px; height:868px; object-fit:cover; }
.label { position:absolute; left:150px; background:#fbf8f1; line-height:1; white-space:nowrap;
  box-shadow:0 8px 16px rgba(60,40,10,.25); }
.big { font-size:110px; padding:26px 46px 20px; }
.mid { font-size:76px; padding:22px 38px 16px; }
.small { font-size:40px; padding:14px 26px 10px; font-family:'Space Mono', monospace; font-weight:700; }
.stamp { position:absolute; font-size:120px; padding:10px 36px 2px; border:12px solid currentColor;
  border-radius:10px; line-height:1; }
"""

HELPERS = """
const tear = (id, t) => tl.fromTo(id, { x: 1980 }, { x: 0, duration: %s, ease: "power3.out" }, t);
const slap = (id, t, rot) => tl.fromTo(id, { scale: 0.4, opacity: 0, rotation: rot - 8 },
  { scale: 1, opacity: 1, rotation: rot, duration: 0.22, ease: "back.out(2.4)" }, t);
const stamp = (id, t, rot) => { tl.fromTo(id, { scale: 2.6, opacity: 0, rotation: rot + 10 },
  { scale: 1, opacity: 1, rotation: rot, duration: 0.16, ease: "power4.in" }, t);
  tl.fromTo(id, { x: -8 }, { x: 0, duration: 0.14, ease: "elastic.out(1,0.3)" }, t + 0.16); };
""" % TEAR


def esc(t):
    return (t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def word_time(say, word, dur):
    """When a word is spoken inside the scene, by its share of the line's words."""
    words = [re.sub(r"[^a-z0-9]", "", w.lower()) for w in say.split()]
    key = re.sub(r"[^a-z0-9]", "", word.lower())
    idx = next((i for i, w in enumerate(words) if w.startswith(key)), None)
    return None if idx is None else max(0.2, dur * idx / max(1, len(words)) - 0.1)


def scene_html(sid, i, s, media, dur, first):
    rot = lambda k: [-2, 1.5, -1.5, 2, -1][k % 5]
    parts, anim = [], []
    if not first:
        anim.append(f'tear("#{sid}-sheet", 0);')
    if media:
        tag = (f'<img id="{sid}-m" src="{media["src"]}" alt="" />' if media["kind"] == "img" else
               f'<video id="{sid}-m" class="clip" data-start="0" data-duration="{dur:.3f}" '
               f'src="{media["src"]}" muted playsinline></video>')
        parts.append(f'<div id="{sid}-photo" class="photo">{tag}</div>')
        r = -3 if i % 2 == 0 else 2.5
        if first:
            anim.append(f'tl.fromTo("#{sid}-photo", {{ y: 900, rotation: 6 }}, '
                        f'{{ y: 0, rotation: {r}, duration: 0.4, ease: "power3.out" }}, 0);')
        else:
            anim.append(f'tl.fromTo("#{sid}-photo", {{ rotation: 0 }}, '
                        f'{{ rotation: {r}, duration: 0.4, ease: "power2.out" }}, 0);')
    top, n = 140, 0
    st = s.get("stamp")
    times = []
    if st and not st.get("on_photo"):
        color = COLORS.get(st.get("color", "red"), st.get("color"))
        parts.append(f'<div id="{sid}-stamp" class="stamp" style="left:150px;top:{top}px;color:{color}">'
                     f'{esc(st["text"])}</div>')
        top += 230
    for k, lab in enumerate(s.get("labels", [])):
        size = lab.get("size", "big")
        fill = lab.get("fill")
        style = f"top:{top}px;" + (f"background:{COLORS.get(fill, fill)};color:{'#efe4cc' if fill == 'ink' else '#fff'};" if fill else "")
        if not media and size == "big":
            style += "font-size:130px;"
        clip = torn("lrtb", 1.2 if size != "small" else 0.5, 22)
        parts.append(f'<div id="{sid}-l{k}" class="label {size}" style="{style}clip-path:{clip}">{esc(lab["text"])}</div>')
        top += ROW[size] + (20 if not media else 0)
        t = word_time(s["say"], lab["at"], dur) if lab.get("at") else None
        times.append(t if t is not None else 0.25 + 0.45 * k)
        n += 1
    if top > 1000:
        fail(f"scene {i + 1}: labels overflow the frame; drop one or make it small")
    if st and st.get("on_photo") and media:
        color = COLORS.get(st.get("color", "red"), st.get("color"))
        parts.append(f'<div id="{sid}-stamp" class="stamp" style="left:1180px;top:430px;color:{color}">'
                     f'{esc(st["text"])}</div>')
    if st:
        t = word_time(s["say"], st["at"], dur) if st.get("at") else 0.25
        anim.append(f'stamp("#{sid}-stamp", {t:.2f}, {-12 if st.get("on_photo") else -7});')
    for k, t in enumerate(times):
        anim.append(f'slap("#{sid}-l{k}", {t:.2f}, {rot(k)});')
    return f"""<template>
<style>{CSS % torn("l", 2.2, 40)}</style>
<div id="root" data-composition-id="{sid}" data-width="1920" data-height="1080">
  <div id="{sid}-sheet" class="sheet">
    {chr(10).join('    ' + p for p in parts)}
  </div>
</div>
<script>
const tl = gsap.timeline({{ paused: true }});
{HELPERS}
{chr(10).join(anim)}
window.__timelines["{sid}"] = tl;
</script>
</template>
"""


def index_html(starts, durs, end, vo_dur):
    hosts = []
    for i, (st, d) in enumerate(zip(starts, durs)):
        sid = f"s{i + 1}"
        hosts.append(f'    <div id="{sid}" data-composition-id="{sid}" data-composition-src="compositions/{sid}.html" '
                     f'data-start="{st}" data-duration="{d:.3f}" data-track-index="{i + 1}" data-track-kind="graphics" '
                     f'data-width="1920" data-height="1080" style="position:absolute;inset:0;z-index:{i + 1}"></div>')
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=1920, height=1080" />
<script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
<style>* {{ margin:0; padding:0; box-sizing:border-box; }}
html, body {{ width:1920px; height:1080px; overflow:hidden; background:#efe4cc; }}
#root {{ position:relative; width:100%; height:100%; }}</style>
</head>
<body>
  <div id="root" data-composition-id="main" data-start="0" data-duration="{end:.2f}" data-width="1920" data-height="1080">
{chr(10).join(hosts)}
    <audio id="vo" class="clip" data-start="0" data-duration="{vo_dur:.2f}" data-track-index="9" src="assets/vo.wav"></audio>
  </div>
  <script>window.__timelines["main"] = gsap.timeline({{ paused: true }});</script>
</body>
</html>
"""


def join(parts, to):
    """Two-part reports: the bug part made at diagnosis + the ending made at resolution."""
    for p in parts:
        if not os.path.exists(p):
            fail(f"part missing: {p}")
    ins = sum((["-i", p] for p in parts), [])
    chain = "".join(f"[{i}:v][{i}:a]" for i in range(len(parts)))
    run(["ffmpeg", "-y", "-loglevel", "error", *ins, "-filter_complex",
         f"{chain}concat=n={len(parts)}:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-c:a", "aac", to])
    print(f"joined {len(parts)} parts, {duration(to):.1f} s\nfinal {to}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan", nargs="?")
    ap.add_argument("--out")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--reuse-voice", action="store_true")
    ap.add_argument("--join", nargs="+", metavar="PART")
    ap.add_argument("--to")
    a = ap.parse_args()
    if a.join:
        return join(a.join, a.to or fail("--join needs --to FULL.mp4"))
    if not a.plan:
        fail("give plan.json, or --join PART1.mp4 PART2.mp4 --to FULL.mp4")
    plan = load_plan(a.plan)
    out = os.path.abspath(a.out or os.path.join(os.path.dirname(os.path.abspath(a.plan)), "build"))
    for d in ("assets", "compositions", "work"):
        os.makedirs(os.path.join(out, d), exist_ok=True)
    json.dump({"paths": {"blocks": "compositions", "components": "compositions/components", "assets": "assets"},
               "media": {"autoProxy": True}}, open(os.path.join(out, "hyperframes.json"), "w"), indent=2)

    wav = make_voice(plan, out, a.reuse_voice)
    vo_dur = duration(wav)
    check = transcript_check(plan, wav, out)
    starts = scene_starts(plan, vo_dur, pauses(wav))
    end = round(vo_dur + 1.8, 2)
    bounds = starts[1:] + [end]
    durs = [b - s + (TEAR if i + 1 < len(starts) else 0) for i, (s, b) in enumerate(zip(starts, bounds))]
    for i, s in enumerate(plan["scenes"]):
        media = prep_media(s, i + 1, bounds[i] - starts[i], out)
        open(os.path.join(out, "compositions", f"s{i + 1}.html"), "w").write(
            scene_html(f"s{i + 1}", i, s, media, bounds[i] - starts[i], i == 0))
    open(os.path.join(out, "index.html"), "w").write(index_html(starts, durs, end, vo_dur))

    chk = subprocess.run(["npx", "hyperframes", "check"], cwd=out, capture_output=True, text=True)
    errs = re.findall(r"^\s+✗.*$", chk.stdout, re.M)
    print(f"voice {vo_dur:.1f} s, transcript {check}; scene starts {starts}; film {end} s")
    print("check:", "passed" if chk.returncode == 0 else "FAILED")
    for e in errs[:8]:
        print(e[:240])
    if chk.returncode != 0 or a.no_render:
        sys.exit(chk.returncode)
    mp4 = os.path.join(out, f"{plan.get('slug', 'report')}.mp4")
    run(["npx", "hyperframes", "render", "--output", mp4], cwd=out)
    picks = [st + (b - st) * 0.8 for st, b in zip(starts, bounds)]
    sel = "+".join(f"eq(n\\,{int(t * 30)})" for t in picks)
    sheet = os.path.join(out, "sheet.png")
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp4, "-vf",
         f"select='{sel}',scale=640:-1,tile={min(3, len(picks))}x{(len(picks) + 2) // 3}",
         "-frames:v", "1", sheet])
    print(f"final {mp4}\nsheet {sheet}")


if __name__ == "__main__":
    main()
