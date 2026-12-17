// Preview: live playback of the proxies with an approximate overlay of captions/graphics,
// and — whenever playback stops — the exact frame rendered by the export pipeline.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties } from "react";
import { api, mediaUrl } from "../api";
import { activeClip, chunkWords, clipDuration, clipFrame, cssFilter, fmtTime, layout, mapWords, totalDuration, toSource } from "../state/layout";
import type { Placed } from "../state/layout";
import { useEditor } from "../state/store";
import type { Asset, Clip, Project, Sticker, TextItem } from "../types";
import { StickerGlyph } from "./stickers";

export default function Preview() {
  const ed = useEditor();
  const { project: p, assets, time, playing } = ed;
  const W = p.settings.width, H = p.settings.height;
  const box = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(0.3);
  const [exact, setExact] = useState(true);
  const [frame, setFrame] = useState<{ url: string; t: number; sig: string } | null>(null);
  const [frameBusy, setFrameBusy] = useState(false);
  const [frameErr, setFrameErr] = useState<string | null>(null);
  const placed = useMemo(() => layout(p), [p]);
  const dur = useMemo(() => totalDuration(p), [p]);

  // fit the W×H stage into the available space
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => {
      const r = el.getBoundingClientRect();
      setScale(Math.max(0.05, Math.min((r.width - 16) / W, (r.height - 16) / H)));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [W, H]);

  // ---- playback clock
  const tRef = useRef(time);
  tRef.current = time;
  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      let t = tRef.current + dt;
      if (t >= dur) {
        t = dur;
        ed.setPlaying(false);
      }
      ed.setTime(t);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, dur]); // eslint-disable-line

  // ---- exact frame when paused
  const sig = useMemo(() => JSON.stringify([p.tracks, p.captions, p.settings]), [p]);
  useEffect(() => {
    if (playing || !exact || !placed.length) return;
    if (frame && Math.abs(frame.t - time) < 1e-4 && frame.sig === sig) return;
    const ctl = new AbortController();
    const h = setTimeout(async () => {
      setFrameBusy(true);
      try {
        const width = Math.min(1080, Math.max(360, Math.round(W * scale * (window.devicePixelRatio || 1) / 2) * 2));
        const url = await api.frame(p, time, width, ctl.signal);
        setFrame((old) => {
          if (old) URL.revokeObjectURL(old.url);
          return { url, t: time, sig };
        });
        setFrameErr(null);
      } catch (e) {
        if ((e as Error).name !== "AbortError") setFrameErr((e as Error).message);
      } finally {
        setFrameBusy(false);
      }
    }, 280);
    return () => { clearTimeout(h); ctl.abort(); };
  }, [time, sig, playing, exact, placed.length]); // eslint-disable-line

  const showExact = exact && !playing && frame && Math.abs(frame.t - time) < 1e-4 && frame.sig === sig;
  const act = activeClip(placed, time);

  return (
    <div className="preview" ref={box}>
      <div className="stage-wrap" style={{ width: W * scale, height: H * scale }}>
        <div className="stage" style={{ width: W, height: H, transform: `scale(${scale})` }} data-testid="stage">
          <MainLayer placed={placed} act={act} time={time} playing={playing} assets={assets} />
          <OverlayLayer time={time} playing={playing} />
          <EffectsFlash p={p} time={time} />
          {!p.tracks.text.hidden && <TextLayer items={p.tracks.text.items} time={time} />}
          {!p.tracks.stickers.hidden && <StickerLayer items={p.tracks.stickers.items} time={time} />}
          {p.workbench?.enabled && p.settings.height > p.settings.width && (
            <div className="wb-placeholder" style={{ top: H * p.workbench.split, height: H * (1 - p.workbench.split) }}>
              <span>MySQL Workbench screen</span>
              <small>Pause for the exact frame, or use “Exact preview” to play it</small>
            </div>
          )}
          {!p.tracks.fx?.hidden && (p.tracks.fx?.items || []).filter((x) => time >= x.start && time < x.start + x.duration).slice(0, 1).map((x) => (
            <div key={x.id} className="fx-badge">✺ {x.fx}<small>Pause to see the effect (exact frame)</small></div>
          ))}
          <CaptionLayer time={time} />
          <AudioPlayers />
          {showExact && <img className="exact-img" src={frame!.url} alt="Exact frame" draggable={false} data-testid="exact-frame" />}
          {!placed.length && (
            <div className="empty-stage">
              <b>Import a video to start</b>
              <span>Drop files anywhere, or use Media on the left</span>
            </div>
          )}
        </div>
      </div>
      <div className="preview-badges">
        <span className={`badge ${showExact ? "exact" : ""}`} title={showExact
          ? "This frame was rendered by the export pipeline: exactly what you will get."
          : "Live preview plays the lightweight proxy with approximate colour, captions and graphics. Pause to see the exact render."}>
          {showExact ? "● Exact render" : frameBusy ? "Rendering frame…" : playing ? "Live preview" : "Live preview (approx.)"}
        </span>
        <label className="badge toggle-exact">
          <input type="checkbox" checked={exact} onChange={(e) => setExact(e.target.checked)} /> Exact frame when paused
        </label>
        {frameErr && <span className="badge err" title={frameErr}>Frame render failed</span>}
        {placed.length > 0 && <ExactPreview t={time} dur={dur} />}
      </div>
      <Transport dur={dur} />
    </div>
  );
}

