import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { api, waitJob } from "../api";
import type { Asset, Catalog, Health, Job, Project, Selection } from "../types";

const HISTORY_LIMIT = 120;

export interface EditorApi {
  project: Project;
  assets: Record<string, Asset>;
  catalog: Catalog;
  health: Health | null;
  selection: Selection;
  select: (s: Selection) => void;
  time: number;
  setTime: (t: number) => void;
  playing: boolean;
  setPlaying: (p: boolean) => void;
  /** Mutate a copy of the project. `key` merges rapid edits of one control into one undo step. */
  update: (fn: (p: Project) => void, key?: string) => void;
  replace: (p: Project, label?: string) => void;
  undo: () => void;
  redo: () => void;
  canUndo: boolean;
  canRedo: boolean;
  saveState: "saved" | "saving" | "dirty" | "error";
  jobs: Job[];
  /** Run a server job with progress in the jobs bar. */
  track: (start: Promise<Job>) => Promise<Job>;
  /** Run assistant/UI operations on the server and apply the resulting project (undoable). */
  runOps: (ops: { op: string; args?: object }[], label?: string) => Promise<string[]>;
  refreshAssets: () => Promise<void>;
  toast: (msg: string, kind?: "info" | "error" | "ok") => void;
  toasts: { id: number; msg: string; kind: string }[];
  /** Clips that need processing (stabilise / background) and whether it is done. */
  derived: Record<string, { key: string; ready: boolean; proxy: string | null }>;
  processClips: () => Promise<void>;
}

const Ctx = createContext<EditorApi | null>(null);
export const useEditor = () => {
  const c = useContext(Ctx);
  if (!c) throw new Error("useEditor outside provider");
  return c;
};

