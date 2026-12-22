import { useState } from "react";
import { api } from "../api";
import { clipDuration } from "../state/layout";
import { findSelected, useEditor } from "../state/store";
import type { AudioClip, Clip, Effect, FxItem, Project, Sticker, TextItem } from "../types";
import { Color, Hint, Num, Section, Segmented, Select, Slider, Text, Toggle } from "../ui/controls";

const pct = (v: number) => `${Math.round(v * 100)}%`;

export default function Inspector() {
  const { project: p, selection } = useEditor();
  const item = findSelected(p, selection);
  if (!selection || !item) return <ProjectProps />;
  return (
    <div className="inspector" key={selection.id}>
      {(selection.kind === "main" || selection.kind === "overlay") && <ClipProps clip={item} kind={selection.kind} />}
      {selection.kind === "audio" && <AudioClipProps c={item} />}
      {selection.kind === "text" && <TextProps it={item} />}
      {selection.kind === "stickers" && <StickerProps s={item} />}
      {selection.kind === "effects" && <EffectProps e={item} />}
      {selection.kind === "fx" && <FxProps x={item} />}
    </div>
  );
}

/** Edit the selected item; `key` groups slider drags into one undo step. */
function useItemUpdate<T>(kind: keyof Project["tracks"], id: string) {
  const { update } = useEditor();
  return (fn: (x: T) => void, key?: string) => update((pp) => {
    const tr = pp.tracks[kind] as any;
    const x = (tr.clips || tr.items).find((q: any) => q.id === id);
    if (x) fn(x);
  }, key ? `${id}-${key}` : undefined);
}

function ProjectProps() {
  const { project: p, update, health } = useEditor();
  return (
    <div className="inspector">
      <h3>Project</h3>
      <Section title="Canvas">
        <div className="kv"><span>Size</span><b>{p.settings.width}×{p.settings.height} ({p.settings.aspect})</b></div>
        <Segmented label="Frame rate" value={String(p.settings.fps)} onChange={(v) => update((pp) => { pp.settings.fps = +v; })}
          options={[["30", "30 fps"], ["60", "60 fps"]]} />
        <Segmented label="Empty space in ‘fit’ clips" value={p.settings.bg.mode} onChange={(v) => update((pp) => { pp.settings.bg.mode = v; })}
          options={[["blur", "Blurred video"], ["color", "Colour"]]} />
        {p.settings.bg.mode === "color" && <Color label="Colour" value={p.settings.bg.color} onChange={(v) => update((pp) => { pp.settings.bg.color = v; }, "bgc")} />}
      </Section>
      <Section title="Shortcuts" open={false}>
        <ul className="shortcuts">
          <li><kbd>Space</kbd> play / pause</li><li><kbd>S</kbd> split at playhead</li>
          <li><kbd>Del</kbd> delete selected</li><li><kbd>Ctrl</kbd>+<kbd>D</kbd> duplicate</li>
          <li><kbd>Ctrl</kbd>+<kbd>Z</kbd> / <kbd>Shift</kbd> redo</li><li><kbd>←</kbd><kbd>→</kbd> frame step (Shift: 1 s)</li>
          <li><kbd>Ctrl</kbd>+wheel timeline zoom</li>
        </ul>
      </Section>
      {health && (
        <Section title="Engine" open={false}>
          <div className="kv"><span>Encoder</span><b>{Object.entries(health.gpuEncoders).filter(([, v]) => v).map(([k]) => k).join(", ") || "libx264 (CPU)"}</b></div>
          <div className="kv"><span>Speech model</span><b>Whisper {health.whisperModel}</b></div>
          <div className="kv"><span>AI noise model</span><b>{health.rnnoise ? "RNNoise installed" : "not installed"}</b></div>
          <div className="kv"><span>Assistant</span><b>{health.claude ? "Claude + local" : "Local planner"}</b></div>
        </Section>
      )}
      <Hint>Select a clip, text or sticker on the timeline to edit it.</Hint>
    </div>
  );
}