/** Render a short stretch through the export pipeline and play it (with audio). */
function ExactPreview({ t, dur }: { t: number; dur: number }) {
  const ed = useEditor();
  const [url, setUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <>
      <button className="badge" disabled={busy} title="Render the next 10 seconds exactly as the export will look and sound"
        onClick={async () => {
          setBusy(true);
          try {
            const t0 = Math.max(0, Math.min(t, dur - 1));
            const j = await ed.track(api.preview(ed.project, t0, Math.min(dur, t0 + 10)));
            setUrl(j.result.url);
          } catch (e) { ed.toast((e as Error).message, "error"); } finally { setBusy(false); }
        }} data-testid="exact-preview">{busy ? "Rendering…" : "▶ Exact preview"}</button>
      {url && (
        <div className="modal-bg" onClick={() => setUrl(null)}>
          <div className="preview-modal" onClick={(e) => e.stopPropagation()}>
            <video src={url} controls autoPlay playsInline />
            <button onClick={() => setUrl(null)}>Close</button>
          </div>
        </div>
      )}
    </>
  );
}

function Transport({ dur }: { dur: number }) {
  const { time, setTime, playing, setPlaying, project } = useEditor();
  const fps = project.settings.fps;
  return (
    <div className="transport">
      <button className="icon" title="Start (Home)" onClick={() => setTime(0)}>⏮</button>
      <button className="icon" title="Previous frame (←)" onClick={() => setTime(Math.max(0, time - 1 / fps))}>◂</button>
      <button className="play" title="Play / pause (Space)" data-testid="play"
        onClick={() => { if (!playing && time >= dur - 0.01) setTime(0); setPlaying(!playing); }}>
        {playing ? "❚❚" : "▶"}
      </button>
      <button className="icon" title="Next frame (→)" onClick={() => setTime(Math.min(dur, time + 1 / fps))}>▸</button>
      <button className="icon" title="End (End)" onClick={() => setTime(dur)}>⏭</button>
      <span className="tc mono" data-testid="timecode">{fmtTime(time, true)} / {fmtTime(dur, true)}</span>
    </div>
  );
}

// ------------------------------------------------------------------ video layers

function sourceUrl(pid: string, a: Asset | undefined, derivedProxy?: string | null) {
  if (derivedProxy) return derivedProxy;
  if (!a || !a.proxy) return null;
  return mediaUrl(pid, a.id, a.proxy);
}

function syncVideo(el: HTMLVideoElement | null, active: boolean, src: number, speed: number, playing: boolean, vol: number, muted: boolean) {
  if (!el) return;
  if (!active) {
    if (!el.paused) el.pause();
    return;
  }
  el.playbackRate = Math.max(0.0625, Math.min(16, speed));
  el.muted = muted;
  el.volume = Math.max(0, Math.min(1, vol));
  const drift = Math.abs(el.currentTime - src);
  if (playing) {
    if (drift > 0.25) el.currentTime = src;
    if (el.paused) el.play().catch(() => undefined);
  } else {
    if (!el.paused) el.pause();
    if (drift > 0.02) el.currentTime = src;
  }
}

