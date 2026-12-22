#!/usr/bin/env python3
"""Build a voiced paper-collage report clip from plan.json.

usage: report_video.py plan.json [--out DIR] [--no-render] [--reuse-voice]
       report_video.py --join PART1.mp4 PART2.mp4 [...] --to FULL.mp4
       report_video.py --blind FILM.mp4     what someone who only sees the film, muted, says is wrong,
                                            and whether each `teaches` scene really teaches its idea

Steps: TTS take (treg, Gemini Flash TTS; without treg a free voice on this
machine: hyperframes tts, Kokoro) -> transcript check (whisper-cli)
-> scene starts from the voice's own pauses -> footage cuts (ffmpeg)
-> HyperFrames project (one scene file per scene) -> check -> render
-> contact sheet, and look.png: the frame with the marks on it. Stdlib only;
needs ffmpeg and npx; treg and whisper-cli when present.
"""
import argparse
import base64
import difflib
import fcntl
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

COLORS = {"red": "#d7262b", "green": "#1f8a4c", "amber": "#b57b12", "ink": "#1d1a16"}
WHISPER_MODEL = os.path.expanduser("~/.cache/whisper-cpp/ggml-small.en.bin")
TEAR = 0.32
ROW = {"big": 200, "mid": 150, "small": 100}
FONT = {"big": 110, "mid": 76, "small": 40}
VOICE_PY = os.path.expanduser("~/.local/share/film-voice/bin/python")  # a venv with kokoro-onnx and soundfile
WIN_W, WIN_H, SPEED_MAX = 860, 940, 2.2  # a take's window on the page; a recording is never played faster than this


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
        if len(s.get("rows", [])) > 4 or (s.get("rows") and s.get("media")):
            fail(f"scene {i + 1}: rows (a cause or a fix as arrows) take 4 at most and a page of their own, without media")
        if s.get("teaches") and not s.get("scene"):
            fail(f"scene {i + 1} teaches {s['teaches']!r} with words only; draw the thing working in a `scene` file (references/scene.md)")
        if s.get("scene"):
            load_scene(s, base, i + 1)
        if s.get("media", {}).get("take"):
            load_take(s["media"], base, i + 1)
        elif s.get("media"):
            m = s["media"]
            m["src"] = os.path.join(base, os.path.expanduser(m["src"]))
            if not os.path.exists(m["src"]):
                fail(f"scene {i + 1} media missing: {m['src']}")
    broken = [m for s in scenes if (m := s.get("media", {})).get("ending") == "broken"]
    if broken and not any(m["marks"] for m in broken):
        fail("a bug nobody can see: name the `marks` of the broken take (box what is wrong, or what should be there)")
    clips = [s for s in scenes if s.get("media", {}).get("src", "").lower().endswith((".mp4", ".mov", ".webm"))]
    if not clips and not str(plan.get("no_ui", "")).strip():
        fail("quote the UI: at least one scene needs a real recording of the screen (or say why there is none in \"no_ui\")")
    return plan


def load_scene(s, base, n):
    """scene: an HTML fragment (markup, style, script) that draws a mechanism and moves it on `tl`; see references/scene.md."""
    if s.get("rows") or s.get("media") or s.get("stamp"):
        fail(f"scene {n}: a drawing has the page to itself; no rows, media or stamp beside it")
    if len(s.get("labels", [])) > 1:
        fail(f"scene {n}: one title label with a drawing; name its parts inside the drawing, next to them")
    if not str(s.get("teaches", "")).strip():
        fail(f"scene {n}: say in `teaches` the one idea the drawing must get across; --blind checks it")
    path = os.path.join(base, os.path.expanduser(s["scene"]))
    if not os.path.exists(path):
        fail(f"scene {n}: no drawing at {path}")
    s["html"] = open(path).read()
    if not re.search(r"\btl\.(to|from|fromTo)\(", s["html"]):
        fail(f"scene {n}: {s['scene']} never moves; animate the mechanism on `tl`")