// ------------------------------------------------------------------ video clips

function ClipProps({ clip: c, kind }: { clip: Clip; kind: "main" | "overlay" }) {
  const ed = useEditor();
  const { assets, catalog } = ed;
  const set = useItemUpdate<Clip>(kind, c.id);
  const a = assets[c.assetId];
  const [analyzing, setAnalyzing] = useState(false);
  const d = ed.derived[c.id];
  const isMain = kind === "main";
  const index = ed.project.tracks.main.clips.findIndex((x) => x.id === c.id);
  const images = Object.values(assets).filter((x) => x.kind === "image" && x.status === "ready");

  const analyze = async () => {
    setAnalyzing(true);
    try {
      const j = await ed.track(api.analyze(ed.project.id, c.assetId));
      const r = j.result || {};
      await ed.refreshAssets();
      set((x) => {
        if (r.color?.auto) x.color.auto = r.color.auto;
        if (typeof r.tilt?.angle === "number") x.enhance.tilt = r.tilt.angle;
      });
      ed.toast(`Analysed: ${r.tilt?.angle ? `tilt ${(+r.tilt.angle).toFixed(1)}°` : "level"}${r.faces?.median ? ", face tracked" : ""}`, "ok");
    } catch (e) {
      ed.toast((e as Error).message, "error");
    } finally {
      setAnalyzing(false);
    }
  };

  return (
    <>
      <h3>{isMain ? "Video clip" : "Overlay clip"}</h3>
      <div className="muted small ellipsis">{a?.name}</div>
      <Section title="Timing">
        {!isMain && <Num label="Start" value={c.start || 0} min={0} step={0.05} suffix="s" onChange={(v) => set((x) => { x.start = v; })} />}
        <Num label="In (source)" value={c.in} min={0} max={c.out - 0.05} step={0.05} suffix="s" onChange={(v) => set((x) => { x.in = v; })} />
        <Num label="Out (source)" value={c.out} min={c.in + 0.05} max={a?.kind === "image" ? 3600 : a?.duration} step={0.05} suffix="s" onChange={(v) => set((x) => { x.out = v; })} />
        <Slider label="Speed" value={c.speed} min={0.25} max={4} step={0.05} onChange={(v) => set((x) => { x.speed = v; }, "speed")} fmt={(v) => `${v.toFixed(2)}×`} />
        <div className="kv"><span>Length on timeline</span><b>{clipDuration(c).toFixed(2)} s</b></div>
        {a?.hasAudio && <>
          <Slider label="Volume" value={c.volume} min={0} max={2} step={0.05} onChange={(v) => set((x) => { x.volume = v; }, "vol")} fmt={pct} />
          <Toggle label="Mute clip" value={c.muted} onChange={(v) => set((x) => { x.muted = v; })} />
        </>}
      </Section>

      {isMain && index > 0 && (
        <Section title="Transition into this clip">
          <Select label="Type" value={c.transition?.type || "none"} onChange={(v) => set((x) => { x.transition = v === "none" ? null : { type: v, duration: x.transition?.duration || 0.4 }; })}
            options={[["none", "Cut (none)"], ...Object.entries(catalog.transitions)] as [string, string][]} />
          {c.transition && <Slider label="Duration" value={c.transition.duration} min={0.1} max={1.5} step={0.05}
            onChange={(v) => set((x) => { if (x.transition) x.transition.duration = v; }, "td")} fmt={(v) => `${v.toFixed(2)}s`} />}
        </Section>
      )}

      <Section title="Transform">
        <Segmented label="Fit" value={c.transform.fit} onChange={(v) => set((x) => { x.transform.fit = v; })}
          options={[["fill", "Fill"], ["fit", "Fit"], ["custom", "Custom"], ["panel", "Top panel"]]} />
        {c.transform.fit === "panel" && <Slider label="Panel height" value={c.transform.panel?.h ?? 0.4} min={0.25} max={0.7} step={0.01}
          onChange={(v) => set((x) => { x.transform.panel = { y: x.transform.panel?.y ?? 0, h: v }; }, "ph")} fmt={pct} />}
        {c.transform.fit === "custom" && <>
          <Slider label="Scale" value={c.transform.scale} min={0.1} max={3} step={0.01} onChange={(v) => set((x) => { x.transform.scale = v; }, "sc")} fmt={pct} />
          <Slider label="X" value={c.transform.x} min={-0.6} max={0.6} step={0.005} onChange={(v) => set((x) => { x.transform.x = v; }, "x")} fmt={pct} />
          <Slider label="Y" value={c.transform.y} min={-0.6} max={0.6} step={0.005} onChange={(v) => set((x) => { x.transform.y = v; }, "y")} fmt={pct} />
        </>}
        <Slider label="Rotate" value={c.transform.rotation} min={-180} max={180} step={0.5} onChange={(v) => set((x) => { x.transform.rotation = v; }, "rot")} fmt={(v) => `${v}°`} />
        <div className="btn-row">
          <button onClick={() => set((x) => { x.transform.rotation = ((x.transform.rotation + 90 + 180) % 360) - 180; })}>⟳ 90°</button>
          <button onClick={() => set((x) => { x.transform.flipH = !x.transform.flipH; })}>⇋ Flip</button>
        </div>
        <Slider label="Crop left" value={c.transform.crop.l} min={0} max={0.45} step={0.005} onChange={(v) => set((x) => { x.transform.crop.l = v; }, "cl")} fmt={pct} />
        <Slider label="Crop right" value={c.transform.crop.r} min={0} max={0.45} step={0.005} onChange={(v) => set((x) => { x.transform.crop.r = v; }, "cr")} fmt={pct} />
        <Slider label="Crop top" value={c.transform.crop.t} min={0} max={0.45} step={0.005} onChange={(v) => set((x) => { x.transform.crop.t = v; }, "ct")} fmt={pct} />
        <Slider label="Crop bottom" value={c.transform.crop.b} min={0} max={0.45} step={0.005} onChange={(v) => set((x) => { x.transform.crop.b = v; }, "cb")} fmt={pct} />
      </Section>

      <Section title="Posture & framing">
        <button className="wide" onClick={analyze} disabled={analyzing || a?.kind !== "video"}>{analyzing ? "Analysing…" : "Analyse clip (tilt, face, colour)"}</button>
        <Slider label="Straighten" value={c.enhance.tilt} min={-15} max={15} step={0.1} onChange={(v) => set((x) => { x.enhance.tilt = v; }, "tilt")} fmt={(v) => `${v.toFixed(1)}°`} />
        {(c.transform.fit === "fill" || c.transform.fit === "panel") && <>
          <Slider label="Reframe zoom" value={c.enhance.reframe?.zoom || 1} min={1} max={2} step={0.01}
            onChange={(v) => set((x) => { x.enhance.reframe = { cx: x.enhance.reframe?.cx ?? 0.5, cy: x.enhance.reframe?.cy ?? 0.5, zoom: v }; }, "rz")} fmt={(v) => `${v.toFixed(2)}×`} />
          <Slider label="Subject X" value={c.enhance.reframe?.cx ?? 0.5} min={0} max={1} step={0.005}
            onChange={(v) => set((x) => { x.enhance.reframe = { cx: v, cy: x.enhance.reframe?.cy ?? 0.5, zoom: x.enhance.reframe?.zoom ?? 1 }; }, "rx")} fmt={pct} />
          <Slider label="Subject Y" value={c.enhance.reframe?.cy ?? 0.5} min={0} max={1} step={0.005}
            onChange={(v) => set((x) => { x.enhance.reframe = { cx: x.enhance.reframe?.cx ?? 0.5, cy: v, zoom: x.enhance.reframe?.zoom ?? 1 }; }, "ry")} fmt={pct} />
        </>}
        <Slider label="Stabilise" value={c.enhance.stabilize} min={0} max={10} onChange={(v) => set((x) => { x.enhance.stabilize = v; }, "st")} fmt={(v) => (v ? `${v}` : "Off")} />
        <Hint>Posture is improved by straightening and reframing only — your face and body proportions are never changed.</Hint>
      </Section>

      <Section title="Colour & light">
        <Select label="Look" value={c.color.look} onChange={(v) => set((x) => { x.color.look = v; })} options={Object.entries(catalog.looks) as [string, string][]} />
        {c.color.look !== "none" && <Slider label="Look intensity" value={c.color.lookIntensity} min={0} max={1} step={0.05} onChange={(v) => set((x) => { x.color.lookIntensity = v; }, "li")} fmt={pct} />}
        <Toggle label="Auto levels & white balance" value={!!c.color.auto} onChange={(v) => { if (v) analyze(); else set((x) => { x.color.auto = null; }); }}
          hint="Measured from the clip: per-channel black/white points and grey-world white balance." />
        {([["exposure", "Exposure"], ["brightness", "Brightness"], ["contrast", "Contrast"], ["saturation", "Saturation"], ["highlights", "Highlights"],
          ["shadows", "Shadows"], ["temperature", "Temperature"], ["tint", "Tint"]] as [keyof Clip["color"], string][]).map(([k, l]) => (
          <Slider key={k} label={l} value={c.color[k] as number} min={-100} max={100} onChange={(v) => set((x) => { (x.color as any)[k] = v; }, k)} />
        ))}
        {([["lowLight", "Low-light boost"], ["skin", "Natural skin tone"], ["sharpen", "Sharpen"], ["denoise", "Video denoise"], ["glow", "Soft glow"],
          ["vignette", "Vignette"], ["grain", "Film grain"]] as [keyof Clip["color"], string][]).map(([k, l]) => (
          <Slider key={k} label={l} value={c.color[k] as number} min={0} max={100} onChange={(v) => set((x) => { (x.color as any)[k] = v; }, k)} />
        ))}
        <button className="wide" onClick={() => set((x) => { x.color = { ...structuredClone(catalog.defaults.clip.color) }; })}>Reset colour</button>
        <Hint>Live preview shows colour approximately; pause to see the exact render.</Hint>
      </Section>

      <Section title="Background">
        <Select label="Effect" value={c.background.mode} onChange={(v) => set((x) => { x.background.mode = v; })}
          options={[["none", "None (original)"], ["blur", "Blur background"], ["replace", "Replace background"], ["dim", "Dim background"], ["chroma", "Chroma key (green screen)"]]} />
        {c.background.mode === "blur" && <Slider label="Blur" value={c.background.blur} min={5} max={40} onChange={(v) => set((x) => { x.background.blur = v; }, "bb")} />}
        {c.background.mode === "replace" && <>
          <Color label="Colour" value={c.background.color} onChange={(v) => set((x) => { x.background.color = v; }, "bgc")} />
          <Select label="Or image" value={c.background.image || ""} onChange={(v) => set((x) => { x.background.image = v || null; })}
            options={[["", "— none —"], ...images.map((i) => [i.id, i.name] as [string, string])]} />
        </>}
        {c.background.mode === "chroma" && <>
          <Color label="Key colour" value={c.background.keyColor} onChange={(v) => set((x) => { x.background.keyColor = v; }, "kc")} />
          <Slider label="Similarity" value={c.background.similarity} min={0.01} max={0.5} step={0.01} onChange={(v) => set((x) => { x.background.similarity = v; }, "ks")} />
          <Slider label="Edge blend" value={c.background.blend} min={0} max={0.3} step={0.01} onChange={(v) => set((x) => { x.background.blend = v; }, "kb")} />
          <Color label="Behind (colour)" value={c.background.color} onChange={(v) => set((x) => { x.background.color = v; }, "bgc")} />
          <Select label="Behind (image)" value={c.background.image || ""} onChange={(v) => set((x) => { x.background.image = v || null; })}
            options={[["", "— colour —"], ...images.map((i) => [i.id, i.name] as [string, string])]} />
          {!isMain && <Hint>On the overlay track the keyed area is transparent, showing the main video.</Hint>}
        </>}
        {d && (
          <div className={`bake ${d.ready ? "ok" : ""}`}>
            {d.ready ? "✓ Processed — preview and export use the processed clip."
              : <>Needs processing (segmentation / stabilisation). <button onClick={() => ed.processClips()} data-testid="process-clip">Process now</button>
                <Hint>Export processes automatically if you skip this.</Hint></>}
          </div>
        )}
      </Section>
    </>
  );
}

