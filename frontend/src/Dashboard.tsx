import { useEffect, useState } from "react";
import { api } from "./api";
import type { ProjectSummary } from "./api";
import QuickEdit from "./QuickEdit";
import type { Catalog, Health } from "./types";

const ASPECTS: [string, string, string][] = [
  ["9:16", "Reel / Short", "1080×1920"],
  ["16:9", "YouTube", "1920×1080"],
  ["1:1", "Square", "1080×1080"],
  ["4:5", "Portrait post", "1080×1350"],
];

export default function Dashboard({ health, catalog }: { health: Health | null; catalog: Catalog }) {
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [name, setName] = useState("");
  const [aspect, setAspect] = useState("9:16");
  const [busy, setBusy] = useState(false);

  const load = () => api.projects().then(setProjects).catch(() => setProjects([]));
  useEffect(() => { load(); }, []);

  const create = async () => {
    setBusy(true);
    try {
      const p = await api.createProject(name.trim() || "Untitled reel", aspect);
      location.hash = `#/p/${p.id}`;
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="dashboard">
      <header className="dash-head">
        <div className="brand"><span className="logo">◆</span> Reel Studio</div>
        <div className="caps">
          {health && <>
            <span className={`chip ${health.ffmpeg ? "ok" : "bad"}`}>FFmpeg</span>
            <span className="chip ok">Whisper {health.whisperModel}</span>
            <span className={`chip ${Object.values(health.gpuEncoders).some(Boolean) ? "ok" : ""}`}>
              {Object.entries(health.gpuEncoders).filter(([, v]) => v).map(([k]) => k).join(", ") || "CPU encoding"}
            </span>
            <span className={`chip ${health.claude ? "ok" : ""}`}>{health.claude ? "Claude planner" : "Offline planner"}</span>
          </>}
        </div>
      </header>

      <QuickEdit catalog={catalog} health={health} />

      <section className="new-project">
        <h2>Advanced: start an empty project</h2>
        <div className="new-row">
          <input placeholder="Project name" value={name} onChange={(e) => setName(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && create()} data-testid="new-name" />
          <div className="aspect-pick">
            {ASPECTS.map(([a, l, d]) => (
              <button key={a} className={a === aspect ? "on" : ""} onClick={() => setAspect(a)}>
                <span className={`aspect-icon a${a.replace(":", "x")}`} />
                <b>{l}</b><small>{d}</small>
              </button>
            ))}
          </div>
          <button className="primary big" onClick={create} disabled={busy} data-testid="create">
            {busy ? "Creating…" : "Create project"}
          </button>
        </div>
      </section>

      <section className="project-grid">
        <h2>Projects</h2>
        {projects === null && <p className="muted">Loading…</p>}
        {projects?.length === 0 && <p className="muted">No projects yet. Create one above, then import your clips.</p>}
        <div className="grid">
          {projects?.map((p) => (
            <a key={p.id} className="card" href={`#/p/${p.id}`}>
              <div className={`thumb a${(p.aspect || "9:16").replace(":", "x")}`}>
                {p.thumb ? <img src={p.thumb} alt="" /> : <span>No media</span>}
              </div>
              <div className="meta">
                <b>{p.name}</b>
                <small>{p.aspect} · {p.clips} clip{p.clips === 1 ? "" : "s"} · {new Date((p.updated || 0) * 1000).toLocaleDateString()}</small>
              </div>
              <button className="icon danger" title="Delete project" onClick={async (e) => {
                e.preventDefault();
                if (confirm(`Delete "${p.name}" and all its media?`)) { await api.deleteProject(p.id); load(); }
              }}>✕</button>
            </a>
          ))}
        </div>
      </section>
    </div>
  );
}
