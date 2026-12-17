"""Turn a plain-language instruction into edit operations.

Two planners produce the same output ({"ops": [...], "reply": "..."}):
- Local (always available, offline): a rule-based intent parser over a vocabulary of
  editing phrases. Deterministic and instant, but only understands what it was taught.
- Claude (when ANTHROPIC_API_KEY or an `ant auth login` profile is available): the
  instruction, a summary of the project and the operation catalogue go to the Claude API,
  which returns a validated plan via structured outputs. Falls back to the local planner
  on any error.
The plan is then executed by assistant/ops.py: the model never edits media directly.
"""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel

from ..captions.ass import CAPTION_PRESETS
from ..config import ASSISTANT_MODEL
from ..render.graph import TRANSITIONS
from ..render.timeline import total_duration
from ..vision.luts import LOOKS
from .ops import OPS, describe_ops

# Order in which operations make sense (cut first, captions after cuts, etc.)
PIPELINE = ["set_aspect", "remove_silences", "set_speed", "stabilize", "straighten", "reframe", "auto_enhance",
            "adjust_color", "set_look", "background", "audio_preset", "normalize_audio", "music_volume",
            "add_captions", "set_caption_style", "highlight_keywords", "keywords_above_head", "zoom_on_keywords",
            "add_transitions", "add_title", "fade_ends", "professional_reel", "add_fx"]


def _has(t: str, *words: str) -> bool:
    return any(re.search(r"\b" + w + r"\b", t) for w in words)


