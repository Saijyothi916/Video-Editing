// Mirror of backend/app/render/timeline.py and geometry.py. The render uses the Python
// versions; these give the editor the same timing and framing for live playback.
import type { Asset, Clip, Project, Word } from "../types";

export const MIN_CLIP = 1 / 30;

export interface Placed { index: number; clip: Clip; start: number; duration: number; trans: number; end: number }

export const clipDuration = (c: { in: number; out: number; speed?: number }) =>
  Math.max(MIN_CLIP, (c.out - c.in) / Math.max(0.05, c.speed || 1));

export function layout(project: Project): Placed[] {
  const out: Placed[] = [];
  let t = 0;
  let prev = 0;
  project.tracks.main.clips.forEach((c, i) => {
    const dur = clipDuration(c);
    let d = 0;
    const tr = c.transition;
    if (i > 0 && tr && tr.type && tr.type !== "none" && tr.type !== "cut") {
      d = Math.max(0, Math.min(tr.duration || 0.5, dur / 2 - 0.01, prev / 2 - 0.01));
      if (d < 0.04) d = 0;
    }
    const start = t - d;
    out.push({ index: i, clip: c, start, duration: dur, trans: d, end: start + dur });
    t = start + dur;
    prev = dur;
  });
  return out;
}

export function totalDuration(p: Project): number {
  const pl = layout(p);
  const ends = [pl.length ? pl[pl.length - 1].end : 0];
  for (const o of p.tracks.overlay.clips) ends.push((o.start || 0) + clipDuration(o));
  for (const k of ["text", "stickers", "effects", "fx"] as const) for (const x of p.tracks[k].items) ends.push(x.start + x.duration);
  for (const a of p.tracks.audio.clips) ends.push(a.start + (a.out - a.in));
  return pl.length ? pl[pl.length - 1].end : Math.max(0, ...ends);
}

export function activeClip(placed: Placed[], t: number): Placed | null {
  let best: Placed | null = null;
  for (const p of placed) {
    if (p.start - 1e-6 <= t && t < p.end) {
      if (!best || t >= p.start + p.trans / 2) best = p;
    }
  }
  if (!best && placed.length && t >= placed[placed.length - 1].end - 1e-6) best = placed[placed.length - 1];
  return best;
}

export const toSource = (p: Placed, t: number) => p.clip.in + (t - p.start) * p.clip.speed;
export const toTimeline = (p: Placed, s: number) => p.start + (s - p.clip.in) / p.clip.speed;

export interface TlWord extends Word { clipId: string }

export function mapWords(project: Project, placed = layout(project)): TlWord[] {
  const byAsset = new Map<string, Placed[]>();
  for (const p of placed) {
    if (!byAsset.has(p.clip.assetId)) byAsset.set(p.clip.assetId, []);
    byAsset.get(p.clip.assetId)!.push(p);
  }
  const out: TlWord[] = [];
  for (const w of project.captions.words) {
    const mid = (w.start + w.end) / 2;
    for (const p of byAsset.get(w.assetId) || []) {
      const c = p.clip;
      if (c.in - 1e-3 <= mid && mid < c.out + 1e-3) {
        const s = Math.max(p.start, toTimeline(p, Math.max(w.start, c.in)));
        const e = Math.min(p.end, toTimeline(p, Math.min(w.end, c.out)));
        if (e - s > 0.01) out.push({ ...w, start: s, end: e, clipId: c.id });
      }
    }
  }
  return out.sort((a, b) => a.start - b.start);
}

/** Group timeline words into caption chunks like captions/ass.py chunk_words. */
export function chunkWords(words: TlWord[], maxWords: number, maxChars: number): TlWord[][] {
  const chunks: TlWord[][] = [];
  let cur: TlWord[] = [];
  for (const w of words) {
    if (cur.length) {
      const last = cur[cur.length - 1].text.trim();
      const gap = w.start - cur[cur.length - 1].end;
      const chars = cur.reduce((n, x) => n + x.text.length + 1, 0) + w.text.length;
      const punct = ".?!,;:".includes(last.slice(-1)) && last.length > 0;
      if (gap > 0.6 || cur.length >= (maxWords || 3) || chars > (maxChars || 22) || (punct && cur.length >= 2) ||
          (last.length > 0 && ".?!".includes(last.slice(-1)))) {
        chunks.push(cur);
        cur = [];
      }
    }
    cur.push(w);
  }
  if (cur.length) chunks.push(cur);
  return chunks;
}

// ------------------------------------------------------------------ geometry (CSS approximation)

export interface Frame { left: number; top: number; width: number; height: number; rotate: number; clip: string; flip: boolean; originX: number; originY: number }

/**
 * Where the (cropped) proxy video sits inside a W×H canvas, as CSS box values in canvas
 * pixels. Same maths as geometry.clip_geometry: crop → rotation (+tilt, auto-zoomed) → fit.
 */