def load_take(m, base, n):
    """media {take, from?, until?, marks: [{name, text, at?}]}: a product-demo capture_ui.mjs recording, its finger and its marks."""
    d = os.path.join(base, os.path.expanduser(m["take"]))
    facts = os.path.join(d, "taps.json")
    if not os.path.exists(facts):
        fail(f"scene {n}: no recording in {d}; run capture_ui.mjs first")
    t = json.load(open(facts))
    if t.get("failed"):
        fail(f"scene {n}: its recording failed: {t['failed']}")
    named = {k["name"]: k for k in t["marks"]}
    for k in m.setdefault("marks", []):
        if k["name"] not in named:
            fail(f"scene {n}: the recording has no mark {k['name']!r}; it has {list(named)}")
        if len(k["text"]) > 26:
            fail(f"mark too long for one glance: {k['text']!r}")
        k.update({x: named[k["name"]].get(x) for x in ("t", "box", "missing")})
    m["from"] = m.get("from", 0)
    m["until"] = min(m.get("until", max([k["t"] + 0.3 for k in m["marks"]], default=t["seconds"])), t["seconds"])
    m.update(src=os.path.join(d, "clip.mp4"), size=t["size"], ending=t.get("ending"),
             taps=[cut_in(x, m["from"]) for x in t["taps"] if x.get("end", x["t"]) >= m["from"] and x["t"] <= m["until"]])


def cut_in(tap, start):
    """A drag already under way when the scene starts begins where the finger is by then."""
    if tap["t"] >= start:
        return tap
    k = (start - tap["t"]) / (tap["end"] - tap["t"])
    return {**tap, "t": start, "x": tap["x"] + (tap["to"][0] - tap["x"]) * k, "y": tap["y"] + (tap["to"][1] - tap["y"]) * k}


# ---------- voice ----------

def local_voice(plan, out, wav):
    """The free voice of this machine: one file per scene, joined with a pause that is longer than any inside a line."""
    env = dict(os.environ, **({"HYPERFRAMES_PYTHON": VOICE_PY} if os.path.exists(VOICE_PY) else {}))
    parts, starts, at = [], [], 0.0
    for i, s in enumerate(plan["scenes"]):
        p = os.path.join(out, "work", f"say{i}.wav")
        r = subprocess.run([*find_hyperframes_cmd(), "tts", s["say"], "--voice", plan.get("local_voice", "am_michael"), "-o", p],
                           text=True, capture_output=True, env=env)
        if r.returncode or not os.path.exists(p):
            fail(f"no voice: treg is not here and the free one failed ({(r.stderr or r.stdout).strip()[-200:]}); "
                 f"python3 -m venv {os.path.dirname(os.path.dirname(VOICE_PY))} and pip install kokoro-onnx soundfile in it")
        starts.append(round(at, 3))
        at += duration(p) + 0.45
        parts.append(p)
    ins = sum((["-i", p] for p in parts), [])
    pads = ";".join(f"[{i}:a]apad=pad_dur=0.45[a{i}]" for i in range(len(parts)))
    run(["ffmpeg", "-y", "-loglevel", "error", *ins, "-filter_complex",
         pads + ";" + "".join(f"[a{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1[a]", "-map", "[a]", wav])
    json.dump(starts, open(os.path.join(out, "work", "starts.json"), "w"))
    return wav


def make_voice(plan, out, reuse):
    wav = os.path.join(out, "assets", "vo.wav")
    if reuse and os.path.exists(wav):
        return wav
    known = os.path.join(out, "work", "starts.json")
    if os.path.exists(known):
        os.remove(known)
    if not shutil.which("treg"):
        return local_voice(plan, out, wav)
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
    if m.get("take"):
        first = min((word_time(scene["say"], k["at"], dur) or dur if k.get("at") else dur * 0.5 for k in m["marks"]), default=dur - 0.3)
        part = m["until"] - m["from"]
        rate = max(1.0, part / max(0.5, first - 0.7))  # the recording ends, and the screen stops, before the first mark lands
        if rate > SPEED_MAX:
            fail(f"scene {idx}: {part:.1f} s of recording before a mark at {first:.1f} s; say more, or start it later with `from`")
        m.update(rate=rate, stop=part / rate)
        name = f"m{idx}.mp4"
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(m["from"]), "-t", f"{part:.3f}", "-i", src, "-vf",
             f"setpts=PTS/{rate:.4f},fps=30,tpad=stop_mode=clone:stop_duration={max(0.1, dur + 1 - part / rate):.2f}",
             "-an", "-c:v", "libx264", "-crf", "18", "-g", "15", "-pix_fmt", "yuv420p", os.path.join(out, "assets", name)])
        return {"kind": "take", "src": f"assets/{name}"}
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


