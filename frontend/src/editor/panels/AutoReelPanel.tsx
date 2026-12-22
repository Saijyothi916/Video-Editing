// Auto Reel: give a video (+ optional voice recording, script, instruction typed or spoken)
// → one button → 9:16 Reel with captions and animations that suit what you say.
import { useRef, useState } from "react";
import { upload } from "../../api";
import { useEditor } from "../../state/store";
import type { Asset } from "../../types";
import { Hint, Section, Segmented, Select, Toggle } from "../../ui/controls";

type Amount = "none" | "few" | "some" | "lots";

/** Record from the microphone; returns a File when stopped. */
export function useRecorder() {
  const rec = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const [on, setOn] = useState(false);
  const [secs, setSecs] = useState(0);
  const timer = useRef<number | undefined>(undefined);
  const start = async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error("This browser cannot use the microphone here. Open the app at http://localhost:8000 (or an https address).");
    }
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    const type = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"].find((t) => MediaRecorder.isTypeSupported?.(t)) || "";
    const r = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
    chunks.current = [];
    r.ondataavailable = (e) => e.data.size && chunks.current.push(e.data);
    r.start(250);
    rec.current = r;
    setOn(true);
    setSecs(0);
    const t0 = Date.now();
    timer.current = window.setInterval(() => setSecs(Math.round((Date.now() - t0) / 1000)), 500);
  };
  const stop = () => new Promise<File>((resolve) => {
    const r = rec.current!;
    r.onstop = () => {
      r.stream.getTracks().forEach((t) => t.stop());
      const mime = r.mimeType || "audio/webm";
      const ext = mime.includes("mp4") ? "m4a" : "webm";
      resolve(new File(chunks.current, `voice-${new Date().toISOString().slice(11, 19).replace(/:/g, "")}.${ext}`, { type: mime }));
    };
    r.stop();
    window.clearInterval(timer.current);
    setOn(false);
  });
  return { on, secs, start, stop };
}

