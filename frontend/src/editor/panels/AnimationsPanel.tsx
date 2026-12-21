// No-footage animation clips (claude-animation-skills templates), rendered on the server.
import { useState } from "react";
import { api } from "../../api";
import { newId, useEditor } from "../../state/store";
import type { Clip } from "../../types";
import { Color, Hint, Section, Select, Text, Toggle } from "../../ui/controls";

type Field = { key: string; label: string; type: string; default: any; min?: number; max?: number; options?: string[]; help?: string; count?: number };
type Anim = { kind: string; label: string; desc: string; three: boolean; fields: Field[] };

const toForm = (f: Field): any => {
  if (f.type === "numbers" || f.type === "strings") return (f.default || []).join(", ");
  if (f.type === "lines") return (f.default || []).join("\n");
  if (f.type === "pairs") return (f.default || []).map((r: string[]) => r.join(" :: ")).join("\n");
  return f.default ?? "";
};

export default function AnimationsPanel() {
  const ed = useEditor();
  const list = ((ed.catalog as any).animations || []) as Anim[];
  const [kind, setKind] = useState(list[0]?.kind || "graph");
  const anim = list.find((a) => a.kind === kind);
  const [forms, setForms] = useState<Record<string, Record<string, any>>>({});
  const [busy, setBusy] = useState(false);
  const [place, setPlace] = useState<"playhead" | "end" | "media">("playhead");
  const form = forms[kind] || Object.fromEntries((anim?.fields || []).map((f) => [f.key, toForm(f)]));
  const setF = (k: string, v: any) => setForms((x) => ({ ...x, [kind]: { ...form, [k]: v } }));
  const ok = ed.health?.animations !== false;

  const make = async () => {
    if (!anim) return;
    setBusy(true);
    try {
      const spec: Record<string, any> = {};
      for (const f of anim.fields) {
        const v = form[f.key];
        spec[f.key] = f.type === "pairs" ? String(v).split("\n").map((l) => l.split("::").map((x) => x.trim())) : v;
      }
      const j = await ed.track(api.animation(ed.project.id, kind, spec));
      await ed.refreshAssets();
      const asset = j.result;
      if (place !== "media" && asset?.id) {
        const t = ed.time;
        ed.update((pp) => {
          const c = { ...structuredClone(ed.catalog.defaults.clip), id: newId("c_"), assetId: asset.id, in: 0, out: asset.duration } as Clip;
          const clips = pp.tracks.main.clips;
          if (place === "end" || !clips.length) { clips.push(c); return; }
          // insert at the cut nearest the playhead
          let acc = 0, idx = clips.length;
          for (let i = 0; i < clips.length; i++) {
            const d = (clips[i].out - clips[i].in) / (clips[i].speed || 1);
            if (t < acc + d / 2) { idx = i; break; }
            acc += d;
          }
          clips.splice(idx, 0, c);
        });
      }
      ed.toast(`${anim.label} ready${place === "media" ? " in Media" : " on the timeline"}`, "ok");
    } catch (e) {
      ed.toast((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="anims">
      <h3>Animations</h3>
      <Hint>
        Short animated clips with no footage: a growth graph, a 3D map route, an exploded view, line art, a space scene, low-poly
        and voxel scenes. Fill in the words and numbers; the clip (1080×1920, ~4 s) is rendered on your computer and added to
        your video. From claude-animation-skills by Artem Novitckii (MIT).
      </Hint>
      {!ok && <div className="error">{ed.health?.animationsNote || "Animations are not available on this installation."}</div>}
      <div className="fx-grid">
        {list.map((a) => (
          <button key={a.kind} className={`fx-card ${a.kind === kind ? "on" : ""}`} onClick={() => setKind(a.kind)} data-testid={`anim-${a.kind}`}>
            <span className="kind">{a.three ? "3D" : "2D"}</span><b>{a.label}</b><small>{a.desc}</small>
          </button>
        ))}
      </div>
      {anim && (
        <Section title={anim.label}>
          {anim.fields.map((f) => {
            const v = form[f.key];
            if (f.type === "bool") return <Toggle key={f.key} label={f.label} value={!!v} onChange={(x) => setF(f.key, x)} />;
            if (f.type === "color") return <Color key={f.key} label={f.label} value={v} onChange={(x) => setF(f.key, x)} />;
            if (f.type === "select") return <Select key={f.key} label={f.label} value={v} options={f.options || []} onChange={(x) => setF(f.key, x)} />;
            if (f.type === "number" || f.type === "int") return (
              <label key={f.key} className="field num"><span className="lbl">{f.label}</span>
                <input type="number" value={v} step={f.type === "int" ? 1 : "any"} min={f.min} max={f.max}
                  onChange={(e) => setF(f.key, e.target.value === "" ? "" : Number(e.target.value))} /></label>);
            return <Text key={f.key} label={f.label + (f.help ? ` — ${f.help}` : "")} value={String(v ?? "")}
              multiline={f.type === "lines" || f.type === "pairs"} onChange={(x) => setF(f.key, x)} />;
          })}
          <Select label="Put it" value={place} onChange={setPlace}
            options={[["playhead", "On the timeline at the playhead"], ["end", "At the end of the video"], ["media", "Only in Media"]]} />
          <div className="btn-row">
            <button className="primary" disabled={busy || !ok} onClick={make} data-testid="anim-make">{busy ? "Rendering…" : "Make animation"}</button>
            <button onClick={() => setForms((x) => { const y = { ...x }; delete y[kind]; return y; })}>Reset</button>
          </div>
          <Hint>Rendering takes about 10–60 s (3D scenes take longer). Lines show as captions inside the animation.</Hint>
        </Section>
      )}
    </div>
  );
}