function zoomStyle(p: Project, t: number): CSSProperties {
  let s = 1, ox = 50, oy = 42, tx = 0, ty = 0;
  for (const e of p.tracks.effects.items) {
    if (p.tracks.effects.hidden || t < e.start || t >= e.start + e.duration) continue;
    const k = (t - e.start) / Math.max(0.01, e.duration);
    const a = e.amount || 1.2;
    if (e.type === "punchIn") s = a;
    else if (e.type === "zoomIn") s = 1 + (a - 1) * k;
    else if (e.type === "zoomOut") s = a - (a - 1) * k;
    else if (e.type === "shake") {
      tx = Math.sin(t * 61) * 14 * (a - 0.9);
      ty = Math.cos(t * 47) * 10 * (a - 0.9);
    }
    ox = e.x * 100;
    oy = e.y * 100;
  }
  return { transform: `translate(${tx}px, ${ty}px) scale(${s})`, transformOrigin: `${ox}% ${oy}%` };
}

function ClipMedia({ clip, asset, active, src, playing, muted, W, H, z }: {
  clip: Clip; asset: Asset | undefined; active: boolean; src: number; playing: boolean; muted: boolean; W: number; H: number; z?: number;
}) {
  const { project, derived } = useEditor();
  const ref = useRef<HTMLVideoElement>(null);
  const d = derived[clip.id];
  const url = sourceUrl(project.id, asset, d?.ready ? d.proxy : null);
  useEffect(() => {
    syncVideo(ref.current, active, src, clip.speed, playing, clip.volume, muted || clip.muted);
  });
  if (!url || !asset) return null;
  const f = clipFrame(clip, asset, W, H);
  const style: CSSProperties = {
    left: f.left, top: f.top, width: f.width, height: f.height, clipPath: f.clip,
    transformOrigin: `${f.originX}px ${f.originY}px`,
    transform: `rotate(${f.rotate}deg)${f.flip ? " scaleX(-1)" : ""}`,
    filter: cssFilter(clip.color), visibility: active ? "visible" : "hidden", zIndex: z,
  };
  if (asset.kind === "image") return <img className="media" src={url} style={style} alt="" draggable={false} />;
  return <video className="media" ref={ref} src={url} style={style} preload="auto" playsInline />;
}

function MainLayer({ placed, act, time, playing, assets }: {
  placed: Placed[]; act: Placed | null; time: number; playing: boolean; assets: Record<string, Asset>;
}) {
  const { project: p } = useEditor();
  const W = p.settings.width, H = p.settings.height;
  const fade = fadeOpacity(p, time);
  // one element per clip keeps the next clip preloaded and seeking instant
  return (
    <div className="layer main-layer" style={{ ...zoomStyle(p, time), opacity: fade }}>
      {act && act.clip.transform.fit !== "fill" && (
        <div className="fit-bg" style={{ background: p.settings.bg.mode === "color" ? p.settings.bg.color : "#16161c" }} />
      )}
      {!p.tracks.main.hidden && placed.map((pl) => {
        const isAct = act?.clip.id === pl.clip.id;
        const near = isAct || Math.abs(pl.start - time) < 3 || (time >= pl.start && time < pl.end);
        if (!near) return null;
        return (
          <ClipMedia key={pl.clip.id} clip={pl.clip} asset={assets[pl.clip.assetId]} active={isAct}
            src={isAct ? toSource(pl, time) : pl.clip.in} playing={playing} muted={p.tracks.main.muted} W={W} H={H} />
        );
      })}
    </div>
  );
}

function fadeOpacity(p: Project, t: number) {
  const dur = totalDuration(p);
  const { fadeIn, fadeOut } = p.settings;
  let o = 1;
  if (fadeIn > 0 && t < fadeIn) o = Math.min(o, t / fadeIn);
  if (fadeOut > 0 && t > dur - fadeOut) o = Math.min(o, (dur - t) / fadeOut);
  return Math.max(0, o);
}

function OverlayLayer({ time, playing }: { time: number; playing: boolean }) {
  const { project: p, assets } = useEditor();
  if (p.tracks.overlay.hidden) return null;
  const W = p.settings.width, H = p.settings.height;
  return (
    <div className="layer">
      {p.tracks.overlay.clips.map((c) => {
        const start = c.start || 0;
        const end = start + clipDuration(c);
        if (time < start - 2 || time > end + 0.5) return null;
        const active = time >= start && time < end;
        return <ClipMedia key={c.id} clip={c} asset={assets[c.assetId]} active={active}
          src={c.in + (time - start) * c.speed} playing={playing} muted={p.tracks.overlay.muted} W={W} H={H} />;
      })}
    </div>
  );
}