TAKE_CSS = """
.mount { position:absolute; left:0; top:0; background:#fff; box-shadow:0 20px 44px rgba(60,40,10,.34); overflow:hidden; }
.cam { position:absolute; left:16px; top:16px; transform-origin:0 0; }
.cam video { position:absolute; left:0; top:0; width:100%; height:100%; }
.dot, .ring { position:absolute; left:-17px; top:-17px; width:34px; height:34px; border-radius:50%; }
.dot { background:rgba(215,38,43,.5); border:3px solid #fff; box-shadow:0 3px 10px rgba(0,0,0,.4); }
.ring { border:4px solid #d7262b; opacity:0; }
.box { position:absolute; border:8px solid; border-radius:10px; opacity:0; }
.tag { position:absolute; color:#fff; font-size:34px; line-height:1; padding:12px 16px 9px; white-space:nowrap; opacity:0; }
.row { position:absolute; left:150px; width:1620px; height:140px; }
.row .card { position:absolute; top:0; height:124px; width:560px; background:#fbf8f1; box-shadow:0 8px 16px rgba(60,40,10,.25);
  display:flex; align-items:center; justify-content:center; font-size:46px; padding-top:6px; text-align:center; }
.row .to { left:1060px; }
.row svg { position:absolute; left:580px; top:0; }
"""