// ------------------------------------------------------------------ audio

function AudioClipProps({ c }: { c: AudioClip }) {
  const { assets } = useEditor();
  const set = useItemUpdate<AudioClip>("audio", c.id);
  const a = assets[c.assetId];
  return (
    <>
      <h3>Music / audio</h3>
      <div className="muted small ellipsis">{a?.name}</div>
      <Section title="Timing">
        <Num label="Start" value={c.start} min={0} step={0.1} suffix="s" onChange={(v) => set((x) => { x.start = v; })} />
        <Num label="In (source)" value={c.in} min={0} max={c.out - 0.1} step={0.1} suffix="s" onChange={(v) => set((x) => { x.in = v; })} />
        <Num label="Out (source)" value={c.out} min={c.in + 0.1} max={a?.duration} step={0.1} suffix="s" onChange={(v) => set((x) => { x.out = v; })} />
      </Section>
      <Section title="Level">
        <Segmented label="Role" value={c.role} onChange={(v) => set((x) => { x.role = v; if (v === "voiceover") { x.volume = 1; x.duck = false; } })}
          options={[["music", "Music"], ["voiceover", "Voice-over"]]} />
        <Slider label="Volume" value={c.volume} min={0} max={1.5} step={0.01} onChange={(v) => set((x) => { x.volume = v; }, "v")} fmt={pct} />
        <Toggle label="Duck under speech" value={c.duck} onChange={(v) => set((x) => { x.duck = v; })} />
        <Slider label="Fade in" value={c.fadeIn} min={0} max={5} step={0.1} onChange={(v) => set((x) => { x.fadeIn = v; }, "fi")} fmt={(v) => `${v.toFixed(1)}s`} />
        <Slider label="Fade out" value={c.fadeOut} min={0} max={5} step={0.1} onChange={(v) => set((x) => { x.fadeOut = v; }, "fo")} fmt={(v) => `${v.toFixed(1)}s`} />
      </Section>
    </>
  );
}