export function clipFrame(clip: Clip, asset: Asset | undefined, W: number, H: number): Frame {
  const tr = clip.transform;
  const sw = asset?.width || W, sh = asset?.height || H;
  const c = tr.crop || { l: 0, t: 0, r: 0, b: 0 };
  const [l, t, r, b] = [c.l, c.t, c.r, c.b].map((v) => Math.max(0, Math.min(0.45, v || 0)));
  let cw = sw * (1 - l - r), ch = sh * (1 - t - b);
  const total = (tr.rotation || 0) + (clip.enhance?.tilt || 0);
  const quarter = ((Math.round(total / 90) % 4) + 4) % 4;
  const residual = total - Math.round(total / 90) * 90;
  if (quarter % 2) [cw, ch] = [ch, cw];
  let zoom = 1;
  if (Math.abs(residual) > 0.01) {
    const a = (Math.abs(residual) * Math.PI) / 180;
    zoom = Math.max(Math.cos(a) + (ch / cw) * Math.sin(a), Math.cos(a) + (cw / ch) * Math.sin(a));
  }
  const w2 = cw / zoom, h2 = ch / zoom;
  let s: number, cx: number, cy: number;
  if (tr.fit === "fill" || tr.fit === "panel") {
    // panel: the clip covers a full-width band (split-screen layouts); fill: the whole canvas
    const py = tr.fit === "panel" ? H * (tr.panel?.y ?? 0) : 0;
    const ph = tr.fit === "panel" ? Math.min(H - py, H * (tr.panel?.h ?? 0.4)) : H;
    const rf = clip.enhance?.reframe;
    s = Math.max(W / w2, ph / h2) * Math.max(1, rf?.zoom || 1);
    const sw2 = w2 * s, sh2 = h2 * s;
    // reframe centre (source coords → approximately the same point after crop)
    let fx = 0.5, fy = 0.5;
    if (rf) {
      fx = (rf.cx - l) / Math.max(1e-6, 1 - l - r);
      fy = (rf.cy - t) / Math.max(1e-6, 1 - t - b);
    }
    const offX = Math.max(0, Math.min(sw2 - W, fx * sw2 - W / 2));
    const offY = Math.max(0, Math.min(sh2 - ph, fy * sh2 - ph / 2));
    cx = sw2 / 2 - offX;
    cy = sh2 / 2 - offY + py;
  } else {
    s = Math.min(W / w2, H / h2) * (tr.fit === "custom" ? Math.max(0.05, tr.scale || 1) : 1);
    cx = W / 2 + (tr.fit === "custom" ? (tr.x || 0) * W : 0);
    cy = H / 2 + (tr.fit === "custom" ? (tr.y || 0) * H : 0);
  }
  // The <video> shows the whole source: one source pixel = s canvas pixels (the auto-zoom
  // for straightening is already in s via the smaller w2/h2). clip-path removes the crop and
  // the element is rotated around the crop window's centre, placed at (cx, cy).
  const fullW = sw * s, fullH = sh * s;
  const dx = ((l - r) / 2) * fullW, dy = ((t - b) / 2) * fullH;
  return {
    left: cx - fullW / 2 - dx, top: cy - fullH / 2 - dy, width: fullW, height: fullH,
    rotate: total, flip: !!tr.flipH,
    clip: `inset(${t * 100}% ${r * 100}% ${b * 100}% ${l * 100}%)`,
    originX: fullW / 2 + dx, originY: fullH / 2 + dy,
  };
}

/** Rough CSS filter preview for the colour settings (the export uses the real ffmpeg chain). */
export function cssFilter(c: Clip["color"]): string {
  const f: string[] = [];
  const exp = 1 + (c.exposure || 0) / 200 + (c.lowLight || 0) / 300;
  const bri = exp * (1 + (c.brightness || 0) / 250);
  if (Math.abs(bri - 1) > 0.001) f.push(`brightness(${bri.toFixed(3)})`);
  if (c.contrast) f.push(`contrast(${(1 + c.contrast / 200).toFixed(3)})`);
  let sat = 1 + (c.saturation || 0) / 100;
  if (c.look === "bw") sat = 0;
  if (Math.abs(sat - 1) > 0.001) f.push(`saturate(${sat.toFixed(3)})`);
  if (c.temperature > 0) f.push(`sepia(${(c.temperature / 400).toFixed(3)})`);
  if (c.temperature < 0) f.push(`hue-rotate(${(c.temperature / 10).toFixed(1)}deg)`);
  const looks: Record<string, string> = {
    dslr: "contrast(1.06) saturate(1.05)", cinematic: "contrast(1.1) saturate(0.95)",
    film: "sepia(0.12) contrast(0.96)", moody: "brightness(0.92) saturate(0.8) contrast(1.08)",
    golden: "sepia(0.18) saturate(1.1)", clean: "brightness(1.04) contrast(0.94)",
    vivid: "saturate(1.25) contrast(1.05)", vintage: "sepia(0.25) contrast(0.9)",
  };
  if (looks[c.look]) f.push(looks[c.look]);
  return f.join(" ") || "none";
}

export const fmtTime = (t: number, ms = false) => {
  t = Math.max(0, t);
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  return ms ? `${m}:${s.toFixed(2).padStart(5, "0")}` : `${m}:${Math.floor(s).toString().padStart(2, "0")}`;
};

/** Recording time → timeline time (mirror of render/workbench.py source_to_timeline). */
export function srcToTl(project: Project, aid: string | undefined, s: number | null | undefined): number | null {
  if (s == null) return null;
  let best: number | null = null;
  for (const pl of layout(project)) {
    const c = pl.clip;
    if (aid && c.assetId !== aid) continue;
    if (c.in - 1e-3 <= s && s < c.out + 1e-3) return toTimeline(pl, Math.min(Math.max(s, c.in), c.out));
    if (c.in > s && (best === null || pl.start < best)) best = pl.start;
  }
  return best;
}

/** Timeline time → recording time of the clip on screen. */
export function tlToSrc(project: Project, t: number): number | null {
  const a = activeClip(layout(project), t);
  return a ? toSource(a, Math.min(Math.max(t, a.start), a.end - 1e-3)) : null;
}