export default function AutoReelPanel() {
  const ed = useEditor();
  const { project: p, assets } = ed;
  const videos = Object.values(assets).filter((a) => a.kind === "video" && !(a as any).voiceover && !(a as any).generated);
  const sounds = Object.values(assets).filter((a) => a.kind === "audio" || (a.kind === "video" && a.hasAudio && !(a as any).voiceover));
  const firstClip = p.tracks.main.clips[0]?.assetId;
  const [videoFile, setVideoFile] = useState<File | null>(null);
  const [videoId, setVideoId] = useState<string>(firstClip && !(assets[firstClip] as any)?.voiceover ? firstClip : videos[0]?.id || "");
  const [audioFile, setAudioFile] = useState<File | null>(null);
  const [audioId, setAudioId] = useState<string>("");
  const [script, setScript] = useState("");
  const [prompt, setPrompt] = useState("");
  const [style, setStyle] = useState("auto");
  const prev = (p as any).autoReel || {};
  const [editStyle, setEditStyle] = useState<string>(prev.style || "educational");
  const [format, setFormat] = useState<string>(prev.format || "9:16");
  const [language, setLanguage] = useState("auto");
  const [amount, setAmount] = useState<Amount | "auto">("auto");
  const [cut, setCut] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [log, setLog] = useState<string[]>([]);
  const voice = useRecorder();
  const speak = useRecorder();

  const send = async (f: File): Promise<Asset> => {
    setBusy(`Uploading ${f.name}…`);
    const { asset } = await upload(p.id, f, (fr) => setBusy(`Uploading ${f.name}… ${Math.round(fr * 100)}%`));
    await ed.refreshAssets();
    return asset;
  };

  const make = async () => {
    setLog([]);
    try {
      const vid = videoFile ? (await send(videoFile)).id : videoId;
      if (!vid) throw new Error("Choose your video first.");
      const aud = audioFile ? (await send(audioFile)).id : audioId || undefined;
      setBusy("Making your Reel…");
      const out = await ed.runOps([{ op: "auto_reel", args: {
        video: vid, audio: aud, script: script.trim() || undefined, prompt: prompt.trim() || undefined,
        style, language, amount, cut_pauses: cut, edit_style: editStyle, format,
      } }], "Auto Reel");
      setLog(out);
      setVideoFile(null);
      setAudioFile(null);
      ed.setTime(0);
      ed.toast("Your Reel is ready. Press Play to watch it, then Export.", "ok");
    } catch (e) {
      ed.toast((e as Error).message, "error");
    } finally {
      setBusy(null);
    }
  };

  const recordVoice = async () => {
    try {
      if (!voice.on) return await voice.start();
      const f = await voice.stop();
      setAudioFile(f);
      setAudioId("");
    } catch (e) { ed.toast((e as Error).message, "error"); }
  };

  const speakPrompt = async () => {
    try {
      if (!speak.on) return await speak.start();
      const f = await speak.stop();
      setBusy("Listening to your instruction…");
      const fd = new FormData();
      fd.append("file", f);
      const r = await fetch("/api/voice-prompt", { method: "POST", body: fd });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail || r.statusText);
      if (!j.text) throw new Error("I didn't hear anything. Try again a little closer to the microphone.");
      setPrompt((x) => (x.trim() ? `${x.trim()} ${j.text}` : j.text));
    } catch (e) { ed.toast((e as Error).message, "error"); } finally { setBusy(null); }
  };

  const ready = !!(videoFile || videoId);
  return (
    <div className="autoreel">
      <h3>✨ Auto Reel</h3>
      <Hint>Give your video (and, if you recorded it separately, your voice). One click adds captions, a natural
        look, clean voice and animations that suit what you say. Everything stays editable afterwards.</Hint>

      <Section title="1. Your video">
        <label className="field"><span className="lbl">Choose a video file</span>
          <input type="file" accept="video/*" data-testid="auto-video"
            onChange={(e) => { setVideoFile(e.target.files?.[0] || null); }} />
        </label>
        {!videoFile && videos.length > 0 && (
          <Select label="…or one already in this project" value={videoId} onChange={setVideoId}
            options={[["", "—"], ...videos.map((a) => [a.id, a.name] as [string, string])]} />
        )}
      </Section>

      <Section title="2. Your voice (optional)">
        <Hint>Only if the voice is a separate recording. It replaces the video's own sound; a short video loops to the length of your voice.</Hint>
        <label className="field"><span className="lbl">Voice / audio file</span>
          <input type="file" accept="audio/*,video/*" data-testid="auto-audio"
            onChange={(e) => { setAudioFile(e.target.files?.[0] || null); setAudioId(""); }} />
        </label>
        <div className="btn-row">
          <button className={voice.on ? "rec on" : "rec"} onClick={recordVoice} data-testid="auto-record">
            {voice.on ? `■ Stop (${voice.secs}s)` : "🎙 Record my voice now"}</button>
          {audioFile && <span className="chip">{audioFile.name} <button className="icon" onClick={() => setAudioFile(null)}>✕</button></span>}
        </div>
        {!audioFile && sounds.length > 0 && (
          <Select label="…or a recording already in this project" value={audioId} onChange={setAudioId}
            options={[["", "Use the video's own sound"], ...sounds.filter((a) => a.id !== videoId).map((a) => [a.id, a.name] as [string, string])]} />
        )}
      </Section>

      <Section title="3. Script and instruction (optional)">
        <label className="field"><span className="lbl">Script (exact caption text, Telugu or English)</span>
          <textarea className="mono-area" rows={4} value={script} onChange={(e) => setScript(e.target.value)} data-testid="auto-script"
            placeholder="Leave empty to caption exactly what you say. Paste your script for perfect spelling." />
        </label>
        <label className="field"><span className="lbl">What do you want? Type or speak it</span>
          <textarea rows={3} value={prompt} onChange={(e) => setPrompt(e.target.value)} data-testid="auto-prompt"
            placeholder="e.g. energetic, neon captions, blur my background, add background music quietly" />
        </label>
        <div className="btn-row">
          <button className={speak.on ? "rec on" : "rec"} onClick={speakPrompt} disabled={!!busy && !speak.on} data-testid="auto-speak">
            {speak.on ? `■ Stop (${speak.secs}s)` : "🎤 Speak instruction"}</button>
        </div>
        <Hint>Speak in English or Telugu; it is written down in English. Works at http://localhost:8000 (browsers allow the microphone only there or on https).</Hint>
      </Section>

      <Section title="4. Style">
        <Select label="Editing style" value={editStyle} onChange={setEditStyle}
          options={Object.entries((ed.catalog as any).editStyles || {}).map(([k, v]: [string, any]) => [k, v.label] as [string, string])} />
        <Select label="Output format" value={format} onChange={setFormat}
          options={[["9:16", "Reel / Shorts 1080×1920"], ["16:9", "YouTube 1920×1080"], ["1:1", "Square 1080×1080"], ["4:5", "Portrait 1080×1350"]]} />
        <Select label="Caption style" value={style} onChange={setStyle}
          options={[["auto", "Auto (from the editing style)"], ...Object.keys(ed.catalog.captionPresets).map((k) => [k, k] as [string, string])]} />
        <Segmented label="Language" value={language} onChange={setLanguage} options={[["auto", "Auto"], ["en", "English"], ["te", "Telugu"]]} />
        <Segmented label="Animations" value={amount} onChange={(v) => setAmount(v as Amount)}
          options={[["auto", "Style"], ["none", "None"], ["few", "Few"], ["some", "Some"], ["lots", "Lots"]]} />
        <Toggle label="Cut long pauses" value={cut} onChange={setCut} />
        <Hint>Animations are picked from your words: steps (“first… second…”) → checklist, numbers (“10K”, “50 percent”) →
          counting graph, JOINs → animated SQL tables, campaign / ad set / objective / location / CTR / ROAS / CPC → marketing cards, “don't / mistake” → stamp, “follow” → Follow button, “comment” → comment box, key words → big word behind you or a punch-in.</Hint>
      </Section>

      <button className="primary wide" disabled={!ready || !!busy} onClick={make} data-testid="auto-make">
        {busy || "✨ Make my Reel"}</button>
      <Applied editStyle={editStyle} />
      {log.length > 0 && (
        <div className="bake ok" data-testid="auto-log">
          {log.slice(-6).map((l, i) => <div key={i}>{l}</div>)}
          <Hint>Change anything in the other tabs. Click an animation on the FX track to edit its text, or press Delete to remove it.</Hint>
        </div>
      )}
    </div>
  );
}

