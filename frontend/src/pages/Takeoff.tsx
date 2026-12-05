import React, { useEffect, useMemo, useState } from "react";
import { api, Row, num, ftin, scopeLabel } from "../api";
import { Badge, useUI } from "../components/ui";
import PageViewer, { Pt } from "../components/PageViewer";
import type { Jump } from "../App";

const TOOLS: [string, string, string][] = [
  ["", "Pan", "Drag to pan, wheel to zoom"],
  ["region", "Viewport", "Two clicks: box around one view so it can have its own scale"],
  ["calibrate", "Calibrate", "Click both ends of a printed dimension, then optionally a second (check) dimension"],
  ["line", "Line", "Two clicks"],
  ["polyline", "Polyline", "Click points, double-click or Finish to end (wall runs, trim)"],
  ["polygon", "Polygon", "Click corners, double-click or Finish to close (rooms, ceilings, elevations)"],
  ["count", "Count", "Click each item, then Finish (doors, frames)"],
];
const KINDS = ["wall_area", "ceiling_area", "area", "length", "count"];
const dist = (a: Pt, b: Pt) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const color = (m: Row) => (m.status === "approved" ? "#1d7a3a" : m.status === "suggested" ? "#7b3fc4" : "#1f5fbf");

export default function Takeoff({ pid, onJump }: { pid: number; onJump: Jump }) {
  const { ask, toast } = useUI();
  const [pages, setPages] = useState<Row[]>([]);
  const [page, setPage] = useState<Row | null>(null);
  const [meas, setMeas] = useState<Row[]>([]);
  const [scope, setScope] = useState<Row[]>([]);
  const [tool, setTool] = useState("");
  const [pts, setPts] = useState<Pt[]>([]);
  const [region, setRegion] = useState<number[] | null>(null);
  const [cal, setCal] = useState<{ p1: Pt; p2: Pt; c1?: Pt; c2?: Pt } | null>(null);
  const [draft, setDraft] = useState<{ tool: string; points: Pt[] } | null>(null);
  const [selId, setSelId] = useState<number | null>(null);
  const [snapOn, setSnapOn] = useState(true);
  const [vectors, setVectors] = useState<number[][]>([]);
  const [showAll, setShowAll] = useState(false);

  const loadPages = () => api.get(`/projects/${pid}/pages`).then(setPages);
  const loadMeas = () => api.get(`/projects/${pid}/measurements`).then(setMeas);
  const loadPage = (id: number) => api.get(`/pages/${id}`).then(setPage);
  useEffect(() => {
    loadPages(); loadMeas(); api.get(`/projects/${pid}/scope`).then(setScope);
  }, [pid]);
  useEffect(() => {
    if (!page && pages.length) {
      const first = pages.find((p) => !p.superseded_by && !p.duplicate_of && (p.doc_types || []).includes("floor_plans")) || pages[0];
      loadPage(first.id);
    }
  }, [pages]);
  useEffect(() => {
    setVectors([]); reset();
    if (page && !page.is_raster && snapOn) api.get(`/pages/${page.id}/vectors`).then((v) => setVectors(v.segments || []));
  }, [page?.id, snapOn]);

  const reset = () => { setPts([]); setCal(null); setDraft(null); };
  const snapPts = useMemo(() => {
    const out: Pt[] = [];
    vectors.forEach((s) => { out.push([s[0], s[1]]); out.push([s[2], s[3]]); });
    return out;
  }, [vectors]);
  const snap = (p: Pt, s: number): Pt => {
    if (!snapOn || !snapPts.length) return p;
    let best: Pt = p, bd = 8 / s;
    for (const q of snapPts) { const d = dist(p, q); if (d < bd) { bd = d; best = q; } }
    return best;
  };

  const onPoint = (p: Pt) => {
    if (tool === "region") {
      const n = [...pts, p];
      if (n.length === 2) { setRegion([Math.min(n[0][0], n[1][0]), Math.min(n[0][1], n[1][1]), Math.max(n[0][0], n[1][0]), Math.max(n[0][1], n[1][1])]); setPts([]); setTool("calibrate"); toast("Viewport set. Now calibrate inside it."); }
      else setPts(n);
      return;
    }
    if (tool === "calibrate") {
      if (!cal) {
        const n = [...pts, p];
        if (n.length === 2) { setCal({ p1: n[0], p2: n[1] }); setPts([]); } else setPts(n);
      } else if (!cal.c2) {
        const n = [...pts, p];
        if (n.length === 2) { setCal({ ...cal, c1: n[0], c2: n[1] }); setPts([]); } else setPts(n);
      }
      return;
    }
    const n = [...pts, p];
    if (tool === "line" && n.length === 2) { setDraft({ tool, points: n }); setPts([]); return; }
    setPts(n);
  };
  const finish = () => {
    const clean = pts.filter((p, i) => i === 0 || dist(p, pts[i - 1]) > 0.5);
    const need = tool === "polygon" ? 3 : tool === "count" ? 1 : 2;
    if (clean.length < need) return;
    setDraft({ tool, points: clean }); setPts([]);
  };
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement).tagName === "INPUT" || (e.target as HTMLElement).tagName === "TEXTAREA") return;
      if (e.key === "Escape") reset();
      if (e.key === "Enter") finish();
      if (e.key === "Backspace") setPts((p) => p.slice(0, -1));
    };
    addEventListener("keydown", k);
    return () => removeEventListener("keydown", k);
  });

  const pageMeas = meas.filter((m) => m.page_id === page?.id);
  const sel = meas.find((m) => m.id === selId) || null;
  const inScope = scope.filter((s) => s.in_scope);
  const mid = cal ? ([(cal.p1[0] + cal.p2[0]) / 2, (cal.p1[1] + cal.p2[1]) / 2] as Pt) : null;

  const refreshAll = async () => { await Promise.all([loadMeas(), page && loadPage(page.id), api.get(`/projects/${pid}/scope`).then(setScope)]); };
  const call = async (fn: () => Promise<any>, ok?: string) => {
    try { const r = await fn(); if (ok) toast(ok); await refreshAll(); return r; } catch (e: any) { toast(e.message, true); return null; }
  };
  const approve = async (m: Row) => {
    try {
      await api.post(`/measurements/${m.id}/approve`, {});
      toast("Approved");
    } catch (e: any) {
      if (e.message.includes("double count")) {
        const v = await ask({ title: "Possible double count", message: <div className="notice warning">{e.message}</div>,
          fields: [{ name: "r", label: "Why is this not a double count?", type: "textarea", required: true }], ok: "Approve anyway" });
        if (v) await call(() => api.post(`/measurements/${m.id}/approve`, { duplicate_ok_reason: v.r }), "Approved with reason");
      } else toast(e.message, true);
    }
    refreshAll();
  };

  if (!pages.length) return <div className="card empty">Upload drawings in the Documents tab first.</div>;
  const listed = pages.filter((p) => showAll || (!p.superseded_by && !p.duplicate_of && ((p.doc_types || []).some((t: string) =>
    ["floor_plans", "exterior_elevations", "reflected_ceiling_plans", "details"].includes(t)) || p.is_raster)));

  return (
    <div className="takeoff">
      <div className="card" style={{ padding: 8 }}>
        <h3 style={{ padding: "0 4px" }}>Sheets</h3>
        <label className="small" style={{ flexDirection: "row", alignItems: "center", padding: "0 4px 6px" }}>
          <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> show all pages</label>
        {listed.map((p) => {
          const n = meas.filter((m) => m.page_id === p.id);
          return (
            <div key={p.id} onClick={() => loadPage(p.id)} className="small" style={{ padding: "6px", cursor: "pointer", borderRadius: 4,
              background: page?.id === p.id ? "#fff0f2" : undefined, opacity: p.superseded_by || p.duplicate_of ? 0.5 : 1 }}>
              <b>{p.sheet_number || "?"}</b> {p.revision && <span className="muted">rev {p.revision}</span>}
              <div className="muted">{p.title}</div>
              {n.length > 0 && <div>{n.filter((m) => m.status === "approved").length}/{n.length} approved</div>}
              {p.superseded_by && <Badge k="warning">superseded</Badge>}
            </div>
          );
        })}
        <hr />
        <button className="small" style={{ width: "100%", marginBottom: 6 }} onClick={() => call(() => api.post(`/projects/${pid}/suggest-schedules`), "Counted doors/frames listed in schedules (explicit)")}>
          Count doors & frames from schedules</button>
        <button className="small" style={{ width: "100%" }} onClick={async () => {
          const opts = inScope.map((s) => `${s.id}: ${scopeLabel(s)}`);
          const v = await ask({ title: "Explicit quantity or allowance (no drawing)", message: <div className="small">For quantities written in the documents (e.g. "approx. 1,200 SF") or your own allowance. Both are labelled and need a source or reason.</div>,
            fields: [{ name: "scope", label: "Scope item", type: "select", options: opts }, { name: "quantity", label: "Quantity", type: "number", required: true },
              { name: "unit", label: "Unit", type: "select", options: ["SF", "LF", "EA"] }, { name: "basis", label: "Basis", type: "select", options: ["explicit", "allowance"] },
              { name: "note", label: "Source sheet / reason", required: true }] });
          if (!v) return;
          await call(() => api.post(`/projects/${pid}/measurements`, { tool: "manual", scope_item_id: Number(v.scope.split(":")[0]), quantity: Number(v.quantity),
            unit: v.unit, measure_kind: v.unit === "EA" ? "count" : v.unit === "LF" ? "length" : "area", basis: v.basis, basis_note: v.note }), "Added");
        }}>Add explicit qty / allowance</button>
      </div>

      <div>
        {page && (
          <>
            <div className="toolbar">
              {TOOLS.map(([k, l, h]) => (
                <button key={k} className={`small ${tool === k ? "on" : ""}`} title={h} disabled={!!page.superseded_by && k !== ""}
                  onClick={() => { setTool(k); setPts([]); if (k !== "calibrate") setCal(null); }}>{l}</button>
              ))}
              {["polyline", "polygon", "count"].includes(tool) && <button className="small primary" onClick={finish}>Finish ({pts.length})</button>}
              {(pts.length > 0 || cal || draft) && <button className="small" onClick={reset}>Cancel (Esc)</button>}
              <label className="small" style={{ flexDirection: "row", alignItems: "center", marginLeft: 8 }}>
                <input type="checkbox" checked={snapOn} onChange={(e) => setSnapOn(e.target.checked)} disabled={!!page.is_raster} /> snap to linework</label>
              <span style={{ flex: 1 }} />
              <button className="small" disabled={!!page.is_raster || !page.calibrations?.length} title="Find closed room outlines and wall runs for rooms tagged on this sheet"
                onClick={async () => { const r = await call(() => api.post(`/pages/${page.id}/suggest`)); if (r) toast(`${r.created.length} suggestions created – review each one before approving.`); }}>
                Suggest from linework</button>
            </div>
            {page.superseded_by && <div className="notice warning">This sheet is superseded by a later revision – measuring is blocked. Pick the current sheet.</div>}
            {page.is_raster ? <div className="notice info small">Scanned sheet: no vector linework. Calibrate with two dimensions (ideally perpendicular) to detect distortion, then trace manually.</div> : null}
            <PageViewer page={page} tool={tool || undefined} onPoint={onPoint} snap={snap}
              onDouble={() => ["polyline", "polygon"].includes(tool) && finish()}
              status={tool ? TOOLS.find((t) => t[0] === tool)?.[2] : undefined}>
              {(s) => (
                <>
                  {(page.calibrations || []).map((c: Row) => (
                    <g key={c.id}>
                      {c.region && <rect x={c.region[0]} y={c.region[1]} width={c.region[2] - c.region[0]} height={c.region[3] - c.region[1]}
                        fill="none" stroke="#e08a00" strokeDasharray={`${6 / s}`} strokeWidth={1.5 / s} />}
                      <line x1={c.p1[0]} y1={c.p1[1]} x2={c.p2[0]} y2={c.p2[1]} stroke="#e08a00" strokeWidth={3 / s} />
                      {c.check_p1 && <line x1={c.check_p1[0]} y1={c.check_p1[1]} x2={c.check_p2[0]} y2={c.check_p2[1]} stroke="#e08a00" strokeWidth={2 / s} strokeDasharray={`${4 / s}`} />}
                      {c.region && <text x={c.region[0] + 4 / s} y={c.region[1] + 14 / s} fontSize={12 / s} fill="#a35f00">{c.name}</text>}
                    </g>
                  ))}
                  {region && <rect x={region[0]} y={region[1]} width={region[2] - region[0]} height={region[3] - region[1]} fill="rgba(224,138,0,.07)" stroke="#e08a00" strokeWidth={2 / s} />}
                  {pageMeas.map((m) => {
                    const p = (m.points || []) as Pt[];
                    const st = { stroke: color(m), strokeWidth: (m.id === selId ? 4 : 2.2) / s, cursor: "pointer" };
                    const click = (e: React.MouseEvent) => { if (!tool) { e.stopPropagation(); setSelId(m.id); } };
                    if (m.tool === "count") return <g key={m.id} onClick={click}>{p.map((q, i) => <circle key={i} cx={q[0]} cy={q[1]} r={6 / s} fill={color(m)} fillOpacity={0.6} {...st} />)}</g>;
                    if (m.tool === "polygon") return <polygon key={m.id} onClick={click} points={p.map((q) => q.join(",")).join(" ")} fill={color(m)} fillOpacity={m.id === selId ? 0.25 : 0.1} {...st} />;
                    return <polyline key={m.id} onClick={click} points={p.map((q) => q.join(",")).join(" ")} fill="none" {...st} />;
                  })}
                  {pts.length > 0 && (
                    <g>
                      <polyline points={pts.map((q) => q.join(",")).join(" ")} fill="none" stroke="#c8102e" strokeWidth={2 / s} />
                      {pts.map((q, i) => <circle key={i} cx={q[0]} cy={q[1]} r={4 / s} fill="#c8102e" />)}
                    </g>
                  )}
                  {cal && <line x1={cal.p1[0]} y1={cal.p1[1]} x2={cal.p2[0]} y2={cal.p2[1]} stroke="#c8102e" strokeWidth={3 / s} />}
                  {cal?.c2 && <line x1={cal.c1![0]} y1={cal.c1![1]} x2={cal.c2[0]} y2={cal.c2[1]} stroke="#c8102e" strokeWidth={2 / s} strokeDasharray={`${5 / s}`} />}
                  {draft && (draft.tool === "count"
                    ? draft.points.map((q, i) => <circle key={i} cx={q[0]} cy={q[1]} r={6 / s} fill="#c8102e" />)
                    : React.createElement(draft.tool === "polygon" ? "polygon" : "polyline", { points: draft.points.map((q) => q.join(",")).join(" "), fill: draft.tool === "polygon" ? "rgba(200,16,46,.15)" : "none", stroke: "#c8102e", strokeWidth: 3 / s }))}
                </>
              )}
            </PageViewer>
          </>
        )}
      </div>

      <div>
        {cal && page && <CalibrationForm page={page} cal={cal} mid={mid!} region={region} onDone={async (ok) => {
          if (ok) { setRegion(null); setTool(""); }
          setCal(null); await refreshAll();
        }} />}
        {draft && page && <NewMeasurement draft={draft} scope={inScope} onCancel={() => setDraft(null)} onCreate={async (body) => {
          const m = await call(() => api.post(`/projects/${pid}/measurements`, { page_id: page.id, tool: draft.tool, points: draft.points, ...body }));
          if (m) { setDraft(null); setSelId(m.id); }
        }} />}
        {sel && <MeasurementPanel key={sel.id + (sel.status || "")} m={sel} scope={scope} onJump={onJump}
          onSave={(body) => call(() => api.patch(`/measurements/${sel.id}`, body), "Saved")}
          onApprove={() => approve(sel)} onUnapprove={() => call(() => api.post(`/measurements/${sel.id}/unapprove`))}
          onDelete={() => call(() => api.del(`/measurements/${sel.id}`)).then(() => setSelId(null))}
          onClose={() => setSelId(null)} />}
        {page && <div className="card">
          <h3>Scales on this sheet</h3>
          {!(page.calibrations || []).length && <div className="small muted">Not calibrated. The printed scale is never assumed – click "Calibrate" and pick both ends of a known dimension.</div>}
          {(page.calibrations || []).map((c: Row) => (
            <div key={c.id} style={{ borderBottom: "1px solid #eee", padding: "6px 0" }}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <b>{c.name}</b>
                <span><button className="small" onClick={() => call(() => api.del(`/calibrations/${c.id}`))}>Delete</button></span>
              </div>
              <div className="small">{ftin(c.known_length_ft)} from {c.known_source || "picked dimension"} → 1 ft = {(1 / c.ft_per_pt).toFixed(3)} pt
                {c.region ? " · viewport" : " · whole sheet"}</div>
              {c.check_error_pct != null && <div className={`small ${Math.abs(c.check_error_pct) > 2 ? "err" : "good"}`}>Check: {ftin(c.check_known_ft)} measured {ftin(c.check_measured_ft)} ({c.check_error_pct > 0 ? "+" : ""}{c.check_error_pct}%)</div>}
              {c.stated_scale_error_pct != null && <div className="small muted">vs. stated scale: {c.stated_scale_error_pct > 0 ? "+" : ""}{c.stated_scale_error_pct}%</div>}
              {(c.warnings || []).map((w: Row, i: number) => <div key={i} className={`notice ${c.override_reason ? "info" : w.severity}`} style={{ fontSize: 12 }}>{w.message}</div>)}
              {(c.warnings || []).some((w: Row) => w.severity === "blocker") && (
                c.override_reason ? <div className="small">Override: {c.override_reason}</div> :
                  <button className="small" onClick={async () => {
                    const v = await ask({ title: "Use this calibration anyway?", fields: [{ name: "r", label: "Reason (shown in the review)", type: "textarea", required: true }] });
                    if (v) call(() => api.patch(`/calibrations/${c.id}`, { override_reason: v.r }));
                  }}>Override with reason</button>
              )}
            </div>
          ))}
        </div>}
        {page && <div className="card">
          <h3>Measurements on {page.sheet_number}</h3>
          {!pageMeas.length && <div className="small muted">None yet.</div>}
          <table><tbody>
            {pageMeas.map((m) => (
              <tr key={m.id} className={`click ${m.id === selId ? "sel" : ""}`} onClick={() => setSelId(m.id)}>
                <td className="small">{m.label}{(m.problems || []).length ? <div className="err">{m.problems[0]}</div> : null}</td>
                <td className="num small">{m.quantity != null ? `${num(m.quantity, 0)} ${m.unit}` : "–"}</td>
                <td><Badge k={m.status} /></td>
              </tr>
            ))}
          </tbody></table>
        </div>}
        <div className="card">
          <h3>Off-sheet quantities</h3>
          <table><tbody>
            {meas.filter((m) => !m.page_id).map((m) => (
              <tr key={m.id} className={`click ${m.id === selId ? "sel" : ""}`} onClick={() => setSelId(m.id)}>
                <td className="small">{m.label}<div className="muted">{m.basis_note}</div></td>
                <td className="num small">{m.quantity != null ? `${num(m.quantity, 0)} ${m.unit}` : "–"}</td>
                <td><Badge k={m.basis} /> <Badge k={m.status} /></td>
              </tr>
            ))}
          </tbody></table>
        </div>
      </div>
    </div>
  );
}