// ------------------------------------------------------------------ graphics

const ANIM_IN: [string, string][] = [["fade", "Fade in"], ["pop", "Pop in"], ["slide", "Slide in"], ["rise", "Rise up"], ["drop", "Drop in"],
  ["bounce", "Bounce in"], ["zoom", "Zoom in from large"], ["spin", "Spin in"], ["flip", "Flip in"], ["wipe", "Wipe in"], ["blur", "Blur in"],
  ["typewriter", "Typewriter"], ["cascade", "Letter cascade"], ["drawon", "Draw on (underline)"], ["none", "None"]];
const ANIM_OUT: [string, string][] = [["fade", "Fade out"], ["slide", "Slide out"], ["shrink", "Shrink out"], ["zoompast", "Zoom out past camera"],
  ["fall", "Fall away"], ["dissolve", "Dissolve"], ["glitch", "Glitch out"], ["none", "None"]];
const LOOPS: [string, string][] = [["none", "Still"], ["pulse", "Pulse"], ["float", "Float"], ["wiggle", "Wiggle"], ["shake", "Shake"],
  ["rotate", "Rotate"], ["blink", "Blink"], ["glow", "Glow pulse"], ["shine", "Shine sweep"], ["ticker", "Scrolling ticker"]];
const EASINGS: [string, string][] = [["ease-out", "Ease out"], ["ease-in", "Ease in"], ["ease-in-out", "Ease in and out"], ["linear", "Linear"],
  ["overshoot", "Overshoot"], ["spring", "Spring"]];

