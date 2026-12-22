"""Compile a project into an ffmpeg command (inputs + one -filter_complex).

Video, per main clip:  trim (input seek) → speed → fps → crop → quarter turns / flip →
  straighten (rotate + auto-zoom) → colour (pre-fit) → chroma key → fit into the canvas
  (fill / fit + blurred background / custom) → sharpen, vignette, grain, glow (post-fit)
Then: xfade transitions → zoom / shake / flash effects → overlay track → ASS text layer →
  global fades.
Audio: per clip atrim/atempo/volume → acrossfade at transitions → voice chain → music
  (fades, side-chain ducking) → mix → two-pass loudnorm.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from ..audio.enhance import voice_filters
from ..captions.ass import build_ass
from ..config import FONTS_DIR
from ..ffutil import esc_filter_path, f
from .color import glow_fragment, post_fit_filters, pre_fit_filters
from .geometry import clip_geometry, even
from .timeline import clip_duration, layout, total_duration

TRANSITIONS = {
    "fade": "Cross fade", "dissolve": "Dissolve", "fadeblack": "Dip to black", "fadewhite": "Dip to white",
    "slideleft": "Slide left", "slideright": "Slide right", "slideup": "Slide up", "slidedown": "Slide down",
    "smoothleft": "Smooth left", "smoothup": "Smooth up", "wipeleft": "Wipe left", "wiperight": "Wipe right",
    "circleopen": "Circle open", "circleclose": "Circle close", "zoomin": "Zoom in", "radial": "Radial",
    "hblur": "Blur", "pixelize": "Pixelize", "squeezev": "Squeeze",
}


@dataclass
class Graph:
    inputs: list[list[str]] = field(default_factory=list)
    filters: list[str] = field(default_factory=list)
    vout: str | None = None
    aout: str | None = None
    duration: float = 0.0
    n: int = 0

    def add_input(self, args: list[str]) -> int:
        self.inputs.append(args)
        return len(self.inputs) - 1

    def label(self, prefix: str) -> str:
        self.n += 1
        return f"{prefix}{self.n}"

    def args(self) -> list[str]:
        out = []
        for a in self.inputs:
            out += a
        if self.filters:
            out += ["-filter_complex", ";".join(self.filters)]
        return out


def derived_key(clip: dict) -> str | None:
    st = int(clip["enhance"].get("stabilize") or 0)
    bg = clip["background"]
    seg = bg.get("mode") in ("blur", "replace", "dim")
    if not st and not seg:
        return None
    parts = {"st": st}
    if seg:
        parts["bg"] = {k: bg.get(k) for k in ("mode", "blur", "color", "image")}
    h = hashlib.sha1(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:10]
    return f"{clip['assetId']}_{h}"


def resolve_source(clip: dict, asset: dict, cache: Path) -> tuple[str, bool]:
    """Path to read the clip's frames from, and whether a derived (baked) file is used."""
    key = derived_key(clip)
    if key:
        p = cache / "derived" / f"{key}.mp4"
        if p.is_file():
            return str(p), True
    return asset["path"], False


def _atempo(speed: float) -> list[str]:
    out = []
    s = speed
    while s > 2.0:
        out.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        out.append("atempo=0.5")
        s /= 0.5
    if abs(s - 1) > 1e-3:
        out.append(f"atempo={f(s, 5)}")
    return out


