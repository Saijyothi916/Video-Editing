// Pure project edits used by the timeline, keyboard shortcuts and panels.
import { activeClip, clipDuration, layout } from "../state/layout";
import { newId } from "../state/store";
import type { Asset, Catalog, Project, Selection } from "../types";

const clone = <T,>(x: T): T => structuredClone(x);

export function addAsset(p: Project, asset: Asset, catalog: Catalog, at?: number) {
  if (asset.kind === "audio") {
    p.tracks.audio.clips.push({
      ...clone(catalog.defaults.audio), id: newId("a_"), assetId: asset.id,
      start: at ?? 0, in: 0, out: asset.duration,
    });
    return;
  }
  const out = asset.kind === "image" ? 4 : asset.duration;
  p.tracks.main.clips.push({ ...clone(catalog.defaults.clip), id: newId("c_"), assetId: asset.id, in: 0, out });
}

export function addOverlay(p: Project, asset: Asset, catalog: Catalog, at: number) {
  const out = asset.kind === "image" ? 3 : Math.min(asset.duration, 6);
  p.tracks.overlay.clips.push({ ...clone(catalog.defaults.overlay), id: newId("o_"), assetId: asset.id, start: at, in: 0, out });
}

/** Split whatever is under the playhead: the selected item, else the main clip. */
export function splitAt(p: Project, t: number, sel: Selection): string | null {
  if (sel && sel.kind !== "main") {
    const tr = p.tracks[sel.kind] as any;
    const list = tr.clips || tr.items;
    const i = list.findIndex((x: any) => x.id === sel.id);
    if (i < 0) return null;
    const x = list[i];
    if (sel.kind === "overlay" || sel.kind === "audio") {
      const sp = x.speed || 1;
      const local = (t - x.start) * sp;
      if (local <= 0.05 || x.in + local >= x.out - 0.05) return null;
      const b = { ...clone(x), id: newId(sel.kind[0] + "_"), start: t, in: x.in + local };
      x.out = x.in + local;
      if (sel.kind === "audio") { x.fadeOut = 0; b.fadeIn = 0; }
      list.splice(i + 1, 0, b);
      return b.id;
    }
    const local = t - x.start;
    if (local <= 0.05 || local >= x.duration - 0.05) return null;
    const b = { ...clone(x), id: newId(sel.kind[0] + "_"), start: t, duration: x.duration - local };
    x.duration = local;
    list.splice(i + 1, 0, b);
    return b.id;
  }
  const placed = layout(p);
  const a = activeClip(placed, t);
  if (!a) return null;
  const c = a.clip;
  const src = c.in + (t - a.start) * c.speed;
  if (src <= c.in + 0.05 || src >= c.out - 0.05) return null;
  const b = { ...clone(c), id: newId("c_"), in: src, transition: null };
  c.out = src;
  p.tracks.main.clips.splice(a.index + 1, 0, b);
  return b.id;
}

export function removeSelected(p: Project, sel: Selection) {
  if (!sel) return;
  const tr = p.tracks[sel.kind] as any;
  const key = tr.clips ? "clips" : "items";
  tr[key] = tr[key].filter((x: any) => x.id !== sel.id);
  if (sel.kind === "main" && p.tracks.main.clips.length) p.tracks.main.clips[0].transition = null;
}

export function duplicateSelected(p: Project, sel: Selection): string | null {
  if (!sel) return null;
  const tr = p.tracks[sel.kind] as any;
  const list = tr.clips || tr.items;
  const i = list.findIndex((x: any) => x.id === sel.id);
  if (i < 0) return null;
  const x = clone(list[i]);
  x.id = newId(sel.kind[0] + "_");
  if (sel.kind === "main") x.transition = null;
  else if ("duration" in x) x.start += x.duration;
  else x.start += clipDuration(x);
  list.splice(i + 1, 0, x);
  return x.id;
}

/** Remove the main-track gap/clip range between two timeline times (ripple delete). */
export function rippleDeleteRange(p: Project, t0: number, t1: number) {
  splitAt(p, t1, null);
  splitAt(p, t0, null);
  const placed = layout(p);
  p.tracks.main.clips = placed.filter((pl) => !(pl.start >= t0 - 1e-3 && pl.end <= t1 + 1e-3)).map((pl) => pl.clip);
}

export const trackOf = (kind: string) => kind as Exclude<Selection, null>["kind"];