function TextProps({ it }: { it: TextItem }) {
  const { catalog } = useEditor();
  const set = useItemUpdate<TextItem>("text", it.id);
  return (
    <>
      <h3>Text</h3>
      <Section title="Content">
        <Text label="Text" value={it.text} multiline onChange={(v) => set((x) => { x.text = v; }, "t")} />
        <Text label="Second line" value={it.subtext} onChange={(v) => set((x) => { x.subtext = v; }, "st")} placeholder="optional" />
        <Select label="Type" value={it.type} onChange={(v) => set((x) => { x.type = v; })}
          options={[["title", "Title"], ["lowerThird", "Lower third"], ["popup", "Pop-up"], ["callout", "Callout"], ["keyword", "Keyword"], ["intro", "Intro card"], ["outro", "Outro card"], ["plain", "Plain"]]} />
      </Section>
      <Section title="Timing & animation">
        <Num label="Start" value={it.start} min={0} step={0.05} suffix="s" onChange={(v) => set((x) => { x.start = v; })} />
        <Num label="Duration" value={it.duration} min={0.2} step={0.1} suffix="s" onChange={(v) => set((x) => { x.duration = v; })} />
        <Select label="In" value={it.animIn} onChange={(v) => set((x) => { x.animIn = v; })} options={ANIM_IN} />
        <Select label="Out" value={it.animOut} onChange={(v) => set((x) => { x.animOut = v; })} options={ANIM_OUT} />
        <Select label="Timing" value={(it as any).easing || "ease-out"} onChange={(v) => set((x) => { (x as any).easing = v; })} options={EASINGS} />
        <Slider label="Animation speed" value={it.animDuration} min={0.1} max={1.5} step={0.05} onChange={(v) => set((x) => { x.animDuration = v; }, "ad")} fmt={(v) => `${v.toFixed(2)}s`} />
        <Segmented label="Direction" value={it.direction} onChange={(v) => set((x) => { x.direction = v; })} options={[["left", "←"], ["right", "→"], ["up", "↑"], ["down", "↓"]]} />
        <Select label="While on screen" value={it.emphasis} onChange={(v) => set((x) => { x.emphasis = v; })} options={LOOPS} />
      </Section>
      <Section title="Position">
        <Toggle label="Float above speaker's head" value={it.anchor === "face"} onChange={(v) => set((x) => { x.anchor = v ? "face" : "none"; })}
          hint="Uses the face track from the YuNet detector; position follows the face in the exact render." />
        <Slider label="X" value={it.x} min={0} max={1} step={0.005} onChange={(v) => set((x) => { x.x = v; }, "x")} fmt={pct} />
        <Slider label="Y" value={it.y} min={0} max={1} step={0.005} onChange={(v) => set((x) => { x.y = v; }, "y")} fmt={pct} />
        <Num label="Layer" value={it.layer} step={1} onChange={(v) => set((x) => { x.layer = Math.round(v); })} />
      </Section>
      <Section title="Style">
        <Select label="Font" value={it.font} onChange={(v) => set((x) => { x.font = v; })} options={catalog.fonts} />
        <Slider label="Size" value={it.size} min={20} max={220} onChange={(v) => set((x) => { x.size = v; }, "sz")} />
        <Toggle label="Bold" value={it.bold} onChange={(v) => set((x) => { x.bold = v; })} />
        <Color label="Colour" value={it.color} onChange={(v) => set((x) => { x.color = v; }, "c")} />
        <Color label="Accent" value={it.accent} onChange={(v) => set((x) => { x.accent = v; }, "a")} />
        <Segmented label="Background" value={it.bg} onChange={(v) => set((x) => { x.bg = v; })} options={[["none", "None"], ["box", "Box"], ["pill", "Pill"], ["bar", "Bar"]]} />
        {it.bg !== "none" && <>
          <Color label="Background colour" value={it.bgColor} onChange={(v) => set((x) => { x.bgColor = v; }, "bgc")} />
          <Slider label="Background opacity" value={it.bgOpacity} min={0} max={1} step={0.05} onChange={(v) => set((x) => { x.bgOpacity = v; }, "bgo")} fmt={pct} />
        </>}
        <Slider label="Outline" value={it.outline} min={0} max={12} onChange={(v) => set((x) => { x.outline = v; }, "o")} />
        <Slider label="Shadow" value={it.shadow} min={0} max={10} onChange={(v) => set((x) => { x.shadow = v; }, "sh")} />
      </Section>
    </>
  );
}