function CalibrationForm({ page, cal, mid, region, onDone }: { page: Row; cal: { p1: Pt; p2: Pt; c1?: Pt; c2?: Pt }; mid: Pt; region: number[] | null; onDone: (ok: boolean) => void }) {
  const { toast } = useUI();
  const [dims, setDims] = useState<Row[]>([]);
  const [cdims, setCdims] = useState<Row[]>([]);
  const [known, setKnown] = useState("");
  const [src, setSrc] = useState("");
  const [check, setCheck] = useState("");
  const [name, setName] = useState(region ? "Viewport" : "Sheet");
  useEffect(() => { api.get(`/pages/${page.id}/dimensions?x=${mid[0]}&y=${mid[1]}`).then(setDims); }, [mid[0], mid[1]]);
  useEffect(() => {
    if (cal.c1 && cal.c2) api.get(`/pages/${page.id}/dimensions?x=${(cal.c1[0] + cal.c2[0]) / 2}&y=${(cal.c1[1] + cal.c2[1]) / 2}`).then(setCdims);
  }, [cal.c2?.[0]]);
  const parse = (s: string) => {
    const m = s.match(/^\s*(\d+(?:\.\d+)?)\s*(?:'|ft)?\s*-?\s*(?:(\d+(?:\.\d+)?)\s*(?:"|in)?)?\s*$/);
    return m ? Number(m[1]) + (m[2] ? Number(m[2]) / 12 : 0) : NaN;
  };
  const save = async () => {
    const k = parse(known);
    if (!(k > 0)) return toast("Enter the known length, e.g. 80'-0\" or 80 or 11'7\"", true);
    const body: Row = { name, p1: cal.p1, p2: cal.p2, known_length_ft: k, known_source: src, region };
    if (cal.c1 && cal.c2 && check) { body.check_p1 = cal.c1; body.check_p2 = cal.c2; body.check_known_ft = parse(check); }
    try {
      const c = await api.post(`/pages/${page.id}/calibrations`, body);
      const bad = (c.warnings || []).filter((w: Row) => w.severity === "blocker");
      toast(bad.length ? "Saved, but blocked: " + bad[0].message : "Calibration saved", bad.length > 0);
      onDone(true);
    } catch (e: any) { toast(e.message, true); }
  };
  return (
    <div className="card" style={{ borderColor: "#c8102e" }}>
      <h3>Calibrate {region ? "viewport" : "whole sheet"}</h3>
      <div className="small muted">Picked length on sheet: {dist(cal.p1, cal.p2).toFixed(1)} pt</div>
      <label>Name<input value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label>Known length (from a printed dimension)<input autoFocus value={known} onChange={(e) => setKnown(e.target.value)} placeholder={`e.g. 80'-0"`} /></label>
      {dims.length > 0 && <div className="small">Printed dimensions nearby: {dims.map((d, i) => (
        <button key={i} className="link small" style={{ marginRight: 6 }} onClick={() => { setKnown(d.text); setSrc(`${page.sheet_number} dimension ${d.text}`); }}>{d.text}</button>))}</div>}
      <label>Source<input value={src} onChange={(e) => setSrc(e.target.value)} placeholder="sheet + dimension" /></label>
      <h4>Check dimension (recommended)</h4>
      {!cal.c2 ? <div className="small muted">Click both ends of a second printed dimension, ideally perpendicular to the first, to detect distorted scans.</div> : (
        <>
          <label>Known check length<input value={check} onChange={(e) => setCheck(e.target.value)} /></label>
          {cdims.length > 0 && <div className="small">{cdims.map((d, i) => <button key={i} className="link small" style={{ marginRight: 6 }} onClick={() => setCheck(d.text)}>{d.text}</button>)}</div>}
        </>
      )}
      <div className="row" style={{ marginTop: 10 }}>
        <button className="primary" onClick={save}>Save calibration</button>
        <button onClick={() => onDone(false)}>Cancel</button>
      </div>
    </div>
  );
}

function NewMeasurement({ draft, scope, onCreate, onCancel }: { draft: { tool: string; points: Pt[] }; scope: Row[]; onCreate: (b: Row) => void; onCancel: () => void }) {
  const [sid, setSid] = useState("");
  const [kind, setKind] = useState("");
  const si = scope.find((s) => String(s.id) === sid);
  return (
    <div className="card" style={{ borderColor: "#c8102e" }}>
      <h3>New {draft.tool} ({draft.points.length} points)</h3>
      <label>Scope item<select value={sid} onChange={(e) => setSid(e.target.value)}>
        <option value="">– choose –</option>{scope.map((s) => <option key={s.id} value={s.id}>{scopeLabel(s)}</option>)}</select></label>
      <label style={{ marginTop: 6 }}>Measure as<select value={kind} onChange={(e) => setKind(e.target.value)}>
        <option value="">default for {si?.surface || "surface"}</option>{KINDS.map((k) => <option key={k}>{k}</option>)}</select></label>
      <div className="small muted" style={{ margin: "6px 0" }}>Walls: trace the wall run (polyline) or the room outline (polygon perimeter); height comes from the room's verified height.</div>
      <div className="row">
        <button className="primary" disabled={!sid} onClick={() => onCreate({ scope_item_id: Number(sid), ...(kind ? { measure_kind: kind } : {}) })}>Create</button>
        <button onClick={onCancel}>Discard</button>
      </div>
    </div>
  );
}

function MeasurementPanel({ m, scope, onSave, onApprove, onUnapprove, onDelete, onClose, onJump }: {
  m: Row; scope: Row[]; onSave: (b: Row) => void; onApprove: () => void; onUnapprove: () => void; onDelete: () => void; onClose: () => void; onJump: Jump;
}) {
  const [f, setF] = useState<Row>({
    scope_item_id: m.scope_item_id ?? "", measure_kind: m.measure_kind, height_ft: m.height_ft ?? "", height_basis: m.height_basis || "",
    height_source: m.height_source || "", faces_per_unit: m.faces_per_unit ?? 1, sf_per_unit: m.sf_per_unit ?? "", notes: m.notes || "",
    basis: m.basis, basis_note: m.basis_note || "", quantity: m.quantity ?? "", deductions: m.deductions || [], label: m.label,
  });
  const set = (k: string, v: any) => setF({ ...f, [k]: v });
  const n = (v: any) => (v === "" || v == null ? null : Number(v));
  const save = () => onSave({
    ...f, scope_item_id: n(f.scope_item_id), height_ft: n(f.height_ft), faces_per_unit: n(f.faces_per_unit), sf_per_unit: n(f.sf_per_unit),
    deductions: f.deductions.map((d: Row) => ({ ...d, width_ft: Number(d.width_ft), height_ft: Number(d.height_ft), qty: Number(d.qty || 1) })),
    ...(m.tool === "manual" ? { quantity: n(f.quantity) } : { quantity: undefined }),
  });
  const ded = (i: number, k: string, v: any) => set("deductions", f.deductions.map((d: Row, j: number) => (j === i ? { ...d, [k]: v } : d)));
  const isWall = f.measure_kind === "wall_area";
  return (
    <div className="card" style={{ borderColor: color(m) }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h3 style={{ margin: 0 }}>#{m.id} {m.label}</h3><button className="small" onClick={onClose}>×</button>
      </div>
      <div className="row" style={{ margin: "6px 0" }}><Badge k={m.status} /><Badge k={m.basis} /><Badge>{m.tool}</Badge>
        {m.sheet_number && <button className="link small" onClick={() => onJump(m.page_id, null)}>{m.sheet_number} p.{m.pdf_page_number}</button>}</div>
      <div className="big">{m.quantity != null ? `${num(m.quantity, 1)} ${m.unit}` : "unresolved"}</div>
      <dl className="kv small">
        {m.length_ft != null && <><dt>Length</dt><dd>{num(m.length_ft)} ft ({ftin(m.length_ft)})</dd></>}
        {m.perimeter_ft != null && <><dt>Perimeter</dt><dd>{num(m.perimeter_ft)} ft</dd></>}
        {m.area_sf != null && <><dt>Plan / gross area</dt><dd>{num(m.area_sf)} SF</dd></>}
        {m.count != null && <><dt>Count</dt><dd>{m.count} × {m.faces_per_unit} faces</dd></>}
        {isWall && <><dt>Formula</dt><dd>{num(m.length_ft ?? m.perimeter_ft)} LF × {m.height_ft ?? "?"} ft − openings</dd></>}
        {m.duplicate_ok_reason && <><dt>Double-count OK</dt><dd>{m.duplicate_ok_reason}</dd></>}
      </dl>
      {(m.problems || []).map((p: string, i: number) => <div key={i} className="notice blocker small">{p}</div>)}
      <label>Scope item<select value={f.scope_item_id} onChange={(e) => set("scope_item_id", e.target.value)}>
        <option value="">– not linked –</option>{scope.map((s) => <option key={s.id} value={s.id}>{scopeLabel(s)}</option>)}</select></label>
      <div className="grid2" style={{ gap: 6, marginTop: 6 }}>
        <label>Measure as<select value={f.measure_kind} onChange={(e) => set("measure_kind", e.target.value)}>{KINDS.map((k) => <option key={k}>{k}</option>)}</select></label>
        {m.tool === "manual" ? <label>Quantity<input type="number" value={f.quantity} onChange={(e) => set("quantity", e.target.value)} /></label>
          : <label>Label<input value={f.label} onChange={(e) => set("label", e.target.value)} /></label>}
      </div>
      {isWall && (
        <div className="grid2" style={{ gap: 6, marginTop: 6 }}>
          <label>Wall height (ft)<input type="number" value={f.height_ft} onChange={(e) => set("height_ft", e.target.value)} /></label>
          <label>Height basis<select value={f.height_basis} onChange={(e) => set("height_basis", e.target.value)}>
            <option value="">– none –</option><option value="explicit">explicit (from documents)</option><option value="allowance">allowance (estimator)</option></select></label>
          <label style={{ gridColumn: "span 2" }}>Height source / reason<input value={f.height_source} onChange={(e) => set("height_source", e.target.value)} /></label>
        </div>
      )}
      {(m.measure_kind === "count" || m.measure_kind === "length") && (
        <div className="grid2" style={{ gap: 6, marginTop: 6 }}>
          {m.measure_kind === "count" && <label>Faces per unit<input type="number" value={f.faces_per_unit} onChange={(e) => set("faces_per_unit", e.target.value)} /></label>}
          <label>Paintable SF per {m.measure_kind === "count" ? "face" : "LF"}<input type="number" value={f.sf_per_unit} onChange={(e) => set("sf_per_unit", e.target.value)} /></label>
        </div>
      )}
      {(m.tool === "manual" || m.basis !== "calibrated") && (
        <div className="grid2" style={{ gap: 6, marginTop: 6 }}>
          <label>Basis<select value={f.basis} onChange={(e) => set("basis", e.target.value)}>
            {(m.tool === "manual" ? ["explicit", "allowance"] : ["calibrated", "explicit", "allowance"]).map((b) => <option key={b}>{b}</option>)}</select></label>
          <label>Source / reason<input value={f.basis_note} onChange={(e) => set("basis_note", e.target.value)} /></label>
        </div>
      )}
      {["wall_area", "area", "ceiling_area"].includes(f.measure_kind) && (
        <>
          <h4>Openings / deductions</h4>
          {f.deductions.map((d: Row, i: number) => (
            <div key={i} className="row" style={{ gap: 4, marginBottom: 4 }}>
              <input style={{ flex: 1, minWidth: 80 }} value={d.label} placeholder="label" onChange={(e) => ded(i, "label", e.target.value)} />
              <input style={{ width: 52 }} type="number" value={d.width_ft} title="width ft" onChange={(e) => ded(i, "width_ft", e.target.value)} />×
              <input style={{ width: 52 }} type="number" value={d.height_ft} title="height ft" onChange={(e) => ded(i, "height_ft", e.target.value)} />×
              <input style={{ width: 40 }} type="number" value={d.qty} title="qty" onChange={(e) => ded(i, "qty", e.target.value)} />
              <button className="small" onClick={() => set("deductions", f.deductions.filter((_: any, j: number) => j !== i))}>×</button>
            </div>
          ))}
          <button className="small" onClick={() => set("deductions", [...f.deductions, { label: "Opening", width_ft: 3, height_ft: 7, qty: 1 }])}>+ opening</button>
        </>
      )}
      <label style={{ marginTop: 6 }}>Notes<input value={f.notes} onChange={(e) => set("notes", e.target.value)} /></label>
      <div className="row" style={{ marginTop: 10 }}>
        <button onClick={save}>Save</button>
        {m.status === "approved" ? <button onClick={onUnapprove}>Unapprove</button> : <button className="primary" onClick={onApprove}>Approve</button>}
        <span style={{ flex: 1 }} />
        <button className="small" onClick={onDelete}>Delete</button>
      </div>
    </div>
  );
}
