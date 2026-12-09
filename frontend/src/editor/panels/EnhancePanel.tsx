import { useState } from "react";
import { useEditor } from "../../state/store";
import { Hint, Section, Select, Slider } from "../../ui/controls";

export default function EnhancePanel() {
  const ed = useEditor();
  const { project: p, catalog, update } = ed;
  const [busy, setBusy] = useState<string | null>(null);
  const has = p.tracks.main.clips.length > 0;
  const run = async (key: string, ops: { op: string; args?: object }[], label: string) => {
    setBusy(key);
    try {
      const log = await ed.runOps(ops, label);
      if (log.length) ed.toast(log.join(" "), "ok");
    } catch (e) {
      ed.toast((e as Error).message, "error");
    } finally {
      setBusy(null);
    }
  };
  const first = p.tracks.main.clips[0];
  const [look, setLook] = useState(first?.color.look || "dslr");
  const [intensity, setIntensity] = useState(first?.color.lookIntensity ?? 0.8);
  const [bgMode, setBgMode] = useState("blur");
  const [bgBlur, setBgBlur] = useState(18);
  const [bgColor, setBgColor] = useState("#101014");
  const needs = Object.values(ed.derived).filter((d) => !d.ready).length;

  const B = ({ k, ops, label, children }: { k: string; ops: { op: string; args?: object }[]; label: string; children: string }) => (
    <button disabled={!has || !!busy} onClick={() => run(k, ops, label)} data-testid={`enh-${k}`}>{busy === k ? "Working…" : children}</button>
  );

  return (
    <div>
      <h3>Enhance</h3>
      <Hint>Natural corrections only: no skin smoothing, face or body reshaping. Applies to every clip on the main track; fine-tune a clip in the right panel.</Hint>
      <Section title="One-tap AI">
        <div className="btn-col">
          <B k="auto" ops={[{ op: "auto_enhance" }]} label="Auto enhance">Auto colour & light (levels, white balance, low-light)</B>
          <B k="straight" ops={[{ op: "straighten" }]} label="Straighten">Straighten tilted footage</B>
          <B k="frame" ops={[{ op: "reframe" }]} label="Reframe">Centre me in the frame (natural headroom)</B>
          <B k="stab" ops={[{ op: "stabilize", args: { strength: 5 } }]} label="Stabilise">Stabilise shaky footage</B>
          <B k="pro" ops={[{ op: "professional_reel" }]} label="Professional reel">✦ Full professional Reel pass</B>
        </div>
        <Hint>Straighten uses scene lines (Hough) or the eye line (YuNet face detector). Reframe crops/zooms so your eyes sit at ~38% height — it never warps your body. Stabilise is vid.stab (two passes, cached).</Hint>
      </Section>

      <Section title="Colour grade (all clips)">
        <Select label="Look" value={look} onChange={setLook} options={Object.entries(catalog.looks) as [string, string][]} />
        <Slider label="Intensity" value={intensity} min={0} max={1} step={0.05} onChange={setIntensity} fmt={(v) => `${Math.round(v * 100)}%`} />
        <button className="primary wide" disabled={!has} onClick={() => update((pp) => {
          pp.tracks.main.clips.forEach((c) => { c.color.look = look; c.color.lookIntensity = intensity; });
        })}>Apply look</button>
        <Hint>Looks are 3D LUTs generated locally with skin-tone protection, applied with ffmpeg lut3d.</Hint>
      </Section>

      <Section title="Background (optional)">
        <Hint>Your original background is kept unless you choose an effect here. Uses MediaPipe person segmentation; processing runs once per clip and is cached.</Hint>
        <Select label="Effect" value={bgMode} onChange={setBgMode}
          options={[["none", "None (original)"], ["blur", "Blur background (portrait look)"], ["replace", "Replace with colour"], ["dim", "Dim background (soft light on you)"]]} />
        {bgMode === "blur" && <Slider label="Blur" value={bgBlur} min={5} max={40} onChange={setBgBlur} />}
        {bgMode === "replace" && <label className="field color"><span className="lbl">Colour</span><input type="color" value={bgColor} onChange={(e) => setBgColor(e.target.value)} /></label>}
        <div className="btn-col">
          <button className="primary" disabled={!has || !!busy} onClick={() => run("bg", [{ op: "background", args: { mode: bgMode, blur: bgBlur, color: bgColor } }], "Background")}>Apply to all clips</button>
          {needs > 0 && <button disabled={!!busy} onClick={() => { setBusy("bake"); ed.processClips().finally(() => setBusy(null)); }} data-testid="process-clips">
            {busy === "bake" ? "Processing…" : `Process ${needs} clip${needs > 1 ? "s" : ""} now`}</button>}
        </div>
        <Hint>Green screen: select a clip and choose “Chroma key” in the right panel.</Hint>
      </Section>
    </div>
  );
}