function StickerProps({ s }: { s: Sticker }) {
  const { catalog } = useEditor();
  const set = useItemUpdate<Sticker>("stickers", s.id);
  return (
    <>
      <h3>Sticker</h3>
      <Section title="Sticker">
        <Select label="Shape" value={s.shape} onChange={(v) => set((x) => { x.shape = v; })} options={Object.entries(catalog.stickers) as [string, string][]} />
        <Color label="Colour" value={s.color} onChange={(v) => set((x) => { x.color = v; }, "c")} />
        <Color label="Outline" value={s.outline} onChange={(v) => set((x) => { x.outline = v; }, "o")} />
        <Slider label="Size" value={s.size} min={30} max={600} onChange={(v) => set((x) => { x.size = v; }, "sz")} />
        <Slider label="Rotation" value={s.rotation} min={-180} max={180} onChange={(v) => set((x) => { x.rotation = v; }, "r")} fmt={(v) => `${v}°`} />
        <Slider label="X" value={s.x} min={0} max={1} step={0.005} onChange={(v) => set((x) => { x.x = v; }, "x")} fmt={pct} />
        <Slider label="Y" value={s.y} min={0} max={1} step={0.005} onChange={(v) => set((x) => { x.y = v; }, "y")} fmt={pct} />
      </Section>
      <Section title="Timing & animation">
        <Num label="Start" value={s.start} min={0} step={0.05} suffix="s" onChange={(v) => set((x) => { x.start = v; })} />
        <Num label="Duration" value={s.duration} min={0.2} step={0.1} suffix="s" onChange={(v) => set((x) => { x.duration = v; })} />
        <Select label="Animation" value={s.anim} onChange={(v) => set((x) => { x.anim = v; })}
          options={[["pop", "Pop"], ["bounce", "Bounce"], ["slide", "Slide in"], ["fade", "Fade"], ["drop", "Drop in"], ["zoom", "Zoom in from large"],
            ["flip", "Flip in"], ["spin", "Spin"], ["pulse", "Pulse"], ["float", "Float"], ["wiggle", "Wiggle"], ["shake", "Shake"],
            ["rotate", "Rotate"], ["blink", "Blink"], ["point", "Point"]]} />
        <Segmented label="Direction" value={s.direction} onChange={(v) => set((x) => { x.direction = v; })} options={[["left", "←"], ["right", "→"], ["up", "↑"], ["down", "↓"]]} />
        <Slider label="Animation speed" value={s.animDuration} min={0.1} max={1.5} step={0.05} onChange={(v) => set((x) => { x.animDuration = v; }, "ad")} fmt={(v) => `${v.toFixed(2)}s`} />
      </Section>
    </>
  );
}