def _video_clip(g: Graph, clip: dict, asset: dict, idx: int, dur: float, W: int, H: int, fps: int,
                settings: dict, cache: Path, tag: str) -> str:
    geo = clip_geometry(clip, asset, W, H)
    chain = ["setpts=PTS-STARTPTS"]
    sp = float(clip.get("speed") or 1)
    if abs(sp - 1) > 1e-4:
        chain.append(f"setpts=PTS/{f(sp, 5)}")
    chain += [f"fps={fps}", f"tpad=stop_mode=clone:stop_duration=0.5", f"trim=duration={f(dur, 4)}",
              "setpts=PTS-STARTPTS"]
    l, t, r, b = geo.crop
    if any((l, t, r, b)):
        cw, ch = even(geo.src_w * (1 - l - r)), even(geo.src_h * (1 - t - b))
        chain.append(f"crop={cw}:{ch}:{int(geo.src_w * l)}:{int(geo.src_h * t)}")
    q = geo.quarter
    if q == 1:
        chain.append("transpose=1")
    elif q == 2:
        chain.append("hflip,vflip")
    elif q == 3:
        chain.append("transpose=2")
    if clip["transform"].get("flipH"):
        chain.append("hflip")
    if abs(geo.residual) > 0.01:
        import math
        chain.append(f"rotate={f(math.radians(geo.residual), 6)}:ow=iw:oh=ih:c=black,"
                     f"crop=iw/{f(geo.rot_zoom, 5)}:ih/{f(geo.rot_zoom, 5)}")
    chain += pre_fit_filters(clip["color"], cache)
    src = g.label(tag + "s")
    g.filters.append(f"[{idx}:v]" + ",".join(chain) + f"[{src}]")

    bgm = clip["background"]
    out = g.label(tag + "f")
    flags = "lanczos"
    if geo.mode == "fill":
        g.filters.append(f"[{src}]scale={geo.scaled_w}:{geo.scaled_h}:flags={flags},"
                         f"crop={W}:{H}:{int(geo.off_x)}:{int(geo.off_y)},setsar=1[{out}]")
    elif geo.mode == "panel":  # split-screen band; the rest of the canvas is covered by graphics
        g.filters.append(f"[{src}]scale={geo.scaled_w}:{geo.scaled_h}:flags={flags},"
                         f"crop={W}:{int(geo.panel_h)}:{int(geo.off_x)}:{int(geo.off_y)},"
                         f"pad={W}:{H}:0:{int(geo.panel_y)}:color=0x15171c,setsar=1[{out}]")
    else:
        fg, bgsrc, bgl = g.label(tag + "fg"), g.label(tag + "bs"), g.label(tag + "bg")
        mode = (settings.get("bg") or {}).get("mode", "blur")
        if mode == "blur":
            blur = max(4, int((settings.get("bg") or {}).get("blur", 40)))
            g.filters.append(f"[{src}]split[{fg}a][{bgsrc}]")
            g.filters.append(f"[{bgsrc}]scale={even(W / 6)}:{even(H / 6)}:force_original_aspect_ratio=increase,"
                             f"crop={even(W / 6)}:{even(H / 6)},gblur=sigma={f(blur / 6)},"
                             f"eq=brightness=-0.06:saturation=1.1,scale={W}:{H}:flags=bicubic,setsar=1[{bgl}]")
            fg_in = f"{fg}a"
        else:
            col = (settings.get("bg") or {}).get("color", "#000000").lstrip("#")
            g.filters.append(f"color=c=0x{col}:s={W}x{H}:r={fps}:d={f(dur + 0.5)},setsar=1[{bgl}]")
            fg_in = src
        g.filters.append(f"[{fg_in}]scale={geo.scaled_w}:{geo.scaled_h}:flags={flags},setsar=1[{fg}]")
        g.filters.append(f"[{bgl}][{fg}]overlay=x={int(geo.off_x)}:y={int(geo.off_y)}:shortest=1[{out}]")

    if bgm.get("mode") == "chroma":
        keyed, back = g.label(tag + "k"), g.label(tag + "kb")
        kc = (bgm.get("keyColor") or "#00d000").lstrip("#")
        g.filters.append(f"[{out}]format=yuva420p,chromakey=color=0x{kc}:similarity={f(bgm.get('similarity', 0.18))}"
                         f":blend={f(bgm.get('blend', 0.06))},despill=type=green:mix=0.5[{keyed}]")
        _replacement_bg(g, bgm, W, H, fps, dur, back)
        merged = g.label(tag + "km")
        g.filters.append(f"[{back}][{keyed}]overlay=shortest=1:format=auto,format=yuv420p[{merged}]")
        out = merged

    post = post_fit_filters(clip["color"])
    final = g.label(tag + "v")
    glow = glow_fragment(clip["color"], out, final + "g", tag)
    if glow:
        g.filters.append(glow)
        out = final + "g"
    g.filters.append(f"[{out}]" + ",".join(post + ["format=yuv420p", "setsar=1"]) + f"[{final}]")
    return final


