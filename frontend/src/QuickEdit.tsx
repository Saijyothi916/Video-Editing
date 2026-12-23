// The home screen: ONE box and ONE START button. Type an instruction or paste your script (or both),
// attach your video / voice if you have them, press START. Style, language and format are worked out
// from what you typed (shown as chips; change them if you like). Text alone makes a text video.
import { useEffect, useRef, useState } from "react";
import { api, upload, waitJob } from "./api";
import { useRecorder } from "./editor/panels/AutoReelPanel";
import type { Catalog, Project } from "./types";

type Guess = { edit_style: string; language: string; format: string; is_script: boolean; label: string; instructions?: string; script_lines?: number };
const FORMATS: Record<string, string> = { "9:16": "Reel 1080×1920", "16:9": "YouTube 1920×1080", "1:1": "Square", "4:5": "Portrait 1080×1350" };
const LANGS: Record<string, string> = { auto: "Language: detect", en: "English", te: "Telugu (తెలుగు)" };

export default function QuickEdit({ catalog, health }: { catalog: Catalog; health?: any }) {
  const ai = health?.aiVisuals as { provider: string; note: string } | undefined;
  const [online, setOnline] = useState(true);
  const vid = health?.aiVideo as { provider: string; note: string; maxClips: number; seconds: number } | undefined;
  const [videoOn, setVideoOn] = useState(false);
  const styles = ((catalog as any).editStyles || {}) as Record<string, { label: string }>;
  const [text, setText] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [guess, setGuess] = useState<Guess | null>(null);
  const [over, setOver] = useState<{ style?: string; language?: string; format?: string }>({});
  const [showOpts, setShowOpts] = useState(false);
  const [progress, setProgress] = useState<{ f: number; msg: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hearing, setHearing] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const mic = useRecorder();

  useEffect(() => {
    const h = setTimeout(() => {
      fetch("/api/start/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) })
        .then((r) => r.json()).then(setGuess).catch(() => undefined);
    }, 300);
    return () => clearTimeout(h);
  }, [text]);

  const videos = files.filter((f) => f.type.startsWith("video/") || /\.(mp4|mov|m4v|mkv|webm|avi|3gp)$/i.test(f.name));
  const audios = files.filter((f) => !videos.includes(f));
  const style = over.style || guess?.edit_style || "educational";
  const language = over.language || guess?.language || "auto";
  const format = over.format || guess?.format || "9:16";
  const busy = !!progress;
  const ready = !!(files.length || (guess?.is_script && text.trim()));
  const mode = videos.length ? (audios.length ? "video + your voice" : "your video") : audios.length ? "your voice" : "a text video (no footage)";

  const speak = async () => {
    try {
      if (!mic.on) return await mic.start();
      const f = await mic.stop();
      setHearing(true);
      const fd = new FormData();
      fd.append("file", f);
      const r = await fetch("/api/voice-prompt", { method: "POST", body: fd });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail || r.statusText);
      if (j.text) setText((x) => (x.trim() ? `${x.trim()} ${j.text}` : j.text));
    } catch (e) { setError((e as Error).message); } finally { setHearing(false); }
  };

  const start = async () => {
    setError(null);
    try {
      setProgress({ f: 0, msg: "Starting" });
      const name = videos[0]?.name.replace(/\.[^.]+$/, "") || text.trim().split("\n")[0].slice(0, 40) || "My video";
      const p0 = await api.createProject(name, format);
      const ids: string[] = [];
      let k = 0;
      const send = async (f: File) => {
        const { asset } = await upload(p0.id, f, (fr) => setProgress({ f: 0.15 * (k + fr) / files.length, msg: `Uploading ${f.name} ${Math.round(fr * 100)}%` }));
        k += 1;
        return asset.id;
      };
      for (const f of videos) ids.push(await send(f));
      const voice = audios[0] ? await send(audios[0]) : undefined;
      setProgress({ f: 0.15, msg: videos.length ? "Analysing your video and audio" : "Building your video" });
      const { project } = await api.getProject(p0.id);
      const job = await api.ops(project, [{ op: "auto_reel", args: {
        videos: ids, audio: voice, prompt: text.trim() || undefined,
        edit_style: over.style || "auto", language: over.language || "auto", format: over.format || "auto",
        ai_visuals: online ? "auto" : "off", ai_video: videoOn ? "auto" : "off",
      } }], "START");
      const done = await waitJob(job.id, (j) => setProgress({ f: 0.15 + 0.83 * j.progress, msg: j.message || "Editing" }), 700);
      const res = done.result as { project: Project; log: string[] };
      await api.saveProject({ ...res.project, id: p0.id });
      setProgress({ f: 1, msg: "Done: opening your video" });
      location.hash = `#/p/${p0.id}`;
    } catch (e) {
      setError((e as Error).message);
      setProgress(null);
    }
  };

  return (
    <section className="quick-edit start-box" data-testid="quick-edit">
      <h1>What are we making today?</h1>
      <div className="sb-box">
        <textarea value={text} onChange={(e) => setText(e.target.value)} disabled={busy} data-testid="sb-text" rows={5}
          placeholder={"Type what you want, then your script under a line “Script:”. For example:\n\nEnergetic SQL reel, neon captions, Telugu\nScript:\n[card] SQL interview lo ee question adugutaru!\nఈ రోజు మనం GROUP BY నేర్చుకుందాం.\n[outro] Comment your answer!\n\nAttach your video and/or voice with ＋."} />
        {files.length > 0 && (
          <div className="sb-files">
            {files.map((f) => (
              <span key={f.name} className="chip">{videos.includes(f) ? "🎬" : "🎙"} {f.name}
                <button className="icon" disabled={busy} onClick={() => setFiles(files.filter((x) => x !== f))}>✕</button></span>
            ))}
          </div>
        )}
        <div className="sb-bar">
          <button className="sb-round" title="Attach video or voice" disabled={busy} onClick={() => fileRef.current?.click()} data-testid="sb-attach">＋</button>
          <input ref={fileRef} type="file" multiple accept="video/*,audio/*" hidden data-testid="sb-files"
            onChange={(e) => { setFiles([...files, ...Array.from(e.target.files || [])]); e.target.value = ""; }} />
          <span className="sb-hint">{hearing ? "Listening…" : mic.on ? `Recording ${mic.secs}s — press 🎤 again to stop` : `Makes ${mode}`}</span>
          <button className={`sb-round ${mic.on ? "rec on" : ""}`} title="Speak instead of typing" disabled={busy || hearing} onClick={speak} data-testid="sb-mic">🎤</button>
          <button className="primary sb-start" disabled={!ready || busy} onClick={start} data-testid="sb-start">
            {busy ? "Working…" : "▶ START"}</button>
        </div>
      </div>
      <div className="sb-chips">
        <span className="chip on">{styles[style]?.label || style}</span>
        <span className="chip">{LANGS[language] || language}</span>
        <span className="chip">{FORMATS[format] || format}</span>
        {guess?.instructions ? <span className="chip" title={guess.instructions}>📝 Instructions: “{guess.instructions.slice(0, 40)}{guess.instructions.length > 40 ? "…" : ""}”</span> : null}
        <span className="chip" data-testid="sb-script-chip">{guess?.is_script ? `📜 Script: ${guess.script_lines || 0} line(s) = exact words on screen` : "📜 Subtitles from your speech"}</span>
        {ai && ai.provider !== "off" && (
          <button className={`chip ${online ? "on" : ""}`} onClick={() => setOnline((x) => !x)} disabled={busy} title={ai.note}
            data-testid="sb-online">🌐 Online AI pictures: {online ? ({ gemini: "Gemini", openai: "OpenAI", pollinations: "free" } as Record<string, string>)[ai.provider] : "off"}</button>
        )}
        {vid && vid.provider !== "off" ? (
          <button className={`chip ${videoOn ? "on" : ""}`} onClick={() => setVideoOn((x) => !x)} disabled={busy} title={vid.note}
            data-testid="sb-video">🎬 AI video clips: {videoOn ? `${vid.provider === "veo" ? "Veo" : "Sora"}, up to ${vid.maxClips} × ${vid.seconds}s (paid)` : "off"}</button>
        ) : (
          <span className="chip" title={vid?.note || ""}>🎬 AI video clips: add a Gemini or OpenAI key</span>
        )}
        <button className="linkish" onClick={() => setShowOpts((x) => !x)} disabled={busy}>{showOpts ? "hide" : "change"}</button>
      </div>
      {showOpts && (
        <div className="qe-grid">
          <label className="field"><span className="lbl">Editing style</span>
            <select value={over.style || ""} onChange={(e) => setOver({ ...over, style: e.target.value || undefined })} data-testid="qe-style">
              <option value="">Auto ({styles[guess?.edit_style || "educational"]?.label})</option>
              {Object.entries(styles).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
            </select>
          </label>
          <label className="field"><span className="lbl">Language</span>
            <select value={over.language || ""} onChange={(e) => setOver({ ...over, language: e.target.value || undefined })} data-testid="qe-language">
              <option value="">Auto</option><option value="en">English</option><option value="te">Telugu (తెలుగు script)</option>
            </select>
          </label>
          <label className="field"><span className="lbl">Output format</span>
            <select value={over.format || ""} onChange={(e) => setOver({ ...over, format: e.target.value || undefined })} data-testid="qe-format">
              <option value="">Auto</option>
              {Object.entries(FORMATS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
        </div>
      )}
      {progress && (
        <div className="qe-progress" data-testid="qe-progress">
          <div className="bar"><i style={{ width: `${Math.round(progress.f * 100)}%` }} /></div>
          <span>{progress.msg}</span>
        </div>
      )}
      {error && <div className="error">{error}</div>}
      <p className="muted small">START cuts pauses, writes subtitles, picks animations that match your words, creates pictures online for
        the key sentences (when connected), adds music, sound effects, transitions and balanced sound, then opens the editor
        to check and export. Nothing is published.</p>
    </section>
  );
}
