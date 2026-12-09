import { useState } from "react";
import { layout, totalDuration } from "../../state/layout";
import { newId, useEditor } from "../../state/store";
import type { Effect, Sticker, TextItem } from "../../types";
import { Hint, Section, Select, Slider } from "../../ui/controls";
import { StickerGlyph } from "../stickers";

const TEXT_TEMPLATES: { label: string; desc: string; item: Partial<TextItem> }[] = [
  { label: "Title", desc: "Big animated headline", item: { type: "title", text: "YOUR TITLE", y: 0.22, size: 96, animIn: "pop", bg: "none" } },
  { label: "Lower third", desc: "Name + role bar", item: { type: "lowerThird", text: "Your Name", subtext: "Creator", x: 0.3, y: 0.8, size: 64, animIn: "slide", direction: "left", duration: 4 } },
  { label: "Pop-up", desc: "Short emphasis bubble", item: { type: "popup", text: "WOW!", y: 0.35, size: 80, animIn: "pop", emphasis: "pulse", duration: 1.8 } },
  { label: "Callout", desc: "Speech-bubble note", item: { type: "callout", text: "Pro tip!", x: 0.3, y: 0.45, size: 60, animIn: "bounce" } },
  { label: "Keyword above head", desc: "Follows the speaker's face", item: { type: "keyword", text: "KEY POINT", anchor: "face", y: 0.2, size: 72, animIn: "pop", emphasis: "float", duration: 2 } },
  { label: "Intro card", desc: "Full-screen opener", item: { type: "intro", text: "MY CHANNEL", subtext: "Episode 1", start: 0, size: 100, animIn: "pop", duration: 2.2 } },
  { label: "Outro card", desc: "Follow / subscribe end card", item: { type: "outro", text: "FOLLOW FOR MORE", subtext: "@yourhandle", size: 88, animIn: "fade", duration: 2.5 } },
  { label: "Plain text", desc: "Simple text", item: { type: "plain", text: "Text", y: 0.5, size: 64, animIn: "fade", outline: 3 } },
];

export function TextPanel() {
  const { project: p, update, time, select, catalog } = useEditor();
  const add = (tpl: Partial<TextItem>) => {
    const id = newId("t_");
    const dur = totalDuration(p);
    update((pp) => {
      const it = { ...structuredClone(catalog.defaults.text), ...tpl, id } as TextItem;
      if (tpl.type === "outro") it.start = Math.max(0, dur - (tpl.duration || 2.5));
      else if (tpl.type !== "intro") it.start = time;
      pp.tracks.text.items.push(it);
    });
    select({ kind: "text", id });
  };
  return (
    <div>
      <h3>Text & titles</h3>
      <Hint>Added at the playhead. Drag on the preview to move; edit everything in the right panel.</Hint>
      <div className="tpl-grid">
        {TEXT_TEMPLATES.map((t) => (
          <button key={t.label} className="tpl" onClick={() => add(t.item)} data-testid={`add-text-${t.item.type}`}>
            <b>{t.label}</b><small>{t.desc}</small>
          </button>
        ))}
      </div>
    </div>
  );
}

export function StickersPanel() {
  const { update, time, select, catalog } = useEditor();
  const [anim, setAnim] = useState("pop");
  const [color, setColor] = useState("#FFD400");
  const add = (shape: string) => {
    const id = newId("s_");
    update((pp) => {
      pp.tracks.stickers.items.push({ ...structuredClone(catalog.defaults.stickers), id, shape, start: time, anim, color } as Sticker);
    });
    select({ kind: "stickers", id });
  };
  return (
    <div>
      <h3>Stickers & pointers</h3>
      <Select label="Animation" value={anim} onChange={setAnim}
        options={[["pop", "Pop"], ["bounce", "Bounce"], ["slide", "Slide in"], ["fade", "Fade"], ["pulse", "Pulse"], ["spin", "Spin"], ["point", "Point (nudge)"]]} />
      <label className="field color"><span className="lbl">Colour</span><input type="color" value={color} onChange={(e) => setColor(e.target.value)} /></label>
      <div className="sticker-grid">
        {Object.entries(catalog.stickers).map(([k, label]) => (
          <button key={k} onClick={() => add(k)} title={label}>
            <StickerGlyph shape={k} size={40} color={color} outline="#000" />
            <small>{label}</small>
          </button>
        ))}
      </div>
    </div>
  );
}

