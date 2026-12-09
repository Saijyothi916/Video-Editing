import { useEffect, useState } from "react";
import { api, upload } from "../api";
import { totalDuration } from "../state/layout";
import { findSelected, useEditor } from "../state/store";
import { Progress } from "../ui/controls";
import { duplicateSelected, removeSelected, splitAt } from "./actions";
import ExportDialog from "./ExportDialog";
import Inspector from "./Inspector";
import LeftPanel from "./LeftPanel";
import Preview from "./Preview";
import Timeline from "./Timeline";

/** Register the bundled fonts so the live preview uses the same faces as the render. */
function useFonts() {
  const { catalog } = useEditor();
  useEffect(() => {
    const id = "studio-fonts";
    if (document.getElementById(id)) return;
    const css = Object.entries(catalog.fontFiles).map(([fam, [reg, bold]]) =>
      `@font-face{font-family:"${fam}";src:url(/api/fonts/${reg});font-weight:400;font-display:swap}` +
      `@font-face{font-family:"${fam}";src:url(/api/fonts/${bold || reg});font-weight:700;font-display:swap}`).join("\n");
    const el = document.createElement("style");
    el.id = id;
    el.textContent = css;
    document.head.appendChild(el);
  }, [catalog]);
}

export default function Editor() {
  const ed = useEditor();
  const { project: p, update, undo, redo, selection, select, time, setTime, setPlaying } = ed;
  const [exporting, setExporting] = useState(false);
  const [uploads, setUploads] = useState<{ name: string; f: number }[]>([]);
  const [dragOver, setDragOver] = useState(false);
  const [mobileTab, setMobileTab] = useState<"tools" | "preview" | "props">("preview");
  useFonts();

  const importFiles = async (files: FileList | File[]) => {
    for (const f of Array.from(files)) {
      setUploads((u) => [...u, { name: f.name, f: 0 }]);
      try {
        const { asset } = await upload(p.id, f, (fr) => setUploads((u) => u.map((x) => (x.name === f.name ? { ...x, f: fr } : x))));
        await ed.refreshAssets();
        // first video goes straight onto the timeline once it is ready
        if (asset && p.tracks.main.clips.length === 0 && /\.(mp4|mov|m4v|mkv|webm|avi|mts|3gp)$/i.test(f.name)) {
          waitReadyThenAdd(asset.id);
        }
      } catch (e) {
        ed.toast(`${f.name}: ${(e as Error).message}`, "error");
      } finally {
        setUploads((u) => u.filter((x) => x.name !== f.name));
      }
    }
  };

  const waitReadyThenAdd = async (aid: string) => {
    for (let i = 0; i < 600; i++) {
      await new Promise((r) => setTimeout(r, 1000));
      const asset = (await api.assets(p.id))[aid];
      if (asset?.status === "ready") {
        update((pp) => {
          if (pp.tracks.main.clips.length === 0) {
            pp.tracks.main.clips.push({ ...structuredClone(ed.catalog.defaults.clip), id: `c_${Date.now().toString(36)}`, assetId: aid, in: 0, out: asset.duration });
          }
        });
        return;
      }
      if (asset?.status === "error") return;
    }
  };

  // keyboard shortcuts
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (e.target as HTMLElement)?.isContentEditable) return;
      const mod = e.ctrlKey || e.metaKey;
      const dur = totalDuration(p);
      if (mod && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); return; }
      if (mod && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); return; }
      if (mod && e.key.toLowerCase() === "d") {
        e.preventDefault();
        update((pp) => { const id = duplicateSelected(pp, selection); if (id && selection) select({ kind: selection.kind, id }); });
        return;
      }
      if (e.key === " ") { e.preventDefault(); if (!ed.playing && time >= dur - 0.01) setTime(0); setPlaying(!ed.playing); return; }
      if (e.key === "s" || e.key === "S") {
        update((pp) => { const id = splitAt(pp, time, selection); if (id) select({ kind: selection?.kind || "main", id } as any); });
        return;
      }
      if ((e.key === "Delete" || e.key === "Backspace") && selection && findSelected(p, selection)) {
        e.preventDefault();
        update((pp) => removeSelected(pp, selection));
        select(null);
        return;
      }
      const step = e.shiftKey ? 1 : 1 / p.settings.fps;
      if (e.key === "ArrowLeft") { e.preventDefault(); setTime(Math.max(0, time - step)); }
      if (e.key === "ArrowRight") { e.preventDefault(); setTime(Math.min(dur, time + step)); }
      if (e.key === "Home") setTime(0);
      if (e.key === "End") setTime(dur);
      if (e.key === "Escape") select(null);
    };
    document.addEventListener("keydown", on);
    return () => document.removeEventListener("keydown", on);
  }, [p, time, selection, ed.playing, undo, redo, update, select, setTime, setPlaying]); // eslint-disable-line

  return (
    <div className={`editor m-${mobileTab}`}
      onDragOver={(e) => { if (e.dataTransfer.types.includes("Files")) { e.preventDefault(); setDragOver(true); } }}
      onDragLeave={(e) => { if (e.currentTarget === e.target) setDragOver(false); }}
      onDrop={(e) => { if (e.dataTransfer.files.length) { e.preventDefault(); setDragOver(false); importFiles(e.dataTransfer.files); } }}>
      <header className="topbar">
        <a className="back" href="#/" title="All projects">◆</a>
        <input className="title" value={p.name} onChange={(e) => update((pp) => { pp.name = e.target.value; }, "name")} aria-label="Project name" />
        <span className={`save ${ed.saveState}`} data-testid="save-state">
          {{ saved: "Saved", saving: "Saving…", dirty: "Unsaved", error: "Save failed" }[ed.saveState]}
        </span>
        <div className="grow" />
        <button className="icon" onClick={undo} disabled={!ed.canUndo} title="Undo (Ctrl+Z)">↶</button>
        <button className="icon" onClick={redo} disabled={!ed.canRedo} title="Redo (Ctrl+Shift+Z)">↷</button>
        <select value={p.settings.aspect} title="Canvas aspect ratio" data-testid="aspect"
          onChange={(e) => update((pp) => {
            const sizes: Record<string, [number, number]> = { "9:16": [1080, 1920], "16:9": [1920, 1080], "1:1": [1080, 1080], "4:5": [1080, 1350] };
            pp.settings.aspect = e.target.value;
            [pp.settings.width, pp.settings.height] = sizes[e.target.value];
          })}>
          <option value="9:16">9:16 Reel</option><option value="16:9">16:9 YouTube</option>
          <option value="1:1">1:1 Square</option><option value="4:5">4:5 Portrait</option>
        </select>
        <button className="primary" onClick={() => setExporting(true)} disabled={!p.tracks.main.clips.length} data-testid="export-open">Export</button>
      </header>

      <aside className="left"><LeftPanel onImport={importFiles} uploads={uploads} /></aside>
      <main className="center"><Preview /></main>
      <aside className="right"><Inspector /></aside>
      <section className="bottom"><Timeline /></section>

      <nav className="mobile-tabs">
        <button className={mobileTab === "tools" ? "on" : ""} onClick={() => setMobileTab("tools")}>Tools</button>
        <button className={mobileTab === "preview" ? "on" : ""} onClick={() => setMobileTab("preview")}>Preview</button>
        <button className={mobileTab === "props" ? "on" : ""} onClick={() => setMobileTab("props")}>Properties</button>
      </nav>

      {(ed.jobs.length > 0 || uploads.length > 0) && (
        <div className="jobs" data-testid="jobs">
          {uploads.map((u) => (
            <div className="job" key={u.name}><span>Uploading {u.name}</span><Progress value={u.f} /></div>
          ))}
          {ed.jobs.map((j) => (
            <div className={`job ${j.status}`} key={j.id}>
              <span>{j.label}{j.message ? ` — ${j.message}` : ""}</span>
              <Progress value={j.status === "done" ? 1 : j.progress} />
              {(j.status === "running" || j.status === "queued") && (
                <button className="icon" title="Cancel" onClick={() => api.cancelJob(j.id)}>✕</button>
              )}
            </div>
          ))}
        </div>
      )}
      <div className="toasts">
        {ed.toasts.map((t) => <div key={t.id} className={`toast ${t.kind}`}>{t.msg}</div>)}
      </div>
      {dragOver && <div className="drop-overlay">Drop videos, audio or images to import</div>}
      {exporting && <ExportDialog onClose={() => setExporting(false)} />}
    </div>
  );
}