def local_plan(instruction: str) -> dict:
    t = instruction.lower()
    ops: list[dict] = []
    notes: list[str] = []

    def add(op: str, **args):
        if not any(o["op"] == op for o in ops):
            ops.append({"op": op, "args": args})

    lang = "te" if _has(t, "telugu", "తెలుగు") else "en" if _has(t, "english") else "auto"

    if _has(t, "reel", "reels", "instagram", "shorts", "tiktok") and _has(t, "professional", "create", "make", "turn",
                                                                           "convert", "edit"):
        add("professional_reel", language=lang)
    if _has(t, "professional", "pro", "polished") and _has(t, "look", "video") and not ops:
        add("auto_enhance")
        add("set_look", look="dslr", intensity=0.6)
        add("audio_preset", preset="studio")
        add("straighten")
    if _has(t, "pause", "pauses", "silence", "silences", "silent", "dead air", "gaps"):
        add("remove_silences")
    if _has(t, "caption", "captions", "subtitle", "subtitles", "transcribe"):
        style = next((s for s in CAPTION_PRESETS if _has(t, s)), None)
        if _has(t, "karaoke"):
            style = "karaoke"
        if _has(t, "bouncing", "bounce"):
            style = "bounce"
        if _has(t, "subtitles", "subtitle") and not _has(t, "animated", "animation"):
            style = style or "subtitle"
        add("add_captions", language=lang, style=style or "creator")
    if _has(t, "highlight", "keywords", "keyword", "important words") and not _has(t, "head", "above"):
        add("highlight_keywords")
    if _has(t, "head", "above me", "above my", "float", "floating"):
        add("keywords_above_head")
    if _has(t, "audio", "voice", "sound", "noise", "echo", "reverb", "mic", "microphone", "studio"):
        preset = "studio"
        if _has(t, "podcast"):
            preset = "podcast"
        if _has(t, "light", "lightly", "subtle"):
            preset = "light"
        add("audio_preset", preset=preset)
    if _has(t, "loud", "louder", "normalize", "normalise", "volume") and not _has(t, "music"):
        add("normalize_audio", target=-14)
    if _has(t, "music"):
        vol = 0.15 if _has(t, "lower", "quiet", "quieter", "soft") else 0.3 if _has(t, "louder", "raise") else 0.22
        add("music_volume", volume=vol, duck=0.6)
    if _has(t, "posture", "straight", "straighten", "tilt", "tilted", "level", "crooked"):
        add("straighten")
    if _has(t, "posture", "framing", "frame", "reframe", "center", "centre", "headroom"):
        add("reframe")
        notes.append("Posture: I straighten and reframe the shot (rotation, crop, headroom). Your body and face "
                     "are never reshaped or warped.")
    if _has(t, "dslr", "cinematic", "grade", "grading", "colour", "color", "film", "moody", "vintage", "golden",
            "vivid", "black and white", "b&w"):
        look = next((l for l in LOOKS if l != "none" and _has(t, l)), None)
        if _has(t, "black and white", "b&w", "monochrome"):
            look = "bw"
        if _has(t, "dslr"):
            look = "dslr"
        add("set_look", look=look or "cinematic", intensity=0.7)
        if _has(t, "dslr", "enhance", "enhancement"):
            add("auto_enhance")
    if _has(t, "enhance", "enhancement", "brighten", "brighter", "sharpen", "sharper", "clarity", "low light",
            "dark", "noise", "grain") and not _has(t, "audio", "voice", "sound"):
        add("auto_enhance")
    if _has(t, "stabilize", "stabilise", "shaky", "shake", "steady"):
        add("stabilize", strength=5)
    if _has(t, "transition", "transitions", "smooth cuts", "smooth"):
        tr = next((k for k in TRANSITIONS if _has(t, k)), None)
        if _has(t, "slide"):
            tr = "slideleft"
        if _has(t, "zoom") and tr is None:
            tr = "zoomin"
        add("add_transitions", type=tr or "fade", duration=0.4, jump_cuts=True)
    if _has(t, "zoom", "zooms", "punch", "punch-in") and not _has(t, "transition"):
        add("zoom_on_keywords")
    if _has(t, "blur") and _has(t, "background"):
        add("background", mode="blur", blur=18)
    elif _has(t, "remove") and _has(t, "background blur"):
        add("background", mode="none")
    m = re.search(r"(9:16|16:9|1:1|4:5)", t)
    if m:
        add("set_aspect", aspect=m.group(1))
    elif _has(t, "vertical", "portrait"):
        add("set_aspect", aspect="9:16")
    elif _has(t, "landscape", "youtube video", "horizontal"):
        add("set_aspect", aspect="16:9")
    elif _has(t, "square"):
        add("set_aspect", aspect="1:1")
    quoted = re.findall(r"[\"“']([^\"”']{2,60})[\"”']", instruction)
    if _has(t, "intro"):
        add("add_title", type="intro", text=quoted[0] if quoted else "Watch till the end", duration=2.0)
    if _has(t, "outro", "ending", "end card"):
        add("add_title", type="outro", text=quoted[-1] if quoted else "Follow for more", duration=2.5,
            subtext="Like • Share • Save")
    if _has(t, "title", "heading") and not _has(t, "intro", "outro"):
        add("add_title", type="title", text=quoted[0] if quoted else "Your title", duration=2.5)
    if _has(t, "lower third", "lower-third", "name tag"):
        add("add_title", type="lowerThird", text=quoted[0] if quoted else "Your Name", subtext="Creator",
            duration=3.5)
    if _has(t, "fade"):
        add("fade_ends", seconds=0.5)
    m = re.search(r"(\d+(?:\.\d+)?)\s*x\b", t)
    if m and _has(t, "speed", "faster", "slower", "play"):
        add("set_speed", speed=float(m.group(1)))
    elif _has(t, "speed up", "faster"):
        add("set_speed", speed=1.15)
    elif _has(t, "slow motion", "slower", "slow down"):
        add("set_speed", speed=0.75)

    if any(o["op"] == "professional_reel" for o in ops):
        covered = {"set_aspect", "remove_silences", "audio_preset", "auto_enhance", "set_look", "straighten",
                   "reframe", "add_captions", "zoom_on_keywords", "add_transitions", "normalize_audio",
                   "highlight_keywords"}
        ops = [o for o in ops if o["op"] not in covered]
    # the 51 video effects: "add the orbit effect", "spotlight on the word data", "glitter spotlight"
    from ..fx import engine as fxe
    names = sorted(set(fxe.EFFECTS) | set(fxe.ALIASES) | set(fxe.LOOK_NAMES), key=len, reverse=True)
    generic = {"push", "split", "trim", "grid", "match", "wall", "tier", "fan", "glass", "led", "cover", "follow",
               "comment", "pause", "select", "resize", "tasks", "dots", "deal", "texts", "headline", "backdrop"}
    taken: list[tuple[int, int]] = []
    seen = set()
    for n in names:
        pat = r"(?<![\w-])" + re.escape(n).replace("\\-", "[- ]") + r"(?![\w-])"
        for m in re.finditer(pat, t):
            if any(m.start() < e and s0 < m.end() for s0, e in taken):
                continue  # part of a longer effect name already matched
            if n in generic and not _has(t, "effect", "fx"):
                continue  # everyday words only count when you ask for an effect
            canon = fxe.ALIASES.get(n, n)
            taken.append((m.start(), m.end()))
            if canon in seen:
                continue
            seen.add(canon)
            args = {"fx": n}
            mw = re.search(r"(?:on|at) the word [\"“']?([\w\u0C00-\u0C7F]+)|when i say [\"“']?([\w\u0C00-\u0C7F]+)", t)
            if mw:
                args["at_word"] = mw.group(1) or mw.group(2)
            mt = re.search(r"[\"“]([^\"”]+)[\"”]", instruction)
            if mt:
                args["text"] = mt.group(1)
            ops.append({"op": "add_fx", "args": args})
    ops.sort(key=lambda o: PIPELINE.index(o["op"]) if o["op"] in PIPELINE else 99)
    if not ops:
        return {"ops": [], "reply": "I couldn't map that to an edit. Try e.g. “remove pauses and add animated "
                                    "captions”, “improve my audio”, or “apply DSLR-style enhancement”.",
                "planner": "local"}
    names = ", ".join(OPS[o["op"]]["desc"].split(".")[0].split(":")[0].lower() for o in ops)
    return {"ops": ops, "reply": f"Plan: {names}." + (" " + " ".join(notes) if notes else ""), "planner": "local"}


