// The one-click home screen: upload video (+ audio), pick a style, language and format, EDIT MY VIDEO.
// Creates the project, uploads, runs the Auto Reel pipeline on the server, saves, and opens the editor.
import { useState } from "react";
import { api, upload, waitJob } from "./api";
import type { Catalog, Project } from "./types";

const FORMATS: [string, string, string][] = [
  ["9:16", "Instagram Reel", "1080×1920"], ["shorts", "YouTube Shorts", "1080×1920"],
  ["16:9", "YouTube", "1920×1080"], ["1:1", "Square", "1080×1080"], ["4:5", "Portrait post", "1080×1350"],
];
const ASPECT = (f: string) => (f === "shorts" ? "9:16" : f);

export default function QuickEdit({ catalog }: { catalog: Catalog }) {
  const styles = Object.entries((catalog as any).editStyles || {}) as [string, { label: string }][];
  const [videos, setVideos] = useState<File[]>([]);
  const [audio, setAudio] = useState<File | null>(null);
  const [style, setStyle] = useState("educational");
  const [language, setLanguage] = useState("auto");
  const [format, setFormat] = useState("9:16");
  const [script, setScript] = useState("");
  const [showScript, setShowScript] = useState(false);
  const [progress, setProgress] = useState<{ f: number; msg: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const go = async () => {
    setError(null);
    try {
      setProgress({ f: 0, msg: "Creating the project" });
      const base = videos[0]?.name.replace(/\.[^.]+$/, "") || "My video";
      const p0 = await api.createProject(base, ASPECT(format));
      const n = videos.length + (audio ? 1 : 0);
      const ids: string[] = [];
      let k = 0;
      const send = async (f: File) => {
        const { asset } = await upload(p0.id, f, (fr) => setProgress({ f: 0.15 * (k + fr) / n, msg: `Uploading ${f.name} ${Math.round(fr * 100)}%` }));
        k += 1;
        return asset.id;
      };
      for (const f of videos) ids.push(await send(f));
      const aid = audio ? await send(audio) : undefined;
      setProgress({ f: 0.15, msg: "Analysing your video and audio" });
      const { project } = await api.getProject(p0.id);
      const job = await api.ops(project, [{ op: "auto_reel", args: {
        videos: ids, audio: aid, edit_style: style, language, format, script: script.trim() || undefined,
      } }], "Edit my video");
      const done = await waitJob(job.id, (j) => setProgress({ f: 0.15 + 0.83 * j.progress, msg: j.message || "Editing" }), 700);
      const res = done.result as { project: Project; log: string[] };
      await api.saveProject({ ...res.project, id: p0.id });
      setProgress({ f: 1, msg: "Done: opening the editor" });
      location.hash = `#/p/${p0.id}`;
    } catch (e) {
      setError((e as Error).message);
      setProgress(null);
    }
  };

  const busy = !!progress;
  return (
    <section className="quick-edit" data-testid="quick-edit">
      <h1>Edit my video</h1>
      <p className="muted">Upload your raw video (and your voice-over if you recorded it separately). The studio cuts pauses,
        writes the subtitles, adds animations that match what you say, music, transitions and balanced sound. You can
        change anything afterwards.</p>
      <div className="qe-grid">
        <label className="qe-drop">
          <b>1. Upload video</b>
          <span>{videos.length ? videos.map((f) => f.name).join(", ") : "One or more clips (they are joined in order)"}</span>
          <input type="file" accept="video/*" multiple disabled={busy} data-testid="qe-video"
            onChange={(e) => setVideos(Array.from(e.target.files || []))} />
        </label>
        <label className="qe-drop">
          <b>2. Upload audio <small>(optional)</small></b>
          <span>{audio ? audio.name : "A separate voice-over replaces the video's sound"}</span>
          <input type="file" accept="audio/*,video/*" disabled={busy} data-testid="qe-audio"
            onChange={(e) => setAudio(e.target.files?.[0] || null)} />
        </label>
        <label className="field"><span className="lbl">3. Editing style</span>
          <select value={style} onChange={(e) => setStyle(e.target.value)} disabled={busy} data-testid="qe-style">
            {styles.map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
          </select>
        </label>
        <label className="field"><span className="lbl">4. Language</span>
          <select value={language} onChange={(e) => setLanguage(e.target.value)} disabled={busy} data-testid="qe-language">
            <option value="auto">Detect automatically</option>
            <option value="en">English</option>
            <option value="te">Telugu (తెలుగు script subtitles)</option>
          </select>
        </label>
        <label className="field"><span className="lbl">5. Output format</span>
          <select value={format} onChange={(e) => setFormat(e.target.value)} disabled={busy} data-testid="qe-format">
            {FORMATS.map(([k, l, d]) => <option key={k} value={k}>{l} ({d})</option>)}
          </select>
        </label>
        <div className="field">
          <button className="linkish" onClick={() => setShowScript((x) => !x)} disabled={busy}>
            {showScript ? "▾" : "▸"} Script for exact subtitles (optional)</button>
          {showScript && <textarea rows={4} value={script} onChange={(e) => setScript(e.target.value)} disabled={busy}
            placeholder="Paste what you say, one caption line per line (Telugu or English)." />}
        </div>
      </div>
      <button className="primary big qe-go" disabled={!videos.length || busy} onClick={go} data-testid="qe-go">
        {busy ? "Editing…" : "✨ EDIT MY VIDEO"}</button>
      {progress && (
        <div className="qe-progress" data-testid="qe-progress">
          <div className="bar"><i style={{ width: `${Math.round(progress.f * 100)}%` }} /></div>
          <span>{progress.msg}</span>
        </div>
      )}
      {error && <div className="error">{error}</div>}
      <p className="muted small">Long videos take a few minutes (speech recognition and effects run on this computer).
        Nothing is published anywhere; the finished video is exported from the editor.</p>
    </section>
  );
}
