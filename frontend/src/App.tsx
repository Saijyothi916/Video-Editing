import { useEffect, useState } from "react";
import { api } from "./api";
import Dashboard from "./Dashboard";
import Editor from "./editor/Editor";
import { EditorProvider } from "./state/store";
import type { Asset, Catalog, Health, Project } from "./types";

function useRoute() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const on = () => setHash(location.hash);
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const m = hash.match(/^#\/p\/([\w-]+)/);
  return m ? { page: "editor" as const, pid: m[1] } : { page: "home" as const };
}

export default function App() {
  const route = useRoute();
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.catalog().then(setCatalog).catch((e) => setError(`Cannot reach the Reel Studio server: ${e.message}`));
    api.health().then(setHealth).catch(() => undefined);
  }, []);

  if (error) return <div className="fatal"><h2>Server offline</h2><p>{error}</p><p className="mono">./run.sh</p></div>;
  if (!catalog) return <div className="loading">Loading…</div>;
  if (route.page === "editor") return <EditorLoader key={route.pid} pid={route.pid} catalog={catalog} health={health} />;
  return <Dashboard health={health} catalog={catalog} />;
}

function EditorLoader({ pid, catalog, health }: { pid: string; catalog: Catalog; health: Health | null }) {
  const [data, setData] = useState<{ project: Project; assets: Record<string, Asset> } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.getProject(pid).then(setData).catch((e) => setError(e.message));
  }, [pid]);
  if (error) return <div className="fatal"><h2>Could not open project</h2><p>{error}</p><a href="#/">Back to projects</a></div>;
  if (!data) return <div className="loading">Opening project…</div>;
  return (
    <EditorProvider initial={data.project} initialAssets={data.assets} catalog={catalog} health={health}>
      <Editor />
    </EditorProvider>
  );
}
