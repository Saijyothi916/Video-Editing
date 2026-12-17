import { useRef } from "react";
import { api, mediaUrl } from "../../api";
import { fmtTime } from "../../state/layout";
import { useEditor } from "../../state/store";
import { Hint, Progress } from "../../ui/controls";
import { addAsset, addOverlay } from "../actions";

export default function MediaPanel({ onImport, uploads }: { onImport: (f: FileList | File[]) => void; uploads: { name: string; f: number }[] }) {
  const ed = useEditor();
  const { project: p, assets, update, time } = ed;
  const input = useRef<HTMLInputElement>(null);
  const list = Object.values(assets).sort((a: any, b: any) => (a.added || 0) - (b.added || 0));
  const used = new Set([...p.tracks.main.clips, ...p.tracks.overlay.clips, ...p.tracks.audio.clips].map((c) => c.assetId));

  return (
    <div>
      <h3>Media</h3>
      <button className="primary wide" onClick={() => input.current?.click()} data-testid="import">＋ Import media</button>
      <input ref={input} type="file" multiple hidden accept="video/*,audio/*,image/*,.mkv,.mts"
        onChange={(e) => { if (e.target.files) onImport(e.target.files); e.target.value = ""; }} data-testid="file-input" />
      <Hint>Videos, music, voice-overs and images. Drag onto the timeline, or use the buttons. Originals are kept untouched; exports read the full-quality files.</Hint>
      {uploads.map((u) => <div key={u.name} className="asset uploading"><span>{u.name}</span><Progress value={u.f} /></div>)}
      <div className="assets">
        {list.map((a) => (
          <div key={a.id} className={`asset ${a.status}`} draggable={a.status === "ready"}
            onDragStart={(e) => { e.dataTransfer.setData("text/asset-id", a.id); e.dataTransfer.effectAllowed = "copy"; }}
            data-testid="asset">
            <div className="asset-thumb">
              {a.kind === "video" && a.status === "ready" && <img src={mediaUrl(p.id, a.id, "thumb.jpg")} alt="" />}
              {a.kind === "image" && a.status === "ready" && <img src={mediaUrl(p.id, a.id, a.proxy || "proxy.jpg")} alt="" />}
              {a.kind === "audio" && <span className="audio-ico">♫</span>}
              {a.status !== "ready" && a.status !== "error" && <span className="spinner" />}
              {a.duration > 0 && <span className="dur">{fmtTime(a.duration)}</span>}
            </div>
            <div className="asset-meta">
              <b title={a.name}>{a.name}</b>
              <small>
                {a.status === "error" ? <span className="err">Import failed: {a.error}</span>
                  : a.status !== "ready" ? "Importing…"
                    : a.kind === "audio" ? "Audio" : `${a.width}×${a.height}${a.fps ? ` · ${Math.round(a.fps)}fps` : ""}`}
                {used.has(a.id) && " · in use"}
              </small>
              {a.status === "ready" && (
                <div className="asset-actions">
                  {a.kind !== "audio" && <button onClick={() => update((pp) => addAsset(pp, a, ed.catalog))} data-testid="add-to-timeline">＋ Timeline</button>}
                  {a.kind !== "audio" && <button onClick={() => update((pp) => addOverlay(pp, a, ed.catalog, time))} title="Picture-in-picture / B-roll at the playhead">＋ Overlay</button>}
                  {a.kind === "video" && <a className="button" href={mediaUrl(p.id, a.id, "contact.jpg")} target="_blank" rel="noreferrer"
                    title="12 frames with timestamps: check framing and light">Frames</a>}
                  {a.kind === "audio" && <button onClick={() => update((pp) => addAsset(pp, a, ed.catalog, 0))}>＋ Music</button>}
                  <button className="danger" title="Remove from project" onClick={async () => {
                    if (used.has(a.id) && !confirm("This media is used on the timeline. Remove it and its clips?")) return;
                    update((pp) => {
                      for (const k of ["main", "overlay", "audio"] as const) (pp.tracks[k] as any).clips = (pp.tracks[k] as any).clips.filter((c: any) => c.assetId !== a.id);
                      pp.captions.words = pp.captions.words.filter((w) => w.assetId !== a.id);
                    });
                    await api.deleteAsset(p.id, a.id);
                    ed.refreshAssets();
                  }}>✕</button>
                </div>
              )}
            </div>
          </div>
        ))}
      </div>
      {list.length === 0 && uploads.length === 0 && <div className="empty">No media yet</div>}
    </div>
  );
}