function EffectsFlash({ p, time }: { p: Project; time: number }) {
  let o = 0, color = "#fff";
  for (const e of p.tracks.effects.items) {
    if (p.tracks.effects.hidden || time < e.start || time >= e.start + e.duration) continue;
    if (e.type === "flash" || e.type === "flashWhite") {
      o = Math.max(o, 1 - (time - e.start) / Math.max(0.01, e.duration));
      color = e.type === "flash" ? "#fff" : "#fff";
    }
  }
  return o > 0 ? <div className="layer" style={{ background: color, opacity: o * 0.8 }} /> : null;
}

/** Background music / voice-over clips play through <audio> during live playback. */
function AudioPlayers() {
  const { project: p, assets, time, playing } = useEditor();
  return (
    <>
      {p.tracks.audio.clips.map((c) => {
        const a = assets[c.assetId];
        if (!a?.proxy) return null;
        return <AudioClipPlayer key={c.id} url={mediaUrl(p.id, a.id, a.proxy)} active={time >= c.start && time < c.start + (c.out - c.in)}
          src={c.in + time - c.start} playing={playing} vol={p.tracks.audio.muted ? 0 : c.volume} />;
      })}
    </>
  );
}

function AudioClipPlayer({ url, active, src, playing, vol }: { url: string; active: boolean; src: number; playing: boolean; vol: number }) {
  const ref = useRef<HTMLAudioElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (!active || !playing) { if (!el.paused) el.pause(); return; }
    el.volume = Math.max(0, Math.min(1, vol));
    if (Math.abs(el.currentTime - src) > 0.3) el.currentTime = src;
    if (el.paused) el.play().catch(() => undefined);
  });
  return <audio ref={ref} src={url} preload="auto" />;
}

// ------------------------------------------------------------------ graphics (approximate, draggable)

function useDrag(kind: "text" | "stickers", id: string) {
  const { update, select, project } = useEditor();
  return (e: React.PointerEvent) => {
    e.stopPropagation();
    select({ kind, id });
    const stage = (e.currentTarget as HTMLElement).closest(".stage") as HTMLElement;
    const r = stage.getBoundingClientRect();
    const track = project.tracks[kind];
    if (track.locked) return;
    const item = (track.items as any[]).find((x) => x.id === id);
    const sx = e.clientX, sy = e.clientY, x0 = item.x, y0 = item.y;
    const move = (ev: PointerEvent) => {
      const nx = Math.max(0, Math.min(1, x0 + (ev.clientX - sx) / r.width));
      const ny = Math.max(0, Math.min(1, y0 + (ev.clientY - sy) / r.height));
      update((pp) => {
        const it = (pp.tracks[kind].items as any[]).find((x) => x.id === id);
        if (it) { it.x = +nx.toFixed(4); it.y = +ny.toFixed(4); }
      }, `drag-${id}`);
    };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };
}

function animState(t: number, start: number, duration: number, animIn: string, animOut: string, d: number, dir: string) {
  const k = (t - start);
  const out = start + duration - t;
  let opacity = 1, sc = 1, dx = 0, dy = 0;
  if (k < d && animIn !== "none") {
    const q = Math.max(0, k / d);
    const e = 1 - Math.pow(1 - q, 3);
    if (animIn === "fade" || animIn === "typewriter") opacity = q;
    else if (animIn === "pop" || animIn === "bounce" || animIn === "zoom") { sc = 0.4 + 0.6 * e + (q > 0.6 ? 0 : 0.1 * Math.sin(q * Math.PI)); opacity = Math.min(1, q * 2); }
    else if (animIn === "slide") {
      const dist = 160 * (1 - e);
      dx = dir === "left" ? -dist : dir === "right" ? dist : 0;
      dy = dir === "up" ? dist : dir === "down" ? -dist : 0;
      opacity = q;
    } else opacity = q;
  }
  if (out < d && animOut !== "none") opacity = Math.min(opacity, Math.max(0, out / d));
  return { opacity, transform: `translate(${dx}px, ${dy}px) scale(${sc})` };
}