/** What the Auto Reel added, with per-animation "try another" and "choose again from here". */
function Applied({ editStyle }: { editStyle: string }) {
  const ed = useEditor();
  const items = ed.project.tracks.fx.items.filter((x) => x.auto === "auto_reel").sort((a, b) => a.start - b.start);
  const label = (fx: string) => ed.catalog.fx.find((e) => e.fx === fx)?.label || fx;
  const [busy, setBusy] = useState(false);
  if (!items.length && !ed.project.captions.enabled) return null;
  const again = async (start?: number, end?: number) => {
    setBusy(true);
    try {
      const out = await ed.runOps([{ op: "replan_animations", args: { edit_style: editStyle, amount: "some", start, end } }], "Animations again");
      ed.toast(out.slice(-1).join(" "), "ok");
    } catch (e) { ed.toast((e as Error).message, "error"); } finally { setBusy(false); }
  };
  return (
    <Section title={`Applied animations (${items.length})`}>
      <div className="applied" data-testid="applied">
        {items.map((x) => (
          <div className="ar" key={x.id}>
            <button className="tc mono" onClick={() => { ed.setTime(x.start + 0.3); ed.select({ kind: "fx", id: x.id }); }}>
              {x.start.toFixed(1)}s</button>
            <span>{label(x.fx)}{x.text ? ` · ${x.text.split("|")[0].slice(0, 18)}` : ""}</span>
            {(x.alts || []).length > 0 && <button className="icon" title="Try another animation here" onClick={() => ed.update((pp) => {
              const it = pp.tracks.fx.items.find((y) => y.id === x.id)!;
              const [next, ...rest] = it.alts || [];
              if (!next) return;
              it.alts = [...rest, { fx: it.fx, text: it.text, opts: it.opts }];
              it.fx = next.fx; it.text = next.text || ""; it.opts = next.opts || {};
            })}>↻</button>}
            <button className="icon" title="Remove" onClick={() => ed.update((pp) => {
              pp.tracks.fx.items = pp.tracks.fx.items.filter((y) => y.id !== x.id);
            })}>✕</button>
          </div>
        ))}
      </div>
      <div className="btn-row">
        <button disabled={busy} onClick={() => again()} data-testid="replan">↻ Choose all animations again</button>
        <button disabled={busy} onClick={() => again(Math.max(0, ed.time - 0.5), ed.time + 12)}>↻ Only the next 12 s</button>
      </div>
      <Hint>Captions, cuts and sound stay as they are. Edit a caption word in the Captions tab; click an animation to change its text.</Hint>
    </Section>
  );
}