function EffectProps({ e }: { e: Effect }) {
  const set = useItemUpdate<Effect>("effects", e.id);
  return (
    <>
      <h3>Effect</h3>
      <Section title="Effect">
        <Select label="Type" value={e.type} onChange={(v) => set((x) => { x.type = v; })}
          options={[["punchIn", "Punch-in zoom"], ["zoomIn", "Slow zoom in"], ["zoomOut", "Slow zoom out"], ["shake", "Camera shake"], ["flash", "Flash"]]} />
        <Num label="Start" value={e.start} min={0} step={0.05} suffix="s" onChange={(v) => set((x) => { x.start = v; })} />
        <Num label="Duration" value={e.duration} min={0.1} step={0.1} suffix="s" onChange={(v) => set((x) => { x.duration = v; })} />
        {e.type !== "flash" && <Slider label="Amount" value={e.amount} min={1.02} max={2} step={0.01} onChange={(v) => set((x) => { x.amount = v; }, "am")} fmt={(v) => `${v.toFixed(2)}×`} />}
        {e.type !== "flash" && e.type !== "shake" && <>
          <Slider label="Focus X" value={e.x} min={0} max={1} step={0.01} onChange={(v) => set((x) => { x.x = v; }, "x")} fmt={pct} />
          <Slider label="Focus Y" value={e.y} min={0} max={1} step={0.01} onChange={(v) => set((x) => { x.y = v; }, "y")} fmt={pct} />
        </>}
      </Section>
    </>
  );
}