class PlannedOp(BaseModel):
    op: Literal[tuple(OPS.keys())]  # type: ignore[valid-type]
    args_json: str  # JSON object of arguments for the operation ("{}" for defaults)


class Plan(BaseModel):
    reply: str
    ops: list[PlannedOp]


SYSTEM = """You plan edits for a video editor used to make Instagram Reels. You never edit media yourself:
you choose operations from the catalogue below, in the order they should run, with arguments.

Rules:
- Use only catalogue operations. args_json must be a JSON object using only that operation's parameters
  (use "{}" for defaults).
- Order: aspect/cuts first, then picture/colour, audio, captions, keyword effects, transitions, titles.
- Enhancement must stay natural: never promise face or body reshaping, skin smoothing or identity changes.
  For "posture", use straighten + reframe and say in the reply that the body is not reshaped.
- Do not remove or replace the background unless the user explicitly asks.
- "reply" is one or two short sentences to the user describing what will happen.

Operation catalogue (JSON):
"""


def _project_summary(project: dict) -> str:
    clips = project["tracks"]["main"]["clips"]
    return json.dumps({
        "aspect": project["settings"]["aspect"], "duration_s": round(total_duration(project), 2),
        "clips": len(clips), "has_captions": bool(project["captions"]["words"]),
        "caption_style": project["captions"]["style"].get("preset"),
        "music_clips": len(project["tracks"]["audio"]["clips"]),
        "text_items": len(project["tracks"]["text"]["items"]),
        "voice": project["audio"]["voice"],
    })


def claude_available() -> bool:
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    import os
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                or os.environ.get("ANTHROPIC_PROFILE"))


def claude_plan(instruction: str, project: dict) -> dict:
    import anthropic
    client = anthropic.Anthropic()
    response = client.messages.parse(
        model=ASSISTANT_MODEL,
        max_tokens=16000,
        output_config={"effort": "low"},
        system=[{"type": "text", "text": SYSTEM + json.dumps(describe_ops()), "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": f"Project: {_project_summary(project)}\n\nInstruction: {instruction}"}],
        output_format=Plan,
    )
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise RuntimeError("Claude declined or returned no plan")
    plan: Plan = response.parsed_output
    ops = []
    for o in plan.ops:
        try:
            args = json.loads(o.args_json or "{}")
        except json.JSONDecodeError:
            args = {}
        allowed = set(OPS[o.op]["params"])
        ops.append({"op": o.op, "args": {k: v for k, v in (args or {}).items() if k in allowed or k == "language"}})
    return {"ops": ops, "reply": plan.reply, "planner": f"claude ({ASSISTANT_MODEL})"}


def plan(instruction: str, project: dict, use_claude: bool | None = None) -> dict:
    if (use_claude is None and claude_available()) or use_claude:
        try:
            return claude_plan(instruction, project)
        except Exception as e:  # network, auth, refusal: stay useful offline
            res = local_plan(instruction)
            res["warning"] = f"Claude planner unavailable ({type(e).__name__}); used the offline planner."
            return res
    return local_plan(instruction)