export function EditorProvider({ initial, initialAssets, catalog, health, children }: {
  initial: Project; initialAssets: Record<string, Asset>; catalog: Catalog; health: Health | null; children: ReactNode;
}) {
  const [project, setProject] = useState<Project>(initial);
  const [assets, setAssets] = useState(initialAssets);
  const [selection, select] = useState<Selection>(null);
  const [time, setTimeRaw] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [saveState, setSaveState] = useState<EditorApi["saveState"]>("saved");
  const [jobs, setJobs] = useState<Job[]>([]);
  const [toasts, setToasts] = useState<EditorApi["toasts"]>([]);
  const past = useRef<Project[]>([]);
  const future = useRef<Project[]>([]);
  const lastKey = useRef<{ key: string; at: number } | null>(null);
  const [, bump] = useState(0);
  const projectRef = useRef(project);
  projectRef.current = project;

  const toast = useCallback((msg: string, kind: "info" | "error" | "ok" = "info") => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t.slice(-3), { id, msg, kind }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), kind === "error" ? 8000 : 4000);
  }, []);

  const commit = useCallback((next: Project, key?: string) => {
    const now = Date.now();
    const merge = key && lastKey.current && lastKey.current.key === key && now - lastKey.current.at < 1200;
    if (!merge) {
      past.current.push(projectRef.current);
      if (past.current.length > HISTORY_LIMIT) past.current.shift();
    }
    lastKey.current = key ? { key, at: now } : null;
    future.current = [];
    projectRef.current = next;
    setProject(next);
    setSaveState("dirty");
    bump((n) => n + 1);
  }, []);

  const update = useCallback((fn: (p: Project) => void, key?: string) => {
    const next = structuredClone(projectRef.current);
    fn(next);
    commit(next, key);
  }, [commit]);

  const replace = useCallback((p: Project) => commit({ ...p, id: projectRef.current.id }), [commit]);

  const undo = useCallback(() => {
    const prev = past.current.pop();
    if (!prev) return;
    future.current.push(projectRef.current);
    lastKey.current = null;
    projectRef.current = prev;
    setProject(prev);
    setSaveState("dirty");
    bump((n) => n + 1);
  }, []);

  const redo = useCallback(() => {
    const nxt = future.current.pop();
    if (!nxt) return;
    past.current.push(projectRef.current);
    lastKey.current = null;
    projectRef.current = nxt;
    setProject(nxt);
    setSaveState("dirty");
    bump((n) => n + 1);
  }, []);

  // ---- autosave (debounced)
  useEffect(() => {
    if (saveState !== "dirty") return;
    const h = setTimeout(async () => {
      setSaveState("saving");
      try {
        await api.saveProject(projectRef.current);
        setSaveState((s) => (s === "saving" ? "saved" : s));
      } catch (e) {
        setSaveState("error");
        toast(`Autosave failed: ${(e as Error).message}`, "error");
      }
    }, 700);
    return () => clearTimeout(h);
  }, [project, saveState, toast]);

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (saveState === "dirty" || saveState === "saving") e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [saveState]);

  // ---- assets: poll while anything is still importing
  const refreshAssets = useCallback(async () => {
    setAssets(await api.assets(projectRef.current.id));
  }, []);
  const pending = Object.values(assets).some((a) => a.status !== "ready" && a.status !== "error");
  useEffect(() => {
    if (!pending) return;
    const h = setInterval(() => refreshAssets().catch(() => undefined), 1000);
    return () => clearInterval(h);
  }, [pending, refreshAssets]);

  // ---- jobs
  const track = useCallback(async (start: Promise<Job>) => {
    const j0 = await start;
    setJobs((js) => [...js.filter((x) => x.id !== j0.id), j0]);
    try {
      return await waitJob(j0.id, (j) => setJobs((js) => js.map((x) => (x.id === j.id ? j : x))));
    } finally {
      setTimeout(() => setJobs((js) => js.filter((x) => x.id !== j0.id)), 1500);
    }
  }, []);

  const runOps = useCallback(async (ops: { op: string; args?: object }[], label?: string) => {
    const before = projectRef.current;
    const j = await track(api.ops(before, ops, label));
    const res = j.result as { project: Project; log: string[] };
    if (projectRef.current !== before) {
      // The user kept editing while the server worked: apply on top would lose their edits,
      // so we still apply (the server result includes everything up to `before`) but say so.
      toast("Applied AI edits; changes made while it was running were replaced (undo restores them).", "info");
    }
    commit({ ...res.project, id: before.id });
    await refreshAssets();
    return res.log;
  }, [track, commit, refreshAssets, toast]);

  // ---- derived (baked) clips
  const [derived, setDerived] = useState<EditorApi["derived"]>({});
  const derivedSig = JSON.stringify([...project.tracks.main.clips, ...project.tracks.overlay.clips].map(
    (c) => [c.id, c.enhance.stabilize, c.background.mode, c.background.blur, c.background.color, c.background.image]));
  const loadDerived = useCallback(() => api.derivedStatus(projectRef.current).then(setDerived).catch(() => undefined), []);
  useEffect(() => {
    const h = setTimeout(loadDerived, 400);
    return () => clearTimeout(h);
  }, [derivedSig, loadDerived]);
  const processClips = useCallback(async () => {
    await api.saveProject(projectRef.current);
    await track(api.bake(projectRef.current));
    await loadDerived();
  }, [track, loadDerived]);

  const setTime = useCallback((t: number) => setTimeRaw(Math.max(0, t)), []);

  const value = useMemo<EditorApi>(() => ({
    project, assets, catalog, health, selection, select, time, setTime, playing, setPlaying,
    update, replace, undo, redo, canUndo: past.current.length > 0, canRedo: future.current.length > 0,
    saveState, jobs, track, runOps, refreshAssets, toast, toasts, derived, processClips,
  }), [project, assets, catalog, health, selection, time, setTime, playing, update, replace, undo, redo,
    saveState, jobs, track, runOps, refreshAssets, toast, toasts, derived, processClips]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/** Find a selected item and its track. */
export function findSelected(p: Project, s: Selection): any {
  if (!s) return null;
  const t = p.tracks[s.kind] as any;
  return (t.clips || t.items || []).find((x: any) => x.id === s.id) || null;
}

let counter = 0;
export const newId = (prefix: string) => `${prefix}${Date.now().toString(36)}${(counter++).toString(36)}`;