def take_html(sid, m, s, dur):
    """The real screen, whole while the finger works; then it stops, pushes in on the marks and boxes them one by one."""
    W, H = m["size"]
    z0 = min(WIN_W / W, WIN_H / H)
    right, top = 1920 - 130, (1080 - WIN_H - 32) / 2
    spot = lambda w, h: f"x: {right - 16 - WIN_W / 2 - w / 2 - 16:.0f}, y: {top + (WIN_H - h) / 2:.0f}, width: {w + 32:.0f}, height: {h + 32:.0f}"
    T = lambda t: (t - m["from"]) / m["rate"]
    html = [f'<div id="{sid}-mount" class="mount"><div id="{sid}-cam" class="cam" style="width:{W}px;height:{H}px;">'
            f'<video id="{sid}-m" class="clip" data-start="0" data-duration="{dur + TEAR:.3f}" src="{{src}}" muted playsinline></video>'
            f'<div id="{sid}-ring" class="ring"></div><div id="{sid}-dot" class="dot"></div></div>']
    anim = [f'gsap.set("#{sid}-mount", {{ {spot(W * z0, H * z0)} }});', f'gsap.set("#{sid}-cam", {{ scale: {z0:.4f} }});']
    if not m["taps"]:
        anim.append(f'gsap.set("#{sid}-dot", {{ opacity: 0 }});')
    for i, t in enumerate(m["taps"]):
        at = T(t["t"])
        anim += [f'tl.to("#{sid}-dot", {{ x: {t["x"]:.0f}, y: {t["y"]:.0f}, duration: {0.35 if i else 0.01} }}, {max(0.02, at - 0.4):.3f});',
                 f'tl.fromTo("#{sid}-ring", {{ x: {t["x"]:.0f}, y: {t["y"]:.0f}, scale: 0.4, opacity: 0.9 }}, {{ scale: 2.1, opacity: 0, duration: 0.45, immediateRender: false }}, {at:.3f});']
        if t.get("to"):
            anim.append(f'tl.to("#{sid}-dot", {{ x: {t["to"][0]}, y: {t["to"][1]}, duration: {max(0.2, T(t["end"]) - at):.3f}, ease: "none" }}, {at + 0.01:.3f});')
    seen = None
    if m["marks"]:
        stop = m["stop"]
        x0, y0 = min(k["box"][0] for k in m["marks"]), min(k["box"][1] for k in m["marks"])
        x1, y1 = max(k["box"][0] + k["box"][2] for k in m["marks"]), max(k["box"][1] + k["box"][3] for k in m["marks"])
        z = max(z0, min(WIN_W / min(W, x1 - x0 + 40), WIN_H / min(H, (y1 - y0) * 1.5 + 60), z0 * 2.6))
        w, h = min(WIN_W, W * z), min(WIN_H, H * z)
        clamp = lambda c, win, full: min(0, max(win - full * z, win / 2 - c * z))
        dx, dy = clamp((x0 + x1) / 2, w, W), clamp((y0 + y1) / 2, h, H)
        anim += [f'tl.to("#{sid}-dot", {{ opacity: 0, duration: 0.15 }}, {stop:.3f});',
                 f'tl.to("#{sid}-mount", {{ {spot(w, h)}, duration: 0.45, ease: "power2.inOut" }}, {stop:.3f});',
                 f'tl.to("#{sid}-cam", {{ scale: {z:.4f}, x: {dx:.1f}, y: {dy:.1f}, duration: 0.45, ease: "power2.inOut" }}, {stop:.3f});']
        last, placed = stop + 0.4, []
        for n, k in enumerate(m["marks"]):
            color = COLORS["green"] if m.get("ending") == "fixed" else COLORS["red"]
            bx, by = max(4, k["box"][0] * z + dx), max(4, k["box"][1] * z + dy)
            bw, bh = min(w - 4, (k["box"][0] + k["box"][2]) * z + dx) - bx, min(h - 4, (k["box"][1] + k["box"][3]) * z + dy) - by
            tw = 32 + 24.5 * (len(k["text"]) + 2)
            tx, ty = min(max(4, bx), max(4, w - tw - 4)), by - 52
            if k["missing"]:
                tx, ty = bx + max(0, (bw - tw) / 2), by + (bh - 54) / 2  # said where it should be
            elif ty < 4:
                ty = by + 12
            while any(abs(ty - q) < 58 and abs(tx - p) < tw for p, q in placed):
                ty += 60
            placed.append((tx, ty))
            t = max(last + 0.15, word_time(s["say"], k["at"], dur) or 0) if k.get("at") else last + 0.2 + 0.35 * n
            last = seen = t
            fill = f"background:{color}22;" if k["missing"] else ""
            html += [f'<div id="{sid}-b{n}" class="box" style="left:{bx + 16:.0f}px;top:{by + 16:.0f}px;width:{bw:.0f}px;height:{bh:.0f}px;color:{color};border-color:{color};border-style:{"dashed" if k["missing"] else "solid"};{fill}"></div>',
                     f'<div id="{sid}-t{n}" class="tag" style="left:{tx + 16:.0f}px;top:{ty + 16:.0f}px;background:{color}">{n + 1}&nbsp; {esc(k["text"])}</div>']
            anim += [f'tl.fromTo("#{sid}-b{n}", {{ scale: 1.25, opacity: 0 }}, {{ scale: 1, opacity: 1, duration: 0.25, ease: "power3.out" }}, {t:.2f});',
                     f'tl.fromTo("#{sid}-t{n}", {{ scale: 0.5, opacity: 0 }}, {{ scale: 1, opacity: 1, duration: 0.22, ease: "back.out(2)" }}, {t + 0.12:.2f});']
    m["seen"] = seen
    return "".join(html) + "</div>", anim


