import type { Asset, Catalog, Health, Job, Project } from "./types";

async function req<T>(method: string, url: string, body?: unknown): Promise<T> {
  const r = await fetch(url, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try {
      const j = await r.json();
      msg = j.detail || j.error || msg;
    } catch { /* not json */ }
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  const ct = r.headers.get("content-type") || "";
  return (ct.includes("json") ? r.json() : r.blob()) as Promise<T>;
}

export interface ProjectSummary { id: string; name: string; updated: number; aspect: string; clips: number; thumb: string | null }

export const api = {
  health: () => req<Health>("GET", "/api/health"),
  catalog: () => req<Catalog>("GET", "/api/catalog"),
  projects: () => req<ProjectSummary[]>("GET", "/api/projects"),
  createProject: (name: string, aspect: string) => req<Project>("POST", "/api/projects", { name, aspect }),
  getProject: (pid: string) => req<{ project: Project; assets: Record<string, Asset> }>("GET", `/api/projects/${pid}`),
  saveProject: (p: Project) => req<Project>("PUT", `/api/projects/${p.id}`, p),
  deleteProject: (pid: string) => req("DELETE", `/api/projects/${pid}`),
  assets: (pid: string) => req<Record<string, Asset>>("GET", `/api/projects/${pid}/assets`),
  deleteAsset: (pid: string, aid: string) => req("DELETE", `/api/projects/${pid}/media/${aid}`),
  analyze: (pid: string, aid: string) => req<Job>("POST", `/api/projects/${pid}/media/${aid}/analyze`),
  job: (id: string) => req<Job>("GET", `/api/jobs/${id}`),
  cancelJob: (id: string) => req("POST", `/api/jobs/${id}/cancel`),
  ops: (p: Project, ops: { op: string; args?: object }[], label?: string) =>
    req<Job>("POST", `/api/projects/${p.id}/ops`, { project: p, ops, label }),
  plan: (p: Project, instruction: string, useClaude?: boolean) =>
    req<{ reply: string; ops: { op: string; args: object }[]; planner: string; warning?: string }>(
      "POST", `/api/projects/${p.id}/assistant/plan`, { project: p, instruction, useClaude }),
  derivedStatus: (p: Project) =>
    req<Record<string, { key: string; ready: boolean; proxy: string | null }>>("POST", `/api/projects/${p.id}/derived-status`, { project: p }),
  bake: (p: Project) => req<Job>("POST", `/api/projects/${p.id}/bake`, { project: p }),
  frame: async (p: Project, t: number, width: number, signal?: AbortSignal) => {
    const r = await fetch(`/api/projects/${p.id}/frame`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project: p, t, width }), signal,
    });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || r.statusText);
    return URL.createObjectURL(await r.blob());
  },
  sqlRun: (pid: string, tables: { name: string; csv: string }[], query: string) =>
    req<{ tables: { name: string; columns: string[]; rows: (string | number)[][] }[]; result: { columns: string[]; rows: (string | number)[][]; error: string | null } }>(
      "POST", `/api/projects/${pid}/sql/run`, { tables, query }),
  animation: (pid: string, kind: string, spec: object) => req<Job>("POST", `/api/projects/${pid}/animations`, { kind, spec }),
  review: (p: Project) => req<Job>("POST", `/api/projects/${p.id}/review`, { project: p }),
  preview: (p: Project, t0: number, t1: number) => req<Job>("POST", `/api/projects/${p.id}/preview`, { project: p, t0, t1 }),
  export: (p: Project, options: object) => req<Job>("POST", `/api/projects/${p.id}/export`, { project: p, options }),
  exports: (pid: string) => req<{ file: string; url: string; size: number; modified: number }[]>("GET", `/api/projects/${pid}/exports`),
};

export const mediaUrl = (pid: string, aid: string, name: string) => `/api/projects/${pid}/media/${aid}/${name}`;

/** Upload with progress (fetch has no upload progress). */
export function upload(pid: string, file: File, onProgress: (f: number) => void): Promise<{ asset: Asset; job: Job }> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open("POST", `/api/projects/${pid}/media`);
    x.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    x.onload = () => {
      if (x.status >= 200 && x.status < 300) resolve(JSON.parse(x.responseText));
      else {
        let m = x.statusText;
        try { m = JSON.parse(x.responseText).detail || m; } catch { /* ignore */ }
        reject(new Error(m));
      }
    };
    x.onerror = () => reject(new Error("Upload failed (network)"));
    const fd = new FormData();
    fd.append("file", file);
    x.send(fd);
  });
}

/** Poll a job until it finishes. */
export async function waitJob(id: string, onUpdate?: (j: Job) => void, interval = 400): Promise<Job> {
  for (;;) {
    const j = await api.job(id);
    onUpdate?.(j);
    if (j.status === "done") return j;
    if (j.status === "error") throw new Error(j.error || "Job failed");
    if (j.status === "cancelled") throw new Error("Cancelled");
    await new Promise((r) => setTimeout(r, interval));
  }
}
