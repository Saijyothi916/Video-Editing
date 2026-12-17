// The 51 video effects (plus named looks) from claude-video-effects, on the FX track.
import { useMemo, useState } from "react";
import { newId, useEditor } from "../../state/store";
import type { FxItem } from "../../types";
import { Hint } from "../../ui/controls";

export default function FxPanel() {
  const { catalog, update, time, select, project: p } = useEditor();
  const [q, setQ] = useState("");
  const [kind, setKind] = useState<"all" | "graphic" | "camera" | "look">("all");
  const list = useMemo(() => catalog.fx.filter((e) =>
    (kind === "all" || e.kind === kind) &&
    (!q || `${e.fx} ${e.label} ${e.desc}`.toLowerCase().includes(q.toLowerCase()))), [catalog.fx, q, kind]);

  const add = (fx: string) => {
    const id = newId("x_");
    update((pp) => {
      pp.tracks.fx.items.push({ ...structuredClone(catalog.defaults.fx), id, fx, start: +time.toFixed(2), duration: 3 } as FxItem);
    });
    select({ kind: "fx", id });
  };

  return (
    <div>
      <h3>Effects library ({catalog.fx.filter((e) => e.kind !== "look").length})</h3>
      <Hint>
        The 51 effects from claude-video-effects. They track your face and outline, so graphics can sit behind your head.
        Click to add one at the playhead (3 s); set its text and options on the right. Pause to see the exact frame:
        the first frame of an effect takes a few seconds to render, then it is cached.
      </Hint>
      <input className="search wide" placeholder="Search effects…" value={q} onChange={(e) => setQ(e.target.value)} data-testid="fx-search" />
      <div className="segmented" style={{ margin: "6px 0" }}>
        {([["all", "All"], ["graphic", "Graphics"], ["camera", "Camera & look"], ["look", "Named looks"]] as const).map(([k, l]) => (
          <button key={k} className={kind === k ? "on" : ""} onClick={() => setKind(k)}>{l}</button>
        ))}
      </div>
      {!p.tracks.main.clips.length && <div className="bake">Add a video to the timeline first.</div>}
      <div className="fx-grid">
        {list.map((e) => (
          <button key={e.fx} className="fx-card" onClick={() => add(e.fx)} title={e.desc} data-testid={`fx-${e.fx}`}
            disabled={!p.tracks.main.clips.length}>
            <span className="kind">{e.kind === "camera" ? "camera / look" : e.kind === "look" ? "named look" : "graphic"}</span>
            <b>{e.label}</b>
            <small>{e.desc.length > 110 ? `${e.desc.slice(0, 108)}…` : e.desc}</small>
          </button>
        ))}
      </div>
      <Hint>Effects by Vibha Ramprakash (@vibha.in.progress), MIT licence. Starter versions: some show sample text until you set your own.</Hint>
    </div>
  );
}
