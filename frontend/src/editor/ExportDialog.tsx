import { useEffect, useMemo, useState } from "react";
import { api, waitJob } from "../api";
import { totalDuration } from "../state/layout";
import { useEditor } from "../state/store";
import type { Job, QcCheck } from "../types";
import { Hint, Progress, Segmented, Select } from "../ui/controls";

const fmtSize = (b: number) => (b > 1e9 ? `${(b / 1e9).toFixed(2)} GB` : `${(b / 1e6).toFixed(1)} MB`);

export default function ExportDialog({ onClose }: { onClose: () => void }) {
  const ed = useEditor();
  const { project: p, catalog, assets } = ed;
  const [preset, setPreset] = useState(p.settings.aspect === "16:9" ? "youtube" : p.settings.aspect === "1:1" ? "square" : "reel");
  const [resolution, setResolution] = useState("1080p");
  const [fps, setFps] = useState(String(p.settings.fps));
  const [quality, setQuality] = useState("high");
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [files, setFiles] = useState<{ file: string; url: string; size: number }[]>([]);
  const loadFiles = () => api.exports(p.id).then(setFiles).catch(() => undefined);
  useEffect(() => { loadFiles(); }, []); // eslint-disable-line

  const maxShort = useMemo(() => Math.max(0, ...p.tracks.main.clips.map((c) => {
    const a = assets[c.assetId];
    return a?.width && a?.height ? Math.min(a.width, a.height) : 0;
  })), [p, assets]);
  const can4k = maxShort >= 1440;
  const pr = catalog.exportPresets[preset];
  useEffect(() => { if (pr?.fps) setFps(String(pr.fps)); }, [preset]); // eslint-disable-line

  const start = async () => {
    setError(null);
    try {
      await api.saveProject(p);
      const j0 = await api.export(p, { preset, resolution, fps: +fps, quality, aspect: preset === "custom" ? p.settings.aspect : undefined });
      setJob(j0);
      const done = await waitJob(j0.id, setJob, 600);
      setJob(done);
      loadFiles();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const running = job && (job.status === "running" || job.status === "queued");
  const res = job?.status === "done" ? job.result : null;
  const dur = totalDuration(p);

  return (
    <div className="modal-bg" onClick={(e) => e.target === e.currentTarget && !running && onClose()}>
      <div className="modal" role="dialog" aria-label="Export">
        <header><h2>Export video</h2><button className="icon" onClick={onClose} disabled={!!running}>✕</button></header>
        <div className="modal-body">
          <div className="preset-cards">
            {Object.entries(catalog.exportPresets).map(([k, v]) => (
              <button key={k} className={preset === k ? "on" : ""} onClick={() => setPreset(k)} disabled={!!running} data-testid={`preset-${k}`}>
                <b>{v.label.split(" (")[0]}</b><small>{v.label.includes("(") ? v.label.split("(")[1].replace(")", "") : `${p.settings.aspect} canvas`}</small>
              </button>
            ))}
          </div>
          <Segmented label="Resolution" value={resolution} onChange={setResolution}
            options={catalog.resolutions.map((r) => [r, r === "4k" ? (can4k ? "4K" : "4K (needs 4K source)") : r] as [string, string])} />
          {resolution === "4k" && !can4k && <Hint>Your footage is {maxShort}p; 4K would only upscale it. The server will refuse 4K for this project — pick 1080p.</Hint>}
          <Segmented label="Frame rate" value={fps} onChange={setFps} options={[["30", "30 fps"], ["60", "60 fps"]]} />
          <Select label="Quality" value={quality} onChange={setQuality}
            options={[["draft", "Draft (fast, smaller)"], ["high", "High (recommended)"], ["max", "Maximum (slow)"]]} />
          <Hint>
            MP4 (H.264 High, BT.709) with AAC 320 kbps / 48 kHz audio, loudness-normalised to {p.audio.normalize.target} LUFS
            {p.audio.normalize.enabled ? "" : " (off)"}. Encoder: {Object.entries(ed.health?.gpuEncoders || {}).filter(([, v]) => v).map(([k]) => k).join(", ") || "libx264 on CPU"}.
            Length {dur.toFixed(1)} s.
          </Hint>

          {job && (
            <div className="export-progress">
              <div className="row"><span>{job.message || job.status}</span><b>{Math.round((job.status === "done" ? 1 : job.progress) * 100)}%</b></div>
              <Progress value={job.status === "done" ? 1 : job.progress} />
              {running && <button onClick={() => api.cancelJob(job.id)}>Cancel</button>}
            </div>
          )}
          {error && <div className="error">{error}</div>}
          {res && (
            <div className="export-done" data-testid="export-done">
              <video src={res.url} poster={res.cover || undefined} controls playsInline />
              <div>
                <b>✓ Exported</b>
                <div className="small muted">{res.width}×{res.height} · {Math.round(res.fps)} fps · {fmtSize(res.size)} · {res.encoder}
                  {typeof res.loudness === "number" ? ` · loudness ${res.loudness.toFixed(1)} → ${p.audio.normalize.target} LUFS` : ""}</div>
                <div className="btn-row">
                  <a className="button primary" href={`${res.url}?download=1`} download data-testid="download">Download MP4</a>
                  {res.cover && <a className="button" href={`${res.cover}?download=1`} download>Cover JPG</a>}
                </div>
              </div>
            </div>
          )}
          {res?.qc && (
            <div className={`qc ${res.qc.status}`} data-testid="qc">
              <b>Final checks</b>
              <ul>{res.qc.checks.map((c: QcCheck) => (
                <li key={c.name} className={c.status}><span>{c.status === "ok" ? "✓" : c.status === "warn" ? "!" : "✕"}</span>
                  <b>{c.name}</b> {c.detail}</li>))}</ul>
            </div>
          )}
          {res?.caption && (
            <label className="field">
              <span className="lbl">Instagram caption (draft — edit before posting)</span>
              <textarea rows={6} defaultValue={res.caption} id="ig-caption" />
              <button onClick={() => navigator.clipboard?.writeText((document.getElementById("ig-caption") as HTMLTextAreaElement).value)}>Copy caption</button>
            </label>
          )}
          {files.length > 0 && (
            <details className="past-exports">
              <summary>Previous exports ({files.length})</summary>
              <ul>{files.map((f) => <li key={f.file}><a href={`${f.url}?download=1`} download>{f.file}</a> <span className="muted">{fmtSize(f.size)}</span></li>)}</ul>
            </details>
          )}
        </div>
        <footer>
          <button onClick={onClose} disabled={!!running}>Close</button>
          <button className="primary" onClick={start} disabled={!!running || (resolution === "4k" && !can4k)} data-testid="export-start">
            {running ? "Exporting…" : "Export"}
          </button>
        </footer>
      </div>
    </div>
  );
}