function FxProps({ x }: { x: FxItem }) {
  const { catalog } = useEditor();
  const set = useItemUpdate<FxItem>("fx", x.id);
  const info = catalog.fx.find((e) => e.fx === x.fx);
  const opts = Object.entries(info?.options || {}).filter(([k]) => !["text", "opacity", "speed_x"].includes(k));
  const alts = x.alts || [];
  return (
    <>
      <h3>Effect</h3>
      <Section title={info?.label || x.fx}>
        <Select label="Effect" value={x.fx} onChange={(v) => set((q) => { q.fx = v; q.opts = {}; })}
          options={catalog.fx.map((e) => [e.fx, e.label] as [string, string])} />
        {info && <Hint>{info.desc}</Hint>}
        <Num label="Start" value={x.start} min={0} step={0.05} suffix="s" onChange={(v) => set((q) => { q.start = v; })} />
        <Num label="Duration" value={x.duration} min={0.3} step={0.1} suffix="s" onChange={(v) => set((q) => { q.duration = v; })} />
        <Hint>Short windows look best: 1.5–4 s.</Hint>
        <Slider label="Opacity" value={x.opts.opacity ? +x.opts.opacity : 1} min={0.1} max={1} step={0.05}
          onChange={(v) => set((q) => { q.opts = { ...q.opts, opacity: v >= 0.999 ? "" : String(v) }; }, "op")} fmt={(v) => `${Math.round(v * 100)}%`} />
        <Slider label="Speed" value={x.opts.speed_x ? +x.opts.speed_x : 1} min={0.5} max={2} step={0.05}
          onChange={(v) => set((q) => { q.opts = { ...q.opts, speed_x: Math.abs(v - 1) < 0.01 ? "" : String(v) }; }, "sp")} fmt={(v) => `${v.toFixed(2)}×`} />
        {alts.length > 0 && (
          <button data-testid="fx-regenerate" onClick={() => set((q) => {
            const [next, ...rest] = q.alts || [];
            if (!next) return;
            q.alts = [...rest, { fx: q.fx, text: q.text, opts: q.opts }];
            q.fx = next.fx; q.text = next.text || ""; q.opts = next.opts || {};
          })}>↻ Try another animation here</button>
        )}
      </Section>
      <Section title="Text & options">
        {(info?.options && "text" in info.options) || !info ? (
          <Text label={`Text${info?.options.text ? ` (${info.options.text})` : ""}`} value={x.text} multiline
            onChange={(v) => set((q) => { q.text = v; }, "t")} placeholder="Several items: join with |" />
        ) : null}
        {opts.map(([k, desc]) => (
          k === "color" || k === "accent" ? (
            <Color key={k} label={k} value={x.opts[k] || "#ffd60a"} onChange={(v) => set((q) => { q.opts = { ...q.opts, [k]: v }; }, k)} />
          ) : (
            <Text key={k} label={`${k}${desc ? ` (${desc})` : ""}`} value={x.opts[k] || ""}
              onChange={(v) => set((q) => { q.opts = { ...q.opts, [k]: v }; }, k)} />
          )
        ))}
        {!opts.length && <Hint>No other options.</Hint>}
        <Hint>Leave an option empty to use the effect's default. “images” effects use frames from your video unless you give a folder.</Hint>
      </Section>
    </>
  );
}
