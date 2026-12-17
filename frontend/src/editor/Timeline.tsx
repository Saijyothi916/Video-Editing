// Multitrack timeline: magnetic main track (reorder, trim, transitions), free tracks for
// overlay video, text, stickers, effects and music; captions shown as word blocks.
import { useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { mediaUrl } from "../api";
import { clipDuration, fmtTime, layout, mapWords, totalDuration } from "../state/layout";
import type { Placed } from "../state/layout";
import { useEditor } from "../state/store";
import type { Asset, Project, Selection } from "../types";
import { addAsset, addOverlay, splitAt } from "./actions";

type FreeKind = "overlay" | "audio" | "text" | "stickers" | "effects" | "fx";

const meta = new Map<string, Promise<any>>();
function useJson<T>(url: string | null): T | null {
  const [v, setV] = useState<T | null>(null);
  useEffect(() => {
    if (!url) return;
    if (!meta.has(url)) meta.set(url, fetch(url).then((r) => (r.ok ? r.json() : null)).catch(() => null));
    let live = true;
    meta.get(url)!.then((x) => live && setV(x));
    return () => { live = false; };
  }, [url]);
  return v;
}

const TRACKS: { key: keyof Project["tracks"] | "captions"; label: string; h: number }[] = [
  { key: "fx", label: "FX", h: 30 },
  { key: "effects", label: "Effects", h: 26 },
  { key: "stickers", label: "Stickers", h: 30 },
  { key: "text", label: "Text", h: 34 },
  { key: "captions", label: "Captions", h: 28 },
  { key: "overlay", label: "Overlay", h: 40 },
  { key: "main", label: "Video", h: 64 },
  { key: "audio", label: "Music", h: 40 },
];

export default function Timeline() {
  const ed = useEditor();
  const { project: p, time, setTime, selection, select, update } = ed;
  const placed = useMemo(() => layout(p), [p]);
  const dur = useMemo(() => totalDuration(p), [p]);
  const [pps, setPps] = useState(60); // pixels per second
  const scroller = useRef<HTMLDivElement>(null);
  const length = Math.max(dur + 10, 30);

  // auto-fit zoom on first load
  const fitted = useRef(false);
  useEffect(() => {
    if (fitted.current || !dur || !scroller.current) return;
    fitted.current = true;
    setPps(Math.max(8, Math.min(200, (scroller.current.clientWidth - 40) / dur)));
  }, [dur]);

  // keep the playhead visible while playing
  useEffect(() => {
    const el = scroller.current;
    if (!el || !ed.playing) return;
    const x = time * pps;
    if (x > el.scrollLeft + el.clientWidth - 60 || x < el.scrollLeft) el.scrollLeft = x - 60;
  }, [time, pps, ed.playing]);

  const snapPoints = useMemo(() => {
    const pts = [0, time, dur];
    placed.forEach((pl) => pts.push(pl.start, pl.end));
    (["overlay", "audio"] as const).forEach((k) => p.tracks[k].clips.forEach((c) => pts.push(c.start || 0, (c.start || 0) + clipDuration(c))));
    (["text", "stickers", "effects", "fx"] as const).forEach((k) => p.tracks[k].items.forEach((x) => pts.push(x.start, x.start + x.duration)));
    return pts;
  }, [p, placed, time, dur]);
  const snap = (t: number, exclude?: number[]) => {
    const tol = 8 / pps;
    let best = t, bd = tol;
    for (const s of snapPoints) {
      if (exclude?.some((e) => Math.abs(e - s) < 1e-6)) continue;
      const d = Math.abs(s - t);
      if (d < bd) { bd = d; best = s; }
    }
    return Math.max(0, best);
  };

  const scrub = (e: React.PointerEvent) => {
    const el = scroller.current!;
    const r = el.getBoundingClientRect();
    const at = (x: number) => Math.max(0, Math.min(dur, (x - r.left + el.scrollLeft) / pps));
    ed.setPlaying(false);
    setTime(at(e.clientX));
    const move = (ev: PointerEvent) => setTime(at(ev.clientX));
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  const onWheel = (e: React.WheelEvent) => {
    if (!(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    setPps((v) => Math.max(4, Math.min(400, v * (e.deltaY < 0 ? 1.15 : 1 / 1.15))));
  };

  const onDropAsset = (kind: "main" | "overlay" | "audio", e: React.DragEvent) => {
    const aid = e.dataTransfer.getData("text/asset-id");
    const a = ed.assets[aid];
    if (!a) return;
    e.preventDefault();
    const el = scroller.current!;
    const t = Math.max(0, (e.clientX - el.getBoundingClientRect().left + el.scrollLeft) / pps);
    update((pp) => {
      if (kind === "overlay" && a.kind !== "audio") addOverlay(pp, a, ed.catalog, snap(t));
      else if (kind === "audio" || a.kind === "audio") addAsset(pp, a, ed.catalog, a.kind === "audio" ? snap(t) : undefined);
      else {
        addAsset(pp, a, ed.catalog);
        // insert where it was dropped
        const clips = pp.tracks.main.clips;
        const c = clips.pop()!;
        const idx = placed.findIndex((pl) => t < pl.start + pl.duration / 2);
        clips.splice(idx < 0 ? clips.length : idx, 0, c);
      }
    });
  };

  return (
    <div className="timeline" onWheel={onWheel}>
      <div className="tl-toolbar">
        <button title="Split at playhead (S)" onClick={() => update((pp) => { const id = splitAt(pp, time, selection); if (id) select({ kind: selection?.kind || "main", id } as Selection); })}>✂ Split</button>
        <button title="Delete selected (Del)" disabled={!selection} onClick={() => document.dispatchEvent(new KeyboardEvent("keydown", { key: "Delete" }))}>🗑 Delete</button>
        <span className="grow" />
        <span className="muted small">{fmtTime(dur, true)} total</span>
        <label className="zoom">
          <span>−</span>
          <input type="range" min={4} max={400} value={pps} onChange={(e) => setPps(+e.target.value)} aria-label="Timeline zoom" />
          <span>+</span>
        </label>
        <button onClick={() => scroller.current && setPps(Math.max(4, (scroller.current.clientWidth - 40) / Math.max(1, dur)))}>Fit</button>
      </div>
      <div className="tl-body">
        <div className="tl-heads">
          <div className="tl-ruler-head" />
          {TRACKS.map((t) => <TrackHead key={t.key} tkey={t.key} label={t.label} h={t.h} />)}
        </div>
        <div className="tl-scroll" ref={scroller}>
          <div className="tl-content" style={{ width: length * pps }}>
            <Ruler pps={pps} length={length} onPointerDown={scrub} />
            {TRACKS.map((t) => (
              <div key={t.key} className={`tl-track tk-${t.key}`} style={{ height: t.h }}
                onPointerDown={(e) => { if (e.target === e.currentTarget) { select(null); scrub(e); } }}
                onDragOver={(e) => { if (t.key === "main" || t.key === "overlay" || t.key === "audio") e.preventDefault(); }}
                onDrop={(e) => (t.key === "main" || t.key === "overlay" || t.key === "audio") && onDropAsset(t.key, e)}>
                {t.key === "main" && <MainTrack placed={placed} pps={pps} h={t.h} snap={snap} />}
                {t.key === "captions" && <CaptionTrack pps={pps} />}
                {t.key !== "main" && t.key !== "captions" && <FreeTrack kind={t.key as FreeKind} pps={pps} snap={snap} />}
              </div>
            ))}
            <div className="playhead" style={{ left: time * pps }}><span /></div>
          </div>
        </div>
      </div>
    </div>
  );
}

function TrackHead({ tkey, label, h }: { tkey: string; label: string; h: number }) {
  const { project: p, update } = useEditor();
  if (tkey === "captions") {
    return (
      <div className="tl-head" style={{ height: h }}>
        <span>{label}</span>
        <button className={`ico ${p.captions.enabled ? "" : "off"}`} title={p.captions.enabled ? "Hide captions" : "Show captions"}
          onClick={() => update((pp) => { pp.captions.enabled = !pp.captions.enabled; })}>{p.captions.enabled ? "👁" : "⊘"}</button>
      </div>
    );
  }
  const tr = p.tracks[tkey as keyof Project["tracks"]];
  const flag = (k: "muted" | "hidden" | "locked") => update((pp) => { (pp.tracks as any)[tkey][k] = !(pp.tracks as any)[tkey][k]; });
  const hasAudio = tkey === "main" || tkey === "overlay" || tkey === "audio";
  return (
    <div className="tl-head" style={{ height: h }}>
      <span>{label}</span>
      {hasAudio && <button className={`ico ${tr.muted ? "off" : ""}`} title={tr.muted ? "Unmute" : "Mute"} onClick={() => flag("muted")}>{tr.muted ? "🔇" : "🔊"}</button>}
      {tkey !== "audio" && <button className={`ico ${tr.hidden ? "off" : ""}`} title={tr.hidden ? "Show" : "Hide"} onClick={() => flag("hidden")}>{tr.hidden ? "⊘" : "👁"}</button>}
      <button className={`ico ${tr.locked ? "on" : ""}`} title={tr.locked ? "Unlock" : "Lock"} onClick={() => flag("locked")}>{tr.locked ? "🔒" : "🔓"}</button>
    </div>
  );
}

function Ruler({ pps, length, onPointerDown }: { pps: number; length: number; onPointerDown: (e: React.PointerEvent) => void }) {
  const steps = [0.5, 1, 2, 5, 10, 15, 30, 60];
  const step = steps.find((s) => s * pps >= 70) || 60;
  const ticks: ReactNode[] = [];
  for (let t = 0; t <= length; t += step) {
    ticks.push(<div key={t} className="tick" style={{ left: t * pps }}><span>{fmtTime(t)}{step < 1 && t % 1 ? ".5" : ""}</span></div>);
  }
  return <div className="tl-ruler" onPointerDown={onPointerDown}>{ticks}</div>;
}

// ------------------------------------------------------------------ main track

function Thumbs({ pid, asset, clipIn, clipOut, width, h }: { pid: string; asset: Asset; clipIn: number; clipOut: number; width: number; h: number }) {
  const m = useJson<{ count: number; w: number; h: number; interval: number }>(asset.thumbs ? mediaUrl(pid, asset.id, "thumbs.json") : null);
  if (asset.kind === "image") return <div className="thumbs" style={{ backgroundImage: `url(${mediaUrl(pid, asset.id, asset.proxy || "proxy.jpg")})`, backgroundSize: `auto ${h}px` }} />;
  if (!m) return null;
  const scale = h / m.h;
  const tw = m.w * scale;
  const n = Math.max(1, Math.ceil(width / tw));
  const cells: ReactNode[] = [];
  for (let i = 0; i < n; i++) {
    const src = clipIn + ((i + 0.5) / n) * (clipOut - clipIn);
    const idx = Math.max(0, Math.min(m.count - 1, Math.floor(src / m.interval)));
    cells.push(<div key={i} className="thumb-cell" style={{
      left: i * tw, width: tw, height: h,
      backgroundImage: `url(${mediaUrl(pid, asset.id, "thumbs.jpg")})`,
      backgroundSize: `${m.count * tw}px ${h}px`, backgroundPosition: `${-idx * tw}px 0`,
    }} />);
  }
  return <div className="thumbs">{cells}</div>;
}

function Wave({ pid, asset, clipIn, clipOut, width, h, color }: { pid: string; asset: Asset; clipIn: number; clipOut: number; width: number; h: number; color: string }) {
  const w = useJson<{ rate: number; peaks: number[] }>(asset.waveform ? mediaUrl(pid, asset.id, "waveform.json") : null);
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current;
    if (!c || !w) return;
    const dpr = window.devicePixelRatio || 1;
    const cw = Math.min(16000, Math.max(1, Math.round(width)));
    c.width = cw * dpr; c.height = h * dpr;
    const g = c.getContext("2d")!;
    g.scale(dpr, dpr);
    g.fillStyle = color;
    const a = clipIn * w.rate, b = clipOut * w.rate;
    for (let x = 0; x < cw; x++) {
      const i0 = Math.floor(a + (x / cw) * (b - a)), i1 = Math.max(i0 + 1, Math.floor(a + ((x + 1) / cw) * (b - a)));
      let m = 0;
      for (let i = i0; i < i1 && i < w.peaks.length; i++) m = Math.max(m, w.peaks[i]);
      const hh = (m / 255) * h * 0.95;
      g.fillRect(x, (h - hh) / 2, 1, Math.max(1, hh));
    }
  }, [w, width, h, clipIn, clipOut, color]);
  return <canvas ref={ref} className="wave" style={{ width, height: h }} />;
}

function MainTrack({ placed, pps, h, snap }: { placed: Placed[]; pps: number; h: number; snap: (t: number, ex?: number[]) => number }) {
  const ed = useEditor();
  const { project: p, assets, selection, select, update } = ed;
  const [drag, setDrag] = useState<{ id: string; dx: number; target: number } | null>(null);
  const locked = p.tracks.main.locked;

  const startMove = (e: React.PointerEvent, pl: Placed) => {
    e.stopPropagation();
    select({ kind: "main", id: pl.clip.id });
    if (locked) return;
    const sx = e.clientX;
    let moved = false;
    const move = (ev: PointerEvent) => {
      const dx = ev.clientX - sx;
      if (!moved && Math.abs(dx) < 5) return;
      moved = true;
      const centre = pl.start + pl.duration / 2 + dx / pps;
      let target = placed.filter((q) => q.clip.id !== pl.clip.id && q.start + q.duration / 2 < centre).length;
      target = Math.max(0, Math.min(placed.length - 1, target));
      setDrag({ id: pl.clip.id, dx, target });
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      setDrag((d) => {
        if (d && moved && d.target !== pl.index) {
          update((pp) => {
            const clips = pp.tracks.main.clips;
            const [c] = clips.splice(pl.index, 1);
            clips.splice(d.target, 0, c);
            if (clips[0]) clips[0].transition = null;
          });
        }
        return null;
      });
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  const startTrim = (e: React.PointerEvent, pl: Placed, side: "l" | "r") => {
    e.stopPropagation();
    select({ kind: "main", id: pl.clip.id });
    if (locked) return;
    const asset = assets[pl.clip.assetId];
    const maxOut = asset?.kind === "image" ? 3600 : asset?.duration || pl.clip.out;
    const sx = e.clientX;
    const c0 = { ...pl.clip };
    const move = (ev: PointerEvent) => {
      const dt = ((ev.clientX - sx) / pps) * c0.speed;
      update((pp) => {
        const c = pp.tracks.main.clips[pl.index];
        if (side === "l") {
          const edge = snap(pl.start + (ev.clientX - sx) / pps, [pl.start]);
          const d2 = (edge - pl.start) * c0.speed;
          c.in = Math.max(0, Math.min(c0.out - 0.1, c0.in + (Math.abs(d2 - dt) < 0.5 ? d2 : dt)));
        } else {
          const edge = snap(pl.end + (ev.clientX - sx) / pps, [pl.end]);
          const d2 = (edge - pl.end) * c0.speed;
          c.out = Math.min(maxOut, Math.max(c0.in + 0.1, c0.out + (Math.abs(d2 - dt) < 0.5 ? d2 : dt)));
        }
      }, `trim-${pl.clip.id}`);
    };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  return (
    <>
      {placed.map((pl) => {
        const a = assets[pl.clip.assetId];
        const sel = selection?.kind === "main" && selection.id === pl.clip.id;
        const w = pl.duration * pps;
        const dragging = drag?.id === pl.clip.id;
        const d = ed.derived[pl.clip.id];
        return (
          <div key={pl.clip.id} className={`tl-clip main ${sel ? "sel" : ""} ${dragging ? "dragging" : ""}`}
            style={{ left: pl.start * pps + (dragging ? drag!.dx : 0), width: w, height: h - 6 }}
            onPointerDown={(e) => startMove(e, pl)} data-testid="main-clip">
            {a && <Thumbs pid={p.id} asset={a} clipIn={pl.clip.in} clipOut={pl.clip.out} width={w} h={h - 22} />}
            {a?.hasAudio && <Wave pid={p.id} asset={a} clipIn={pl.clip.in} clipOut={pl.clip.out} width={w} h={14} color={pl.clip.muted || p.tracks.main.muted ? "#555" : "#7cf2c0"} />}
            <div className="clip-label">
              {pl.clip.speed !== 1 && <b>{pl.clip.speed}× </b>}
              {d && <b title={d.ready ? "Processed (stabilise/background)" : "Needs processing — see the inspector"}>{d.ready ? "✓ " : "⚙ "}</b>}
              {a?.name || "missing media"}
            </div>
            <div className="trim l" onPointerDown={(e) => startTrim(e, pl, "l")} />
            <div className="trim r" onPointerDown={(e) => startTrim(e, pl, "r")} />
            {pl.trans > 0 && <div className="trans-mark" style={{ width: pl.trans * pps }} title={`${pl.clip.transition?.type} ${pl.trans.toFixed(2)}s`}>⧓</div>}
          </div>
        );
      })}
      {drag && placed[drag.target] && (
        <div className="drop-marker" style={{ left: (drag.target > (placed.find((q) => q.clip.id === drag.id)?.index ?? 0) ? placed[drag.target].end : placed[drag.target].start) * pps }} />
      )}
    </>
  );
}

// ------------------------------------------------------------------ free tracks

function itemLabel(kind: FreeKind, x: any, assets: Record<string, Asset>) {
  if (kind === "text") return x.text || x.type;
  if (kind === "stickers") return `★ ${x.shape}`;
  if (kind === "fx") return `✺ ${x.fx}${x.text ? ` · ${x.text}` : ""}`;
  if (kind === "effects") return `${x.type} ${x.type.includes("zoom") || x.type === "punchIn" ? `${x.amount}×` : ""}`;
  return assets[x.assetId]?.name || "media";
}

function FreeTrack({ kind, pps, snap }: { kind: FreeKind; pps: number; snap: (t: number, ex?: number[]) => number }) {
  const ed = useEditor();
  const { project: p, assets, selection, select, update } = ed;
  const tr = p.tracks[kind] as any;
  const list: any[] = tr.clips || tr.items;
  const isMedia = kind === "overlay" || kind === "audio";
  const len = (x: any) => (isMedia ? clipDuration(x) : x.duration);

  const startDrag = (e: React.PointerEvent, x: any, mode: "move" | "l" | "r") => {
    e.stopPropagation();
    select({ kind, id: x.id });
    if (tr.locked) return;
    const sx = e.clientX;
    const x0 = structuredClone(x);
    const asset = isMedia ? assets[x.assetId] : null;
    const maxOut = asset ? (asset.kind === "image" ? 3600 : asset.duration) : Infinity;
    const move = (ev: PointerEvent) => {
      const dt = (ev.clientX - sx) / pps;
      update((pp) => {
        const l2 = ((pp.tracks[kind] as any).clips || (pp.tracks[kind] as any).items) as any[];
        const it = l2.find((q) => q.id === x.id);
        if (!it) return;
        if (mode === "move") {
          let ns = Math.max(0, x0.start + dt);
          const sEnd = snap(ns + len(x0), [x0.start + len(x0), x0.start]);
          const sStart = snap(ns, [x0.start, x0.start + len(x0)]);
          if (Math.abs(sStart - ns) <= Math.abs(sEnd - len(x0) - ns)) ns = sStart; else ns = sEnd - len(x0);
          it.start = +Math.max(0, ns).toFixed(3);
        } else if (mode === "l") {
          const ns = Math.min(x0.start + len(x0) - 0.1, Math.max(0, snap(x0.start + dt, [x0.start])));
          const d = ns - x0.start;
          if (isMedia) {
            const din = d * (x0.speed || 1);
            if (x0.in + din < 0) return;
            it.in = x0.in + din;
          } else it.duration = x0.duration - d;
          it.start = +ns.toFixed(3);
        } else {
          const ne = Math.max(x0.start + 0.1, snap(x0.start + len(x0) + dt, [x0.start + len(x0)]));
          if (isMedia) it.out = Math.min(maxOut, x0.in + (ne - x0.start) * (x0.speed || 1));
          else it.duration = +(ne - x0.start).toFixed(3);
        }
      }, `drag-${x.id}`);
    };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  return (
    <>
      {list.map((x) => {
        const sel = selection?.kind === kind && selection.id === x.id;
        const w = len(x) * pps;
        const a = isMedia ? assets[x.assetId] : null;
        return (
          <div key={x.id} className={`tl-clip ${kind} ${sel ? "sel" : ""}`} style={{ left: x.start * pps, width: Math.max(4, w) }}
            onPointerDown={(e) => startDrag(e, x, "move")} title={itemLabel(kind, x, assets)}>
            {kind === "audio" && a && <Wave pid={p.id} asset={a} clipIn={x.in} clipOut={x.out} width={w} h={34} color="#9db4ff" />}
            {kind === "overlay" && a && <Thumbs pid={p.id} asset={a} clipIn={x.in} clipOut={x.out} width={w} h={34} />}
            <div className="clip-label">{itemLabel(kind, x, assets)}</div>
            <div className="trim l" onPointerDown={(e) => startDrag(e, x, "l")} />
            <div className="trim r" onPointerDown={(e) => startDrag(e, x, "r")} />
          </div>
        );
      })}
    </>
  );
}

function CaptionTrack({ pps }: { pps: number }) {
  const { project: p, select, setTime } = useEditor();
  const words = useMemo(() => mapWords(p), [p]);
  if (!words.length) return <div className="tl-empty">Captions appear here after transcription (Captions panel)</div>;
  return (
    <>
      {words.map((w) => (
        <div key={w.id + w.start} className={`tl-word ${w.hl ? "hl" : ""}`} style={{ left: w.start * pps, width: Math.max(2, (w.end - w.start) * pps) }}
          title={w.text} onPointerDown={(e) => { e.stopPropagation(); setTime(w.start + 0.01); select(null); }}>
          {pps > 40 ? w.text : ""}
        </div>
      ))}
    </>
  );
}