def _replacement_bg(g: Graph, bgm: dict, W: int, H: int, fps: int, dur: float, label: str) -> None:
    img = bgm.get("_imagePath")
    if img:
        idx = g.add_input(["-loop", "1", "-framerate", str(fps), "-t", f(dur + 0.5), "-i", img])
        g.filters.append(f"[{idx}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                         f"setsar=1,format=yuv420p[{label}]")
    else:
        col = (bgm.get("color") or "#101014").lstrip("#")
        g.filters.append(f"color=c=0x{col}:s={W}x{H}:r={fps}:d={f(dur + 0.5)},format=yuv420p[{label}]")


def _audio_clip(g: Graph, clip: dict, asset: dict, idx: int | None, dur: float, tag: str,
                main_muted: bool) -> str:
    out = g.label(tag + "a")
    if idx is None or not asset.get("hasAudio") or clip.get("muted") or main_muted:
        g.filters.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={f(dur, 4)}[{out}]")
        return out
    chain = ["asetpts=PTS-STARTPTS", "aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo"]
    chain += _atempo(float(clip.get("speed") or 1))
    vol = float(clip.get("volume") if clip.get("volume") is not None else 1)
    if abs(vol - 1) > 1e-3:
        chain.append(f"volume={f(vol)}")
    chain += [f"apad=whole_dur={f(dur, 4)}", f"atrim=duration={f(dur, 4)}", "asetpts=PTS-STARTPTS"]
    g.filters.append(f"[{idx}:a]" + ",".join(chain) + f"[{out}]")
    return out


def _ease(u: str) -> str:
    return f"(({u})*({u})*(3-2*({u})))"


def _effects_filters(effects: list[dict], W: int, H: int, fps: int, total: float) -> list[str]:
    """Zoom / punch-in / shake via perspective (sub-pixel smooth), flash via eq; time-limited."""
    zooms = [e for e in effects if e["type"] in ("punchIn", "zoomIn", "zoomOut", "shake")]
    flashes = [e for e in effects if e["type"] in ("flash", "flashWhite")]
    out = []
    T = f"(in/{fps})"
    if zooms:
        zterms, xterms, yterms, en = [], [], [], []
        for e in zooms:
            s, d = float(e["start"]), max(0.1, float(e["duration"]))
            a = max(1.0, float(e.get("amount") or 1.2))
            r = min(0.18, d / 3)
            u_in = f"clip(({T}-{f(s)})/{f(r)},0,1)"
            u_out = f"clip(({f(s + d)}-{T})/{f(r)},0,1)"
            u_lin = f"clip(({T}-{f(s)})/{f(d)},0,1)"
            win = f"between({T},{f(s)},{f(s + d)})"
            if e["type"] == "punchIn":
                env = f"{win}*min({_ease(u_in)},{_ease(u_out)})"
            elif e["type"] == "zoomIn":
                env = f"{win}*{_ease(u_lin)}"
            elif e["type"] == "zoomOut":
                env = f"{win}*(1-{_ease(u_lin)})"
            else:  # shake
                env = f"{win}*min({_ease(u_in)},{_ease(u_out)})"
            if e["type"] == "shake":
                amp = 10 * a
                zterms.append(f"0.035*{env}")
                xterms.append(f"{f(amp)}*{env}*sin({T}*37)")
                yterms.append(f"{f(amp)}*{env}*cos({T}*29)")
            else:
                zterms.append(f"{f(a - 1)}*{env}")
                xterms.append(f"{f((float(e.get('x', 0.5)) - 0.5) * W)}*{env}")
                yterms.append(f"{f((float(e.get('y', 0.42)) - 0.5) * H)}*{env}")
            en.append(f"between(t,{f(s - 0.05)},{f(s + d + 0.05)})")
        z = "(1+" + "+".join(zterms) + ")"
        hw, hh = f"({W}/(2*{z}))", f"({H}/(2*{z}))"
        cx = f"clip({W / 2}+{'+'.join(xterms)},{hw},{W}-{hw})"
        cy = f"clip({H / 2}+{'+'.join(yterms)},{hh},{H}-{hh})"
        x0, x1 = f"{cx}-{hw}", f"{cx}+{hw}"
        y0, y1 = f"{cy}-{hh}", f"{cy}+{hh}"
        out.append(f"perspective=x0='{x0}':y0='{y0}':x1='{x1}':y1='{y0}':x2='{x0}':y2='{y1}':x3='{x1}':y3='{y1}'"
                   f":interpolation=cubic:sense=source:eval=frame:enable='{'+'.join(en)}'")
    for e in flashes:
        s, d = float(e["start"]), max(0.08, float(e["duration"]))
        peak = 0.55 * min(2.0, float(e.get("amount") or 1))
        env = f"between(t,{f(s)},{f(s + d)})*(1-clip((t-{f(s)})/{f(d)},0,1))"
        out.append(f"eq=brightness='{f(peak)}*{env}':eval=frame:enable='between(t,{f(s)},{f(s + d)})'")
    return out


def _fx_layers(g: Graph, src_proj: dict, vacc: str, W: int, H: int, fps: int, cache: Path,
               base_size: tuple[int, int], sl: dict | None, total: float) -> str:
    """Lay the baked FX-track windows (render/fxbake.py) over the picture."""
    from . import fxbake
    segs = fxbake.segments(src_proj)
    if not segs:
        return vacc
    t_off = float(sl["t0"]) if sl else 0.0
    for a, b, xs in segs:
        if b <= t_off or a >= t_off + total:
            continue
        path = fxbake.bake_segment(src_proj, a, b, xs, W, H, fps, cache, base_size)
        skip, place = max(0.0, t_off - a), max(0.0, a - t_off)
        idx = g.add_input(["-ss", f(skip, 4), "-i", str(path)])
        lab, nv = g.label("fxs"), g.label("fx")
        g.filters.append(f"[{idx}:v]setpts=PTS-STARTPTS+{f(place, 4)}/TB,format=yuv420p,setsar=1[{lab}];"
                         f"[{vacc}][{lab}]overlay=0:0:eof_action=pass:enable='between(t,{f(place, 4)},"
                         f"{f(place + (b - a - skip) - 0.5 / fps, 4)})'[{nv}]")
        vacc = nv
    return vacc


def compile_project(project: dict, W: int, H: int, fps: int, cache: Path, *, base_size: tuple[int, int],
                    want_video: bool = True, want_audio: bool = True,
                    loudnorm: dict | None = None, measure_loudness: bool = False, base_only: bool = False) -> Graph:
    """base_only: just the edited picture (clips, zooms, overlay track) without FX-track
    effects, Workbench, captions, text or fades: the input of the effects engine."""
    g = Graph()
    assets = project.get("assets", {})
    settings = project["settings"]
    tracks = project["tracks"]
    placed = layout(project)
    total = total_duration(project) if placed else max(0.5, total_duration(project))
    sl = project.get("_slice")
    g.duration = total
    main_muted = tracks["main"].get("muted")
    vlabels, alabels = [], []

    for pl in placed:
        c = pl.clip
        asset = assets.get(c["assetId"])
        if not asset:
            raise ValueError(f"Clip {c['id']} references a missing media file")
        tag = f"c{pl.index}"
        src, derived = resolve_source(c, asset, cache)
        if c["background"].get("mode") == "replace" and c["background"].get("image"):
            img = assets.get(c["background"]["image"])
            c["background"]["_imagePath"] = img["path"] if img else None
        if asset.get("kind") == "image":
            idx = g.add_input(["-loop", "1", "-framerate", str(fps), "-t", f(pl.duration + 0.5), "-i", src])
            aidx = None
        else:
            seek = float(c["in"])
            length = float(c["out"]) - seek
            idx = g.add_input(["-ss", f(seek, 4), "-t", f(length + 0.05, 4), "-i", src])
            aidx = idx
        if want_video:
            if tracks["main"].get("hidden"):
                lab = g.label("hid")
                g.filters.append(f"color=c=black:s={W}x{H}:r={fps}:d={f(pl.duration)},format=yuv420p[{lab}]")
                vlabels.append(lab)
            else:
                vlabels.append(_video_clip(g, c, asset, idx, pl.duration, W, H, fps, settings, cache, tag))
        if want_audio:
            alabels.append(_audio_clip(g, c, asset, aidx, pl.duration, tag, bool(main_muted)))

    # ---- join main track
    vacc = aacc = None
    if placed:
        vacc = vlabels[0] if want_video else None
        aacc = alabels[0] if want_audio else None
        for i in range(1, len(placed)):
            pl = placed[i]
            d = pl.trans
            tr = (pl.clip.get("transition") or {}).get("type", "fade")
            if want_video:
                nv = g.label("xv")
                if d > 0:
                    g.filters.append(f"[{vacc}][{vlabels[i]}]xfade=transition={tr if tr in TRANSITIONS else 'fade'}"
                                     f":duration={f(d, 4)}:offset={f(pl.start, 4)}[{nv}]")
                else:
                    g.filters.append(f"[{vacc}][{vlabels[i]}]concat=n=2:v=1:a=0[{nv}]")
                vacc = nv
            if want_audio:
                na = g.label("xa")
                if d > 0:
                    g.filters.append(f"[{aacc}][{alabels[i]}]acrossfade=d={f(d, 4)}:c1=tri:c2=tri[{na}]")
                else:
                    g.filters.append(f"[{aacc}][{alabels[i]}]concat=n=2:v=0:a=1[{na}]")
                aacc = na
    else:
        if want_video:
            vacc = g.label("base")
            g.filters.append(f"color=c=black:s={W}x{H}:r={fps}:d={f(total)},format=yuv420p[{vacc}]")
        if want_audio:
            aacc = g.label("sil")
            g.filters.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={f(total)}[{aacc}]")

    # ---- video post: effects, overlay track, text, fades
    if want_video:
        effects = [] if tracks["effects"].get("hidden") else tracks["effects"]["items"]
        ef = _effects_filters(effects, W, H, fps, total)
        if ef:
            nv = g.label("fx")
            g.filters.append(f"[{vacc}]" + ",".join(ef) + f"[{nv}]")
            vacc = nv
        if not tracks["overlay"].get("hidden"):
            for oi, o in enumerate(tracks["overlay"]["clips"]):
                asset = assets.get(o["assetId"])
                if not asset:
                    continue
                dur = clip_duration(o)
                src, _ = resolve_source(o, asset, cache)
                if asset.get("kind") == "image":
                    idx = g.add_input(["-loop", "1", "-framerate", str(fps), "-t", f(dur + 0.5), "-i", src])
                else:
                    idx = g.add_input(["-ss", f(o["in"], 4), "-t", f(o["out"] - o["in"] + 0.05, 4), "-i", src])
                    if want_audio and asset.get("hasAudio") and not o.get("muted") and float(o.get("volume") or 0) > 0:
                        o["_aidx"] = idx
                geo = clip_geometry(o, asset, W, H)
                ov = _overlay_clip(g, o, asset, idx, dur, W, H, fps, cache, geo, f"o{oi}")
                nv = g.label("ov")
                st = float(o["start"])
                if geo.mode in ("fill", "panel"):   # cover: the clip is cropped to the frame (or band) in _overlay_clip
                    ox, oy = 0, int(geo.panel_y if geo.mode == "panel" else 0)
                else:
                    ox, oy = int(geo.off_x), int(geo.off_y)
                g.filters.append(f"[{vacc}][{ov}]overlay=x={ox}:y={oy}:eof_action=pass"
                                 f":enable='between(t,{f(st)},{f(st + dur)})'[{nv}]")
                vacc = nv
        src_proj = project.get("_source") or project
        if not base_only:
            vacc = _fx_layers(g, src_proj, vacc, W, H, fps, cache, base_size, sl, total)
        wbs = src_proj.get("workbench") or {}
        if base_only:
            pass
        elif wbs.get("enabled") and (wbs.get("query") or wbs.get("question") or wbs.get("prompt") or wbs.get("kpis")) and H > W:
            # Split-screen SQL Reel: the drawn Workbench goes over the video, under the captions
            from . import workbench
            t_off = float(sl["t0"]) if sl else 0.0
            if total <= 3.0 / fps:  # single preview frame: draw just that frame
                png = workbench.still(src_proj, t_off, W, H, cache)
                widx = g.add_input(["-loop", "1", "-framerate", str(fps), "-t", f(total + 0.5), "-i", str(png)])
            else:
                mov = workbench.bake(src_proj, W, H, fps, cache, t_off, t_off + total)
                widx = g.add_input(["-i", str(mov)])
            nv = g.label("wb")
            g.filters.append(f"[{widx}:v]format=rgba,setpts=PTS-STARTPTS[{nv}w];"
                             f"[{vacc}][{nv}w]overlay=0:0:format=auto:eof_action=pass,format=yuv420p[{nv}]")
            vacc = nv
        ass_text = build_ass(src_proj, base_size[0], base_size[1]) if not base_only else ""
        if "Dialogue:" in ass_text:
            h = hashlib.sha1(ass_text.encode()).hexdigest()[:12]
            ass_path = cache / f"text_{h}.ass"
            if not ass_path.is_file():
                ass_path.write_text(ass_text, encoding="utf-8")
            nv = g.label("txt")
            shift = float(sl["t0"]) if sl else 0.0
            pre = f"setpts=PTS+{f(shift, 4)}/TB," if shift else ""
            post = ",setpts=PTS-STARTPTS" if shift else ""
            g.filters.append(f"[{vacc}]{pre}ass=filename='{esc_filter_path(ass_path)}'"
                             f":fontsdir='{esc_filter_path(FONTS_DIR)}'{post}[{nv}]")
            vacc = nv
        fl = []
        fi, fo = (0.0, 0.0) if base_only else (float(settings.get("fadeIn") or 0), float(settings.get("fadeOut") or 0))
        if fi > 0 and not (sl and sl["t0"] > 0):
            fl.append(f"fade=t=in:st=0:d={f(fi)}")
        if fo > 0 and not (sl and sl["t1"] < sl["total"] - 1e-3):
            fl.append(f"fade=t=out:st={f(max(0, total - fo))}:d={f(fo)}")
        nv = g.label("vout")
        g.filters.append(f"[{vacc}]" + ",".join(fl + [f"trim=duration={f(total, 4)}", "format=yuv420p"]) + f"[{nv}]")
        g.vout = nv

    # ---- audio post: voice chain, music, ducking, loudness
    if want_audio:
        audio = project["audio"]
        vf = voice_filters(audio["voice"]) if placed and not main_muted else []
        voice = aacc
        if vf:
            nv = g.label("voice")
            g.filters.append(f"[{aacc}]" + ",".join(vf) + f"[{nv}]")
            voice = nv
        extras = []
        for o in tracks["overlay"]["clips"]:
            if "_aidx" in o:
                lab = g.label("oa")
                dur = clip_duration(o)
                ms = int(float(o["start"]) * 1000)
                g.filters.append(f"[{o['_aidx']}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                                 f"{','.join(_atempo(float(o.get('speed') or 1)) + [''])}volume={f(o['volume'])},"
                                 f"atrim=duration={f(dur)},adelay=delays={ms}:all=1[{lab}]")
                extras.append(lab)
        music, ducked = [], False
        if not tracks["audio"].get("muted"):
            for mi, m in enumerate(tracks["audio"]["clips"]):
                asset = assets.get(m["assetId"])
                if not asset or not asset.get("hasAudio"):
                    continue
                dur = max(0.05, float(m["out"]) - float(m["in"]))
                idx = g.add_input(["-ss", f(m["in"], 4), "-t", f(dur + 0.05, 4), "-i", asset["path"]])
                lab = g.label("m")
                ch = ["aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo",
                      f"atrim=duration={f(dur)}", f"volume={f(m.get('volume', 0.25))}"]
                if float(m.get("fadeIn") or 0) > 0:
                    ch.append(f"afade=t=in:st=0:d={f(m['fadeIn'])}")
                if float(m.get("fadeOut") or 0) > 0:
                    ch.append(f"afade=t=out:st={f(max(0, dur - float(m['fadeOut'])))}:d={f(m['fadeOut'])}")
                ch.append(f"adelay=delays={int(float(m['start']) * 1000)}:all=1")
                g.filters.append(f"[{idx}:a]" + ",".join(ch) + f"[{lab}]")
                music.append((lab, bool(m.get("duck")) and m.get("role", "music") == "music"))
        mix_inputs = [voice]
        if music:
            duck_labels = [l for l, d in music if d]
            plain = [l for l, d in music if not d]
            if duck_labels and placed and not main_muted:
                mm = g.label("mm")
                if len(duck_labels) > 1:
                    g.filters.append("".join(f"[{l}]" for l in duck_labels) +
                                     f"amix=inputs={len(duck_labels)}:normalize=0:duration=longest[{mm}]")
                else:
                    g.filters.append(f"[{duck_labels[0]}]anull[{mm}]")
                vmain, vsc, md = g.label("vm"), g.label("vsc"), g.label("md")
                g.filters.append(f"[{voice}]asplit=2[{vmain}][{vsc}]")
                amt = float(audio.get("duckAmount", 0.6))
                g.filters.append(f"[{mm}][{vsc}]sidechaincompress=threshold={f(0.06 - 0.045 * amt)}:"
                                 f"ratio={f(2 + 10 * amt)}:attack=25:release=450:knee=4[{md}]")
                mix_inputs = [vmain, md]
                ducked = True
            else:
                plain = [l for l, _ in music]
            mix_inputs += plain
        src_proj = project.get("_source") or project
        wbs = src_proj.get("workbench") or {}
        if wbs.get("enabled") and wbs.get("sfx") and (wbs.get("query") or wbs.get("prompt") or wbs.get("kpis")):
            # Workbench sound effects (typing, Execute click, result rows), under the voice
            from . import workbench
            t_off = float(sl["t0"]) if sl else 0.0
            wav = workbench.sfx(src_proj, cache, t_off, t_off + total)
            if wav:
                sidx = g.add_input(["-i", str(wav)])
                lab = g.label("sfx")
                g.filters.append(f"[{sidx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                                 f"volume=0.55[{lab}]")
                extras.append(lab)
        mix_inputs += extras
        final = g.label("amix")
        if len(mix_inputs) > 1:
            g.filters.append("".join(f"[{l}]" for l in mix_inputs) +
                             f"amix=inputs={len(mix_inputs)}:normalize=0:duration=first:dropout_transition=0[{final}]")
        else:
            g.filters.append(f"[{mix_inputs[0]}]anull[{final}]")
        ch = [f"apad=whole_dur={f(total, 4)}", f"atrim=duration={f(total, 4)}"]
        afi, afo = float(audio.get("fadeIn") or 0), float(audio.get("fadeOut") or 0)
        if afi > 0:
            ch.append(f"afade=t=in:st=0:d={f(afi)}")
        if afo > 0:
            ch.append(f"afade=t=out:st={f(max(0, total - afo))}:d={f(afo)}")
        nz = audio.get("normalize") or {}
        if nz.get("enabled") and (loudnorm or measure_loudness):
            I, TP = float(nz.get("target", -14)), float(nz.get("truePeak", -1))
            if measure_loudness:
                ch.append(f"loudnorm=I={f(I)}:TP={f(TP)}:LRA=11:print_format=json")
            else:
                ch.append(f"loudnorm=I={f(I)}:TP={f(TP)}:LRA=11:measured_I={loudnorm['input_i']}"
                          f":measured_TP={loudnorm['input_tp']}:measured_LRA={loudnorm['input_lra']}"
                          f":measured_thresh={loudnorm['input_thresh']}:offset={loudnorm['target_offset']}"
                          f":linear=true")
        elif nz.get("enabled"):
            I = float(nz.get("target", -14))
            ch.append(f"loudnorm=I={f(I)}:TP={f(float(nz.get('truePeak', -1)))}:LRA=11")
        ch += ["aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo"]
        out = g.label("aout")
        g.filters.append(f"[{final}]" + ",".join(ch) + f"[{out}]")
        g.aout = out
        g.ducked = ducked  # type: ignore[attr-defined]
    return g


def _overlay_clip(g: Graph, clip: dict, asset: dict, idx: int, dur: float, W: int, H: int, fps: int,
                  cache: Path, geo, tag: str) -> str:
    chain = ["setpts=PTS-STARTPTS"]
    sp = float(clip.get("speed") or 1)
    if abs(sp - 1) > 1e-4:
        chain.append(f"setpts=PTS/{f(sp, 5)}")
    chain += [f"fps={fps}", f"trim=duration={f(dur)}"]
    l, t, r, b = geo.crop
    if any((l, t, r, b)):
        chain.append(f"crop={even(geo.src_w * (1 - l - r))}:{even(geo.src_h * (1 - t - b))}"
                     f":{int(geo.src_w * l)}:{int(geo.src_h * t)}")
    if geo.quarter == 1:
        chain.append("transpose=1")
    elif geo.quarter == 2:
        chain.append("hflip,vflip")
    elif geo.quarter == 3:
        chain.append("transpose=2")
    chain += pre_fit_filters(clip["color"], cache)
    chain.append(f"scale={geo.scaled_w}:{geo.scaled_h}:flags=lanczos")
    if geo.mode in ("fill", "panel"):   # cover the frame (or the panel band): cut the overflow
        ph = int(geo.panel_h) if geo.mode == "panel" and geo.panel_h else H
        chain.append(f"crop={min(W, geo.scaled_w)}:{min(ph, geo.scaled_h)}:{int(geo.off_x)}:{int(geo.off_y)}")
    if clip["background"].get("mode") == "chroma":
        kc = (clip["background"].get("keyColor") or "#00d000").lstrip("#")
        chain.append(f"format=yuva420p,chromakey=color=0x{kc}:similarity={f(clip['background'].get('similarity', .18))}"
                     f":blend={f(clip['background'].get('blend', .06))}")
    chain += post_fit_filters(clip["color"])
    chain.append(f"setpts=PTS-STARTPTS+{f(float(clip['start']), 4)}/TB")
    out = g.label(tag + "v")
    g.filters.append(f"[{idx}:v]" + ",".join(chain) + f"[{out}]")
    return out