def rows_html(sid, s, dur, top):
    """A cause or a fix as arrows: {from, to, ok, fixed?}. ok: a green arrow arrives; not ok: a red one breaks off. `fixed` is the spoken word at which a broken row turns green."""
    html, anim = [], []
    for n, row in enumerate(s["rows"]):
        y, at = top + n * 165, 0.3 + 0.45 * n
        t = word_time(s["say"], row["at"], dur) if row.get("at") else None
        at = t if t is not None else at
        good = (f'<svg id="{sid}-g{n}" width="470" height="124"{"" if row.get("ok") else chr(32) + "style=" + chr(34) + "opacity:0" + chr(34)}><path d="M10 62 H440 M405 28 L445 62 L405 96" fill="none" stroke="{COLORS["green"]}" stroke-width="14"/></svg>')
        bad = "" if row.get("ok") else (f'<svg id="{sid}-x{n}" width="470" height="124"><path d="M10 62 H170" fill="none" stroke="{COLORS["red"]}" stroke-width="14" stroke-dasharray="30 18"/>'
                                        f'<path d="M205 27 L275 97 M275 27 L205 97" stroke="{COLORS["red"]}" stroke-width="16"/></svg>')
        faded = "" if row.get("ok") else "opacity:.35;"
        html.append(f'<div id="{sid}-r{n}" class="row" style="top:{y}px"><div class="card">{esc(row["from"])}</div>{good}{bad}<div id="{sid}-to{n}" class="card to" style="{faded}">{esc(row["to"])}</div></div>')
        anim.append(f'tl.fromTo("#{sid}-r{n}", {{ x: -80, opacity: 0 }}, {{ x: 0, opacity: 1, duration: 0.3, ease: "power3.out" }}, {at:.2f});')
        if row.get("fixed"):
            f = max(at + 0.5, (word_time(s["say"], row["fixed"], dur) or dur * 0.6) + 0.12 * n)
            anim += [f'tl.to("#{sid}-x{n}", {{ opacity: 0, duration: 0.15 }}, {f:.2f});', f'tl.to("#{sid}-g{n}", {{ opacity: 1, duration: 0.15 }}, {f:.2f});',
                     f'tl.fromTo("#{sid}-to{n}", {{ opacity: 0.35, scale: 1 }}, {{ opacity: 1, scale: 1.04, duration: 0.2, immediateRender: false }}, {f:.2f});']
    return html, anim


def drawing_html(sid, s, dur):
    """The drawing below the title, and what its script may use: tl, dur, args, at(word) and $(selector)."""
    words = {w: word_time(s["say"], w, dur) for w in {re.sub(r"[^a-z0-9]", "", w.lower()) for w in s["say"].split()} if w}
    body = s["html"].replace("{{sid}}", sid)
    scripts = "\n".join(re.findall(r"<script>(.*?)</script>", body, re.S))
    markup = re.sub(r"<script>.*?</script>", "", body, flags=re.S)
    top = 230 if s.get("labels") else 60
    html = f'<div id="{sid}-draw" style="position:absolute;left:0;top:{top}px;width:1920px;height:{1080 - top - 40}px">{markup}</div>'
    script = f"""{{
const dur = {dur:.3f}, args = {json.dumps(s.get("args", {}))}, words = {json.dumps(words)};
const at = (word) => {{ const t = words[word.toLowerCase().replace(/[^a-z0-9]/g, "")]; if (t == null) throw new Error("not spoken in this scene: " + word); return t; }};
const $ = (sel) => document.querySelector("#{sid}-draw " + sel);
{scripts}
}}"""
    return html, script