const hexA = (hex: string, a: number) => {
  const n = parseInt(hex.replace("#", ""), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
};

const outlineShadow = (w: number, color: string, shadow: number) => {
  const s: string[] = [];
  if (w > 0) for (let a = 0; a < 16; a++) s.push(`${(Math.cos(a / 8 * Math.PI) * w).toFixed(1)}px ${(Math.sin(a / 8 * Math.PI) * w).toFixed(1)}px 0 ${color}`);
  if (shadow > 0) s.push(`${shadow * 1.5}px ${shadow * 1.5}px ${shadow * 2}px rgba(0,0,0,.6)`);
  return s.join(",") || "none";
};

function TextLayer({ items, time }: { items: TextItem[]; time: number }) {
  return (
    <div className="layer graphics">
      {[...items].sort((a, b) => a.layer - b.layer).map((it) =>
        time >= it.start && time < it.start + it.duration ? <TextGraphic key={it.id} it={it} time={time} /> : null)}
    </div>
  );
}

function TextGraphic({ it, time }: { it: TextItem; time: number }) {
  const { selection, project } = useEditor();
  const onDown = useDrag("text", it.id);
  const W = project.settings.width, H = project.settings.height;
  const st = animState(time, it.start, it.duration, it.animIn, it.animOut, it.animDuration, it.direction);
  const sel = selection?.kind === "text" && selection.id === it.id;
  const card = it.type === "intro" || it.type === "outro";
  let text = it.text;
  if (it.animIn === "typewriter") text = text.slice(0, Math.ceil(text.length * Math.min(1, (time - it.start) / Math.max(0.2, it.duration * 0.5))));
  const font: CSSProperties = {
    fontFamily: `"${it.font}", "Noto Sans Telugu", sans-serif`, fontWeight: it.bold ? 700 : 400,
    fontSize: it.size * 0.8, color: it.color, textShadow: outlineShadow(it.outline, "#000", it.shadow), lineHeight: 1.1,
  };
  const bg: CSSProperties = it.bg === "none" ? {} : {
    background: hexA(it.bgColor, it.bgOpacity), padding: "0.18em 0.45em",
    borderRadius: it.bg === "pill" ? "999px" : it.bg === "bar" ? 4 : 12,
  };
  if (it.type === "lowerThird") Object.assign(bg, { background: hexA(it.bgColor, Math.max(0.5, it.bgOpacity)), borderLeft: `${it.size * 0.12}px solid ${it.accent}`, padding: "0.25em 0.6em", borderRadius: 6 });
  if (it.type === "keyword" || it.type === "popup") Object.assign(bg, { background: it.accent, color: "#111", borderRadius: 999, padding: "0.15em 0.55em", textShadow: "none" });
  if (it.type === "callout") Object.assign(bg, { background: "#fff", color: "#111", borderRadius: 14, padding: "0.25em 0.6em", textShadow: "none" });
  return (
    <>
      {card && <div className="card-bg" style={{ opacity: st.opacity }} />}
      <div className={`graphic ${sel ? "sel" : ""}`} onPointerDown={onDown}
        style={{ left: (card ? 0.5 : it.x) * W, top: (card ? 0.48 : it.y) * H, opacity: st.opacity }}
        title={it.anchor === "face" ? "Floats above the speaker's head in the exact render" : undefined}>
        <div style={{ transform: st.transform, ...font, ...bg, textAlign: "center", whiteSpace: "pre-wrap", maxWidth: W * 0.86 }}>
          {card && <div style={{ width: it.size * 2.5, height: 6, background: it.accent, margin: "0 auto 0.35em" }} />}
          {text}
          {it.subtext && <div style={{ fontSize: "0.42em", fontWeight: 500, opacity: 0.9, color: card ? it.accent : undefined, marginTop: "0.25em" }}>{it.subtext}</div>}
        </div>
      </div>
    </>
  );
}

function StickerLayer({ items, time }: { items: Sticker[]; time: number }) {
  return (
    <div className="layer graphics">
      {items.map((s) => (time >= s.start && time < s.start + s.duration ? <StickerItem key={s.id} s={s} time={time} /> : null))}
    </div>
  );
}

function StickerItem({ s, time }: { s: Sticker; time: number }) {
  const { selection, project } = useEditor();
  const onDown = useDrag("stickers", s.id);
  const W = project.settings.width, H = project.settings.height;
  const anim = s.anim === "spin" || s.anim === "pulse" || s.anim === "point" ? "pop" : s.anim;
  const st = animState(time, s.start, s.duration, anim, "fade", s.animDuration, s.direction);
  const k = time - s.start;
  let extra = "";
  if (s.anim === "pulse") extra = ` scale(${1 + 0.08 * Math.sin(k * 7)})`;
  if (s.anim === "spin") extra = ` rotate(${k * 120}deg)`;
  if (s.anim === "point") extra = ` translateX(${Math.sin(k * 8) * 14}px)`;
  const sel = selection?.kind === "stickers" && selection.id === s.id;
  return (
    <div className={`graphic ${sel ? "sel" : ""}`} onPointerDown={onDown}
      style={{ left: s.x * W, top: s.y * H, opacity: st.opacity }}>
      <div style={{ transform: `${st.transform} rotate(${s.rotation}deg)${extra}` }}>
        <StickerGlyph shape={s.shape} size={s.size} color={s.color} outline={s.outline} />
      </div>
    </div>
  );
}

function CaptionLayer({ time }: { time: number }) {
  const { project: p } = useEditor();
  const caps = p.captions;
  const st = caps.style;
  const words = useMemo(() => (caps.enabled ? mapWords(p).filter((w) => w.text.trim()) : []), [p, caps.enabled]);
  const chunks = useMemo(() => chunkWords(words, st.maxWords, st.maxChars), [words, st.maxWords, st.maxChars]);
  if (!caps.enabled || !chunks.length) return null;
  const idx = chunks.findIndex((ch, i) => {
    const nxt = chunks[i + 1]?.[0].start ?? ch[ch.length - 1].end + 0.6;
    const end = Math.max(ch[ch.length - 1].end + 0.05, Math.min(nxt, ch[ch.length - 1].end + 0.7));
    return time >= ch[0].start && time < end;
  });
  if (idx < 0) return null;
  const ch = chunks[idx];
  const W = p.settings.width, H = p.settings.height;
  const fontFor = (t: string) => (/[ఀ-౿]/.test(t) ? '"Noto Sans Telugu"' : `"${st.font}", "Noto Sans Telugu"`);
  const reveal = ["word", "pop", "bounce", "slide", "fade", "typewriter"].includes(st.animation);
  return (
    <div className="layer captions" style={{ top: st.position * H, width: W }}>
      <div className="cap-line" style={{
        maxWidth: W * 0.86, gap: st.size * 0.28,
        ...(st.bg === "box" ? { background: hexA(st.bgColor, st.bgOpacity), padding: "0.15em 0.4em", borderRadius: 14 } : {}),
      }}>
        {ch.map((w) => {
          const active = time >= w.start && time < w.end;
          const shown = !reveal || time >= w.start;
          const color = w.hl ? st.hlColor : active && st.highlightActive ? st.activeColor : st.color;
          const karaoke = st.animation === "karaoke";
          const kf = karaoke ? Math.max(0, Math.min(1, (time - w.start) / Math.max(0.05, w.end - w.start))) : 1;
          const t = st.uppercase && !/[ఀ-౿]/.test(w.text) ? w.text.trim().toUpperCase() : w.text.trim();
          return (
            <span key={w.id + w.start} className="cap-word" style={{
              fontFamily: fontFor(t), fontWeight: st.bold ? 700 : 400, fontSize: st.size * 0.8,
              color: karaoke ? undefined : color,
              backgroundImage: karaoke ? `linear-gradient(90deg, ${st.hlColor} ${kf * 100}%, ${st.color} ${kf * 100}%)` : undefined,
              WebkitBackgroundClip: karaoke ? "text" : undefined,
              WebkitTextFillColor: karaoke ? "transparent" : undefined,
              textShadow: karaoke ? undefined : outlineShadow(st.outline * 0.8, st.outlineColor, st.shadow),
              transform: active && st.highlightActive ? `scale(${st.hlScale})` : undefined,
              opacity: shown ? 1 : 0,
              ...(st.bg === "pill" && active ? { background: st.activeColor, color: "#fff", borderRadius: 12, padding: "0 0.2em" } : {}),
            }}>{t}</span>
          );
        })}
      </div>
    </div>
  );
}