const EFFECTS: [Effect["type"], string, string, Partial<Effect>][] = [
  ["punchIn", "Punch-in zoom", "Instant zoom for emphasis", { amount: 1.2, duration: 1.2 }],
  ["zoomIn", "Slow zoom in", "Smooth push-in", { amount: 1.25, duration: 3 }],
  ["zoomOut", "Slow zoom out", "Smooth pull-out", { amount: 1.25, duration: 3 }],
  ["shake", "Camera shake", "Short impact shake", { amount: 1.2, duration: 0.5 }],
  ["flash", "Flash", "White flash", { duration: 0.35 }],
];

export function EffectsPanel() {
  const ed = useEditor();
  const { project: p, update, time, select, catalog } = ed;
  const [tType, setTType] = useState("fade");
  const [tDur, setTDur] = useState(0.4);
  const add = (type: string, patch: Partial<Effect>) => {
    const id = newId("e_");
    update((pp) => {
      pp.tracks.effects.items.push({ ...structuredClone(catalog.defaults.effects), ...patch, id, type, start: time } as Effect);
    });
    select({ kind: "effects", id });
  };
  const cuts = Math.max(0, p.tracks.main.clips.length - 1);
  return (
    <div>
      <h3>Effects & transitions</h3>
      <Section title="Motion effects (at playhead)">
        <div className="tpl-grid">
          {EFFECTS.map(([k, l, d, patch]) => (
            <button key={k} className="tpl" onClick={() => add(k, patch)}><b>{l}</b><small>{d}</small></button>
          ))}
        </div>
        <Hint>Zoom effects centre on the point set in the right panel (default: face height).</Hint>
      </Section>
      <Section title={`Transitions (${cuts} cut${cuts === 1 ? "" : "s"})`}>
        <Select label="Type" value={tType} onChange={setTType} options={Object.entries(catalog.transitions) as [string, string][]} />
        <Slider label="Duration" value={tDur} min={0.1} max={1.5} step={0.05} onChange={setTDur} fmt={(v) => `${v.toFixed(2)}s`} />
        <div className="btn-col">
          <button className="primary" disabled={!cuts} onClick={() => update((pp) => {
            pp.tracks.main.clips.forEach((c, i) => { if (i > 0) c.transition = { type: tType, duration: tDur }; });
          })}>Apply to all cuts</button>
          <button disabled={!cuts} onClick={() => ed.runOps([{ op: "add_transitions", args: { type: tType, duration: tDur } }], "Smart transitions")}>
            Smart: {tType} between scenes, quick dissolve on jump cuts
          </button>
          <button disabled={!cuts} onClick={() => update((pp) => { pp.tracks.main.clips.forEach((c) => { c.transition = null; }); })}>Remove all transitions</button>
        </div>
        <Hint>Transitions overlap the two clips (the video gets shorter by the transition length). To set one cut, select the clip after it.</Hint>
      </Section>
      <Section title="Video fade in / out">
        <Slider label="Fade in" value={p.settings.fadeIn} min={0} max={3} step={0.1} onChange={(v) => update((pp) => { pp.settings.fadeIn = v; }, "fi")} fmt={(v) => `${v.toFixed(1)}s`} />
        <Slider label="Fade out" value={p.settings.fadeOut} min={0} max={3} step={0.1} onChange={(v) => update((pp) => { pp.settings.fadeOut = v; }, "fo")} fmt={(v) => `${v.toFixed(1)}s`} />
      </Section>
      <Section title="Speed (all clips)" open={false}>
        <div className="btn-row">
          {[0.5, 0.75, 1, 1.25, 1.5, 2].map((s) => (
            <button key={s} onClick={() => update((pp) => { pp.tracks.main.clips.forEach((c) => { c.speed = s; }); })}
              className={layout(p).every((pl) => pl.clip.speed === s) ? "on" : ""}>{s}×</button>
          ))}
        </div>
        <Hint>Audio pitch is preserved (atempo). Per-clip speed is in the right panel.</Hint>
      </Section>
    </div>
  );
}
