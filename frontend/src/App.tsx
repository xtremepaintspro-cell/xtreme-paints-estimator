import React, { useEffect, useState } from "react";
import { api, Row } from "./api";
import { UIProvider, useUI } from "./components/ui";
import Documents from "./pages/Documents";
import Scope from "./pages/Scope";
import Takeoff from "./pages/Takeoff";
import Estimate from "./pages/Estimate";
import Proposal from "./pages/Proposal";

const TABS = ["Documents", "Paint Scope", "Takeoff", "Estimate", "Proposal"] as const;
type Tab = (typeof TABS)[number];
export type Jump = (pageId: number, bbox?: number[] | null) => void;

function readHash(): { pid: number | null; tab: Tab } {
  const m = location.hash.match(/#\/p\/(\d+)\/?([\w-]*)/);
  const tab = TABS.find((t) => t.replace(" ", "-").toLowerCase() === (m?.[2] || "")) || "Documents";
  return { pid: m ? Number(m[1]) : null, tab };
}

function Shell() {
  const { toast, ask } = useUI();
  const [health, setHealth] = useState<Row>({});
  const [projects, setProjects] = useState<Row[]>([]);
  const [{ pid, tab }, setLoc] = useState(readHash());
  const [jump, setJump] = useState<{ pageId: number; bbox?: number[] | null; n: number } | null>(null);
  const [busy, setBusy] = useState("");

  const go = (p: number | null, t: Tab = "Documents") => {
    location.hash = p ? `#/p/${p}/${t.replace(" ", "-").toLowerCase()}` : "";
    setLoc({ pid: p, tab: t });
  };
  useEffect(() => {
    const h = () => setLoc(readHash());
    addEventListener("hashchange", h);
    return () => removeEventListener("hashchange", h);
  }, []);
  const loadProjects = () => api.get("/projects").then(setProjects);
  useEffect(() => {
    api.get("/health").then(setHealth).catch(() => toast("Backend not reachable. Is the server running on port 8000?", true));
    loadProjects();
  }, []);

  const onJump: Jump = (pageId, bbox) => {
    setJump({ pageId, bbox, n: Date.now() });
    go(pid, "Documents");
  };

  const newProject = async () => {
    const v = await ask({ title: "New project", ok: "Create", fields: [
      { name: "name", label: "Project name", required: true }, { name: "gc", label: "General contractor" },
      { name: "client", label: "Owner / client" }, { name: "address", label: "Address" }, { name: "bid_date", label: "Bid date (YYYY-MM-DD)" }] });
    if (!v) return;
    const p = await api.post("/projects", v).catch((e) => toast(e.message, true));
    if (p) { await loadProjects(); go(p.id); }
  };
  const demo = async () => {
    setBusy("Building the sample bid package and reading it (OCR on the scanned page takes a few seconds)…");
    try {
      const p = await api.post("/projects/demo");
      await loadProjects();
      go(p.id);
      toast("Demo project loaded");
    } catch (e: any) { toast(e.message, true); }
    setBusy("");
  };

  const project = projects.find((p) => p.id === pid);
  return (
    <>
      <div className="topbar">
        <div className="brand"><img className="brandlogo" src="/api/company/logo-current" alt="Xtreme Paints"
          onError={(e) => { (e.currentTarget as HTMLImageElement).style.display = "none"; (e.currentTarget.nextSibling as HTMLElement).style.display = "flex"; }} />
          <span className="row" style={{ display: "none", gap: 10 }}><span className="bars"><i /><i /><i /></span>XTREME PAINTS</span> <small>Estimator</small></div>
        <div className="proj">
          {project && (
            <select value={pid ?? ""} onChange={(e) => go(Number(e.target.value), tab)}>
              {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          )}
          <button className="small" onClick={() => go(null)}>All projects</button>
          <span title="OCR / Claude status">
            OCR {health.ocr_available ? "✓" : "off"} · Claude {health.ai_enabled ? "✓" : "off"}
          </span>
        </div>
      </div>
      {busy && <div className="notice info" style={{ margin: 0, borderRadius: 0 }}>{busy}</div>}
      {!project ? (
        <main>
          <div className="card">
            <h3>Projects</h3>
            <div className="row" style={{ marginBottom: 12 }}>
              <button className="primary" onClick={newProject}>New project</button>
              <button onClick={demo} disabled={!!busy}>Load demo project (sample bid package)</button>
            </div>
            {projects.length === 0 ? <div className="empty">No projects yet. Load the demo project to see the full workflow, or create a project and upload drawings.</div> : (
              <table>
                <thead><tr><th>Project</th><th>GC</th><th>Bid date</th><th className="num">Documents</th><th className="num">Estimate revisions</th><th /></tr></thead>
                <tbody>
                  {projects.map((p) => (
                    <tr key={p.id} className="click" onClick={() => go(p.id)}>
                      <td><b>{p.name}</b></td><td>{p.gc}</td><td>{p.bid_date}</td><td className="num">{p.documents}</td><td className="num">{p.revisions}</td>
                      <td><button className="small" onClick={async (e) => {
                        e.stopPropagation();
                        const v = await ask({ title: `Delete "${p.name}"?`, message: "This removes the project, its uploaded files and all estimate revisions. This cannot be undone.", fields: [], ok: "Delete" });
                        if (v) { await api.del(`/projects/${p.id}`); loadProjects(); }
                      }}>Delete</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </main>
      ) : (
        <>
          <div className="tabs">
            {TABS.map((t) => (
              <button key={t} className={t === tab ? "active" : ""} onClick={() => go(pid, t)}>{t}</button>
            ))}
          </div>
          <main>
            {tab === "Documents" && <Documents pid={pid!} health={health} jump={jump} onJump={onJump} />}
            {tab === "Paint Scope" && <Scope pid={pid!} health={health} onJump={onJump} />}
            {tab === "Takeoff" && <Takeoff pid={pid!} onJump={onJump} />}
            {tab === "Estimate" && <Estimate pid={pid!} goTab={(t: Tab) => go(pid, t)} />}
            {tab === "Proposal" && <Proposal pid={pid!} goTab={(t: Tab) => go(pid, t)} />}
          </main>
        </>
      )}
    </>
  );
}

export default function App() {
  return <UIProvider><Shell /></UIProvider>;
}