def scene_html(sid, i, s, media, dur, first):
    rot = lambda k: [-2, 1.5, -1.5, 2, -1][k % 5]
    parts, anim = [], []
    if not first:
        anim.append(f'tear("#{sid}-sheet", 0);')
    if media and media["kind"] == "take":
        html, moves = take_html(sid, s["media"], s, dur)
        parts.append(html.replace("{src}", media["src"]))
        anim += moves
    elif media:
        tag = (f'<img id="{sid}-m" src="{media["src"]}" alt="" />' if media["kind"] == "img" else
               f'<video id="{sid}-m" class="clip" data-start="0" data-duration="{dur + TEAR:.3f}" '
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
        if not media:  # one line, and never past the page's right margin
            style += f"font-size:{min(130 if size == 'big' else FONT[size], int(1520 / (0.76 * len(lab['text']))))}px;"
        elif media:  # beside the picture: a longer label is set smaller, never under it
            style += f"font-size:{min(FONT[size], int(690 / (0.72 * len(lab['text'])))) if size != 'small' else 34}px;"
        clip = torn("lrtb", 1.2 if size != "small" else 0.5, 22)
        parts.append(f'<div id="{sid}-l{k}" class="label {size}" style="{style}clip-path:{clip}">{esc(lab["text"])}</div>')
        top += ROW[size] + (20 if not media else 0)
        t = word_time(s["say"], lab["at"], dur) if lab.get("at") else None
        times.append(t if t is not None else 0.25 + 0.45 * k)
        n += 1
    if s.get("scene"):
        html, script = drawing_html(sid, s, dur)
        parts.append(html)
        anim.append(script)
    if s.get("rows"):
        html, moves = rows_html(sid, s, dur, top + 20)
        parts += html
        anim += moves
        top += 20 + 165 * len(s["rows"])
    if top > 1060 if s.get("rows") else top > 1000:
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
<style>{CSS % torn("l", 2.2, 40)}{TAKE_CSS}</style>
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


def find_hyperframes_cmd():
    """Prefer the newest cached npx hyperframes binary to avoid repeated npm resolution."""
    npx_dir = os.path.expanduser("~/.npm/_npx")
    if os.path.isdir(npx_dir):
        cands = []
        for d in os.listdir(npx_dir):
            b = os.path.join(npx_dir, d, "node_modules", ".bin", "hyperframes")
            if os.path.isfile(b):
                cands.append((os.path.getmtime(b), b))
        if cands:
            cands.sort(reverse=True)
            return [cands[0][1]]
    return ["npx", "--yes", "hyperframes"]


def one_at_a_time():
    """Films made by different agents on one machine render one after the other. The lock goes when this process ends."""
    lock = open(os.path.expanduser("~/.cache/film-render.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("another film is rendering; waiting for it", flush=True)
        fcntl.flock(lock, fcntl.LOCK_EX)
    return lock


def hyperframes_render_cmd(mp4, workers=2, fps=24, quality="standard"):
    """CPU-safe HyperFrames render: E-core pinning + VideoToolbox GPU on macOS, nice on Linux."""
    base = find_hyperframes_cmd()
    args = [*base, "render", "--workers", str(workers), "--fps", str(fps), "--quality", quality, "--output", mp4]
    if sys.platform == "darwin":
        args.insert(len(base) + 1, "--gpu")
        return ["taskpolicy", "-b", "nice", "-n", "15", *args]
    return ["nice", "-n", "15", *args]


BLIND = """Read the picture sheet.png in this folder: frames, in order, of a short silent film. You know nothing else about it.
Answer in five short lines, plain words, and say "I cannot tell" where the frames do not show it:
1. What was the person trying to do?  2. What went wrong?  3. Where on the screen is it (what is boxed)?
4. What should have happened?  5. Is it fixed, and how do you know?"""


HOW = """Read the picture sheet.png in this folder: frames, in order (left to right, then down), of one silent scene that explains how
something works. You know nothing else about it. In at most five plain sentences: what are the parts, what does each do as it moves,
what rule decides the result, and what goes wrong or right because of it? Say "I cannot tell" for anything the frames do not show."""
JUDGE = """A scene should teach this idea: {idea}
Someone who saw only its silent frames explained it like this: {said}
First list each claim of the idea in a few words, with "said" or "missing" or "wrong" beside it. Judge meaning, not wording; things they
wonder about beyond the idea do not count. Then a last line with one word: YES (every claim said), PARTLY or NO (the main claim missing)."""


def ask(prompt, film, start, seconds):
    """One fresh Claude, one sheet of twelve frames, no other context."""
    with tempfile.TemporaryDirectory() as d:
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{start:.2f}", "-t", f"{seconds:.2f}", "-i", film, "-vf",
             f"fps={12 / seconds:.4f},scale=800:-1,tile=3x4", "-frames:v", "1", os.path.join(d, "sheet.png")])
        return run(["claude", "-p", prompt, "--allowedTools", "Read"], cwd=d, stdin=subprocess.DEVNULL).stdout.strip()


def blind(film):
    """Fresh Claudes that see only frames: one names the bug; one explains each `teaches` scene, and is held to its idea."""
    known = os.path.join(os.path.dirname(os.path.abspath(film)), "work", "teaches.json")
    scenes = json.load(open(known)) if os.path.exists(known) else []

    def explain(s):
        told = ask(HOW, film, s["from"] + TEAR, s["to"] - s["from"] - TEAR)
        with tempfile.TemporaryDirectory() as d:
            verdict = run(["claude", "-p", JUDGE.format(idea=s["teaches"], said=told)], cwd=d, stdin=subprocess.DEVNULL).stdout.strip()
        return verdict, f"HOW IT WORKS, {s['from']:.0f}-{s['to']:.0f} s\nshould teach: {s['teaches']}\nviewer: {told}\nverdict: {verdict}"

    with ThreadPoolExecutor(3) as pool:  # each viewer is a claude process; three at once is kind to a laptop
        whole = pool.submit(ask, BLIND, film, 0, duration(film))
        told = list(pool.map(explain, scenes))
        said = [whole.result(), *(text for _, text in told)]
    missed = sum(not re.search(r"\bYES\W*$", verdict) for verdict, _ in told)
    open(os.path.splitext(film)[0] + ".blind.txt", "w").write("\n\n".join(said) + "\n")
    print("\n\n".join(said))
    if missed:
        fail(f"{missed} of {len(scenes)} drawings did not teach their idea; change what moves, not the narration, and build again")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan", nargs="?")
    ap.add_argument("--out")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--reuse-voice", action="store_true")
    ap.add_argument("--join", nargs="+", metavar="PART")
    ap.add_argument("--to")
    ap.add_argument("--blind", metavar="FILM")
    a = ap.parse_args()
    if a.blind:
        return blind(a.blind)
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

    t0 = time.time()
    wav = make_voice(plan, out, a.reuse_voice)
    vo_dur = duration(wav)
    check = transcript_check(plan, wav, out)
    known = os.path.join(out, "work", "starts.json")
    starts = json.load(open(known)) if os.path.exists(known) else scene_starts(plan, vo_dur, pauses(wav))
    end = round(vo_dur + 1.8, 2)
    bounds = starts[1:] + [end]
    durs = [b - s + (TEAR if i + 1 < len(starts) else 0) for i, (s, b) in enumerate(zip(starts, bounds))]
    for i, s in enumerate(plan["scenes"]):
        media = prep_media(s, i + 1, bounds[i] - starts[i], out)
        open(os.path.join(out, "compositions", f"s{i + 1}.html"), "w").write(
            scene_html(f"s{i + 1}", i, s, media, bounds[i] - starts[i], i == 0))
    open(os.path.join(out, "index.html"), "w").write(index_html(starts, durs, end, vo_dur))
    json.dump([{"teaches": s["teaches"], "from": b0, "to": b1} for s, b0, b1 in zip(plan["scenes"], starts, bounds) if s.get("teaches")],
              open(os.path.join(out, "work", "teaches.json"), "w"), indent=1)

    chk = subprocess.run([*find_hyperframes_cmd(), "check"], cwd=out, capture_output=True, text=True)
    errs = re.findall(r"^\s+✗.*$", chk.stdout, re.M)
    print(f"voice {vo_dur:.1f} s, transcript {check}; scene starts {starts}; film {end} s")
    print("check:", "passed" if chk.returncode == 0 else "FAILED")
    for e in errs[:8]:
        print(e[:240])
    if chk.returncode != 0 or a.no_render:
        sys.exit(chk.returncode)
    mp4 = os.path.join(out, f"{plan.get('slug', 'report')}.mp4")
    built = time.time() - t0
    lock = one_at_a_time()
    t1 = time.time()
    run(hyperframes_render_cmd(mp4), cwd=out)
    lock.close()
    print(f"time: voice, scenes and check {built:.0f} s, render {time.time() - t1:.0f} s")
    picks = [st + (b - st) * 0.8 for st, b in zip(starts, bounds)]
    sel = "+".join(f"eq(n\\,{int(t * 24)})" for t in picks)
    sheet = os.path.join(out, "sheet.png")
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp4, "-vf",
         f"select='{sel}',scale=640:-1,tile={min(3, len(picks))}x{(len(picks) + 2) // 3}",
         "-frames:v", "1", sheet])
    print(f"final {mp4}\nsheet {sheet}")
    marked = [b - 0.4 for b, s in zip(bounds, plan["scenes"]) if s.get("media", {}).get("seen")]  # everything the scene says is up by then
    if marked:
        look = os.path.join(out, "look.png")
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{marked[0]:.2f}", "-i", mp4, "-frames:v", "1", look])
        print(f"look {look}")


if __name__ == "__main__":
    main()
