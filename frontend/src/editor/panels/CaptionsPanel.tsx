import { useMemo, useState } from "react";
import { fmtTime, layout, mapWords } from "../../state/layout";
import { useEditor } from "../../state/store";
import type { CaptionStyle } from "../../types";
import { Color, Hint, Section, Segmented, Select, Slider, Toggle } from "../../ui/controls";

export const ANIMS: [string, string][] = [["pop", "Pop"], ["bounce", "Bounce"], ["zoom", "Zoom in (lands big)"], ["drop", "Drop from above"],
  ["rotate", "Tilted pop"], ["shake", "Shake on the word"], ["blur", "Blur into focus"], ["slide", "Slide up"], ["fade", "Fade"],
  ["word", "Word by word"], ["karaoke", "Karaoke fill"], ["typewriter", "Typewriter"], ["phrase", "Whole phrase fade"], ["none", "None"]];

export default function CaptionsPanel() {
  const ed = useEditor();
  const { project: p, update, catalog } = ed;
  const caps = p.captions;
  const st = caps.style;
  const [lang, setLang] = useState(caps.language || "auto");
  const [model, setModel] = useState(caps.model || ed.health?.whisperModel || "small");
  const [busy, setBusy] = useState(false);
  const setStyle = (patch: Partial<CaptionStyle>, key?: string) => update((pp) => { Object.assign(pp.captions.style, patch); }, key);

  const generate = async () => {
    setBusy(true);
    try {
      const log = await ed.runOps([{ op: "add_captions", args: { language: lang, style: st.preset, model, highlight: true } }], "Auto captions");
      ed.toast(log.join(" ") || "Captions added", "ok");
    } catch (e) {
      ed.toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <h3>Captions</h3>
      <Section title="Auto-generate from speech">
        <Segmented label="Language" value={lang} onChange={setLang} options={[["auto", "Auto"], ["en", "English"], ["te", "Telugu"]]} />
        <Select label="Speech model" value={model} onChange={setModel}
          options={catalog.whisperModels.map((m) => [m, m === "large-v3" ? "large-v3 (best, slow)" : m === "medium" ? "medium (good for Telugu)" : m] as [string, string])} />
        {lang === "te" && ["tiny", "base", "small"].includes(model) && <Hint>Telugu accuracy is much better with “medium” or “large-v3”.</Hint>}
        <button className="primary wide" onClick={generate} disabled={busy || !p.tracks.main.clips.length} data-testid="gen-captions">
          {busy ? "Transcribing…" : caps.words.length ? "Re-transcribe" : "Generate captions"}
        </button>
        <Hint>Runs Whisper locally with word timestamps. The first run downloads the model. Your manual corrections are replaced if you re-transcribe.</Hint>
        <Toggle label="Show captions" value={caps.enabled} onChange={(v) => update((pp) => { pp.captions.enabled = v; })} />
      </Section>

      <Section title="Style">
        <div className="preset-grid">
          {Object.entries(catalog.captionPresets).map(([k, ps]) => (
            <button key={k} className={`cap-preset ${st.preset === k ? "on" : ""}`} onClick={() => update((pp) => {
              pp.captions.style = { ...pp.captions.style, mode: "words", fillOpacity: null, glow: false, pillText: null,
                ...structuredClone(ps), preset: k } as unknown as CaptionStyle;
            })}>
              <span style={{
                fontFamily: `"${ps.font}"`, fontWeight: ps.bold ? 700 : 400, color: ps.color,
                textTransform: ps.uppercase ? "uppercase" : "none",
                textShadow: ps.outline ? `0 0 3px ${ps.outlineColor}, 0 0 2px ${ps.outlineColor}` : undefined,
                background: ps.bg === "box" ? ps.bgColor : undefined, padding: "0 4px",
              }}>
                Hey <i style={{ color: ps.hlColor, fontStyle: "normal" }}>you</i>
              </span>
              <small>{k}</small>
            </button>
          ))}
        </div>
        <Select label="Animation" value={st.animation} onChange={(v) => setStyle({ animation: v })} options={ANIMS} />
        <Select label="Font" value={st.font} onChange={(v) => setStyle({ font: v })} options={catalog.fonts} />
        <Slider label="Size" value={st.size} min={30} max={160} onChange={(v) => setStyle({ size: v }, "cap-size")} />
        <Slider label="Position" value={st.position} min={0.1} max={0.92} step={0.01} onChange={(v) => setStyle({ position: v }, "cap-pos")} fmt={(v) => `${Math.round(v * 100)}%`} />
        <Slider label="Words per line" value={st.maxWords} min={1} max={8} onChange={(v) => setStyle({ maxWords: v }, "cap-mw")} />
        <Toggle label="UPPERCASE" value={st.uppercase} onChange={(v) => setStyle({ uppercase: v })} />
        <Toggle label="Bold" value={st.bold} onChange={(v) => setStyle({ bold: v })} />
        <Color label="Text" value={st.color} onChange={(v) => setStyle({ color: v }, "cap-c")} />
        <Color label="Keywords" value={st.hlColor} onChange={(v) => setStyle({ hlColor: v }, "cap-hl")} />
        <Toggle label="Highlight spoken word" value={st.highlightActive} onChange={(v) => setStyle({ highlightActive: v })} />
        {st.highlightActive && <Color label="Spoken word" value={st.activeColor} onChange={(v) => setStyle({ activeColor: v }, "cap-ac")} />}
        {st.highlightActive && <Slider label="Spoken word scale" value={st.hlScale} min={1} max={1.4} step={0.01} onChange={(v) => setStyle({ hlScale: v }, "cap-hs")} />}
        <Slider label="Outline" value={st.outline} min={0} max={14} onChange={(v) => setStyle({ outline: v }, "cap-o")} />
        <Color label="Outline colour" value={st.outlineColor} onChange={(v) => setStyle({ outlineColor: v }, "cap-oc")} />
        <Slider label="Shadow" value={st.shadow} min={0} max={10} onChange={(v) => setStyle({ shadow: v }, "cap-sh")} />
        <Segmented label="Background" value={st.bg} onChange={(v) => setStyle({ bg: v })} options={[["none", "None"], ["box", "Box"], ["pill", "Word pill"]]} />
        {st.bg === "pill" && <Color label="Text on the box" value={(st as any).pillText || st.color} onChange={(v) => setStyle({ pillText: v } as any, "cap-pt")} />}
        <Toggle label="Hollow text (spoken word filled)" value={(st as any).fillOpacity === 0} onChange={(v) => setStyle({ fillOpacity: v ? 0 : null } as any)} />
        <Toggle label="Glow" value={!!(st as any).glow} onChange={(v) => setStyle({ glow: v } as any)} />
        {st.bg !== "none" && <Color label="Background colour" value={st.bgColor} onChange={(v) => setStyle({ bgColor: v }, "cap-bg")} />}
        {st.bg === "box" && <Slider label="Background opacity" value={st.bgOpacity} min={0} max={1} step={0.05} onChange={(v) => setStyle({ bgOpacity: v }, "cap-bgo")} />}
      </Section>

      <Section title="Keywords">
        <div className="btn-col">
          <button onClick={() => ed.runOps([{ op: "highlight_keywords", args: {} }], "Highlight keywords")} disabled={!caps.words.length}>Auto-highlight important words</button>
          <button onClick={() => ed.runOps([{ op: "keywords_above_head", args: {} }], "Keywords above head")} disabled={!caps.words.length}>Float key phrases above my head</button>
          <button onClick={() => ed.runOps([{ op: "zoom_on_keywords", args: {} }], "Zoom on keywords")} disabled={!caps.words.length}>Punch-in zoom on emphasis</button>
        </div>
        <Hint>Keywords are scored by meaning (stop-words removed, rarity, numbers) and by vocal emphasis (loudness vs. neighbours). Click ★ in the transcript to change them by hand.</Hint>
      </Section>

      <Section title={`Transcript (${caps.words.length} words)`}>
        <TranscriptEditor />
      </Section>
    </div>
  );
}

function TranscriptEditor() {
  const { project: p, update, setTime, time } = useEditor();
  const placed = useMemo(() => layout(p), [p]);
  const tl = useMemo(() => new Map(mapWords(p, placed).map((w) => [w.id, w])), [p, placed]);
  const [filter, setFilter] = useState("");
  const words = p.captions.words;
  if (!words.length) return <Hint>No transcript yet. Generate captions above.</Hint>;
  const edit = (id: string, patch: object, key?: string) => update((pp) => {
    const w = pp.captions.words.find((x) => x.id === id);
    if (w) Object.assign(w, patch);
  }, key);
  const shown = words.filter((w) => !filter || w.text.toLowerCase().includes(filter.toLowerCase()));
  return (
    <div className="transcript">
      <input className="search" placeholder="Find word…" value={filter} onChange={(e) => setFilter(e.target.value)} />
      <Hint>Edit text to fix mistakes. Greyed words were cut from the timeline. Low-confidence words are underlined.</Hint>
      <div className="words" data-testid="transcript">
        {shown.map((w) => {
          const t = tl.get(w.id);
          const active = t && time >= t.start && time < t.end;
          return (
            <span key={w.id} className={`tw ${w.hl ? "hl" : ""} ${t ? "" : "cut"} ${active ? "active" : ""} ${w.conf < 0.5 ? "lowconf" : ""}`}>
              <input value={w.text} size={Math.max(2, w.text.length)} onChange={(e) => edit(w.id, { text: e.target.value }, `w-${w.id}`)}
                onFocus={() => t && setTime(t.start + 0.01)} title={`${fmtTime(w.start, true)} – ${fmtTime(w.end, true)} (source)`} />
              <button title={w.hl ? "Remove highlight" : "Highlight"} onClick={() => edit(w.id, { hl: !w.hl })}>★</button>
              <button title="Delete word" onClick={() => update((pp) => { pp.captions.words = pp.captions.words.filter((x) => x.id !== w.id); })}>×</button>
            </span>
          );
        })}
      </div>
    </div>
  );
}
