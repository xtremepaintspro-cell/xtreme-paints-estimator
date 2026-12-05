import React, { useEffect, useMemo, useState } from "react";
import { api, Row, SURFACES, num, ftin } from "../api";
import { Badge, SourceLink, useUI } from "../components/ui";
import type { Jump } from "../App";

const COLS: [string, string, number][] = [
  ["room_number", "Room", 50], ["room_name", "Name", 100], ["elevation", "Elev.", 60], ["surface", "Surface", 90],
  ["finish_tag", "Tag", 55], ["substrate", "Substrate", 110], ["prep", "Prep", 120], ["primer", "Primer", 140],
  ["finish_coats", "Coats", 45], ["product", "Product / system", 150], ["manufacturer", "Mfr", 100],
  ["color_name", "Color", 100], ["color_code", "Code", 70], ["sheen", "Sheen", 70], ["notes", "Notes", 160],
];

export default function Scope({ pid, health, onJump }: { pid: number; health: Row; onJump: Jump }) {
  const { ask, toast } = useUI();
  const [items, setItems] = useState<Row[]>([]);
  const [rooms, setRooms] = useState<Row[]>([]);
  const [qs, setQs] = useState<Row[]>([]);
  const [pb, setPb] = useState<Row[]>([]);
  const [view, setView] = useState<"scope" | "colors" | "rooms" | "questions">("scope");
  const [filter, setFilter] = useState("");
  const [issuesOnly, setIssuesOnly] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = () => Promise.all([api.get(`/projects/${pid}/scope`), api.get(`/projects/${pid}/rooms`), api.get(`/projects/${pid}/questions`),
    api.get(`/pricebook?current=true`)]).then(([s, r, q, p]) => { setItems(s); setRooms(r); setQs(q); setPb(p); });
  useEffect(() => { load(); }, [pid]);

  const openIssues = (s: Row) => (s.issues || []).filter((i: Row) => !i.resolved);
  const shown = items.filter((s) => (!issuesOnly || openIssues(s).length) &&
    (!filter || JSON.stringify([s.room_number, s.room_name, s.elevation, s.surface, s.finish_tag, s.alternate, s.color_name]).toLowerCase().includes(filter.toLowerCase())));

  const edit = async (s: Row, field: string, value: any) => {
    if (String(s[field] ?? "") === String(value ?? "")) return;
    const trivial = ["review_status", "primer_product_code", "finish_product_code"].includes(field);
    const iss = openIssues(s);
    let reason = "";
    let resolve: string[] = [];
    if (!trivial) {
      const v = await ask({ title: `Change ${field.replace(/_/g, " ")}`, message: <>
        <div className="small">{s.room_number} {s.room_name} {s.elevation} · {s.surface}</div>
        <div><s className="muted">{String(s[field] ?? "") || "(blank)"}</s> → <b>{String(value) || "(blank)"}</b></div></>,
        fields: [{ name: "reason", label: "Reason (kept in the change history)", type: "textarea", required: true },
          ...(iss.length ? [{ name: "resolve", label: "This change resolves", type: "select" as const, options: ["(nothing)", ...iss.map((i: Row) => i.type)] }] : [])] });
      if (!v) return load();
      reason = v.reason;
      if (v.resolve && v.resolve !== "(nothing)") resolve = [v.resolve];
    }
    const val = field === "finish_coats" ? (value === "" ? null : Number(value)) : field === "in_scope" ? (value ? 1 : 0) : value;
    await api.patch(`/scope/${s.id}`, { changes: { [field]: val }, reason, resolve_issue_types: resolve }).catch((e) => toast(e.message, true));
    load();
  };
  const resolveIssue = async (s: Row, iss: Row) => {
    const v = await ask({ title: "Resolve issue", message: iss.message, fields: [{ name: "reason", label: "Resolution (what the GC answered, or what you decided and why)", type: "textarea", required: true }] });
    if (!v) return;
    await api.patch(`/scope/${s.id}`, { changes: { review_status: "confirmed" }, reason: v.reason, resolve_issue_types: [iss.type] })
      .catch((e) => toast(e.message, true));
    // review_status may already be confirmed – then fall back to an explicit notes append so the resolution is recorded
    load();
  };
  const history = async (s: Row) => {
    const h = await api.get(`/scope/${s.id}/history`);
    await ask({ title: "Change history", ok: "Close", fields: [], message: h.length ? (
      <table><thead><tr><th>When</th><th>Field</th><th>From → to</th><th>Reason</th></tr></thead><tbody>
        {h.map((e: Row) => <tr key={e.id}><td className="small">{e.edited_at.slice(0, 16).replace("T", " ")}</td><td>{e.field}</td><td className="small">{e.old_value} → <b>{e.new_value}</b></td><td className="small">{e.reason}</td></tr>)}
      </tbody></table>) : "No edits yet." });
  };
  const addItem = async () => {
    const v = await ask({ title: "Add scope item", fields: [
      { name: "surface", label: "Surface", type: "select", options: SURFACES }, { name: "room_number", label: "Room number" },
      { name: "room_name", label: "Room name" }, { name: "elevation", label: "Elevation / location" }, { name: "finish_tag", label: "Finish tag" },
      { name: "product", label: "Product" }, { name: "color_name", label: "Color" }, { name: "sheen", label: "Sheen" },
      { name: "reason", label: "Why is this added? (source)", required: true }] });
    if (!v) return;
    await api.post(`/projects/${pid}/scope`, v).catch((e) => toast(e.message, true));
    load();
  };
  const setHeight = async (r: Row) => {
    const v = await ask({ title: `Ceiling / wall height – room ${r.number} ${r.name}`, message:
      <div className="small">Use <b>explicit</b> only for a height printed in the documents (cite the sheet). Use <b>allowance</b> for your own assumption – it is labelled as an allowance everywhere, including the proposal review.</div>,
      fields: [{ name: "h", label: "Height (feet, decimal)", type: "number", value: r.ceiling_height_ft ?? "", required: true },
        { name: "basis", label: "Basis", type: "select", options: ["explicit", "allowance"], value: r.height_basis || "explicit" },
        { name: "src", label: "Source sheet / reason", required: true, value: r.height_source }] });
    if (!v) return;
    await api.patch(`/rooms/${r.id}`, { ceiling_height_ft: Number(v.h), height_basis: v.basis, height_source: v.src }).catch((e) => toast(e.message, true));
    load();
  };
  const runAI = async () => {
    setBusy(true);
    try {
      const r = await api.post(`/projects/${pid}/ai/interpret`, {});
      toast(`Claude proposed ${r.items} items and ${r.issues} issues from ${r.pages} pages – review them (marked "needs review").`);
      load();
    } catch (e: any) { toast(e.message, true); }
    setBusy(false);
  };
  const reprocess = async () => {
    setBusy(true);
    await api.post(`/projects/${pid}/reprocess`).catch((e) => toast(e.message, true));
    await load(); setBusy(false); toast("Re-extracted. Your corrected fields were kept.");
  };

  const colors = useMemo(() => {
    const m = new Map<string, Row>();
    items.filter((s) => s.in_scope && s.finish_tag).forEach((s) => {
      const k = `${s.finish_tag}|${s.color_code}|${s.sheen}|${s.alternate}`;
      const e = m.get(k) || { ...s, where: [] as string[] };
      e.where.push(s.room_number || s.elevation);
      m.set(k, e);
    });
    return [...m.values()].sort((a, b) => a.finish_tag.localeCompare(b.finish_tag));
  }, [items]);
  const mats = (cats: string[]) => pb.filter((p) => p.record_type === "material" && cats.includes(p.category));
  const nIssues = items.reduce((n, s) => n + openIssues(s).length, 0);
  const openQ = qs.filter((q) => q.status === "open");

  return (
    <>
      <div className="row" style={{ marginBottom: 12 }}>
        <button className={view === "scope" ? "on" : ""} onClick={() => setView("scope")}>Scope items ({items.length})</button>
        <button className={view === "colors" ? "on" : ""} onClick={() => setView("colors")}>Color schedule ({colors.length})</button>
        <button className={view === "rooms" ? "on" : ""} onClick={() => setView("rooms")}>Rooms & heights ({rooms.length})</button>
        <button className={view === "questions" ? "on" : ""} onClick={() => setView("questions")}>GC questions ({openQ.length})</button>
        <span style={{ flex: 1 }} />
        <button onClick={reprocess} disabled={busy}>Re-extract from documents</button>
        <button onClick={runAI} disabled={busy || !health.ai_enabled} title={health.ai_enabled ? "Ask Claude to read schedules, notes and callouts" : "Add ANTHROPIC_API_KEY to backend/.env to enable"}>
          {busy ? "Working…" : "Interpret with Claude"}</button>
      </div>
      {view === "scope" && (
        <div className="card">
          <div className="row" style={{ marginBottom: 8 }}>
            <input placeholder="Filter (room, tag, surface, color)…" value={filter} onChange={(e) => setFilter(e.target.value)} />
            <label style={{ flexDirection: "row", alignItems: "center" }}><input type="checkbox" checked={issuesOnly} onChange={(e) => setIssuesOnly(e.target.checked)} /> Only items with open issues ({nIssues})</label>
            <span style={{ flex: 1 }} /><button onClick={addItem}>Add item</button>
          </div>
          <div className="small muted" style={{ marginBottom: 6 }}>Click a cell to correct it. Every change needs a reason, is logged, and is locked against re-extraction.</div>
          <div className="scroll" style={{ maxHeight: "calc(100vh - 260px)" }}>
            <table style={{ minWidth: 2100 }}>
              <thead><tr><th>In</th><th>Status</th>{COLS.map(([k, l]) => <th key={k}>{l}</th>)}<th>Priced as (finish / primer)</th><th>Alt</th><th>Qty</th><th>Source</th><th>Issues</th><th /></tr></thead>
              <tbody>
                {shown.map((s) => (
                  <tr key={s.id} className={s.in_scope ? "" : "dim"}>
                    <td><input type="checkbox" checked={!!s.in_scope} onChange={(e) => edit(s, "in_scope", e.target.checked)} title={s.responsibility || ""} /></td>
                    <td><select value={s.review_status} onChange={(e) => edit(s, "review_status", e.target.value)} className="small">
                      {["needs review", "confirmed", "stale"].map((o) => <option key={o}>{o}</option>)}</select>
                      {s.origin === "ai" && <div><Badge k="suggested">AI</Badge></div>}
                      {s.responsibility && !/painting/i.test(s.responsibility) && <div><Badge k="warning">{s.responsibility}</Badge></div>}</td>
                    {COLS.map(([k, , w]) => (
                      <td key={k} style={{ minWidth: w }}>
                        {k === "surface" ? (
                          <select className="small" value={s.surface} onChange={(e) => edit(s, k, e.target.value)}>{SURFACES.map((o) => <option key={o}>{o}</option>)}</select>
                        ) : (
                          <input className="cell" defaultValue={s[k] ?? ""} key={`${s.id}-${k}-${s[k]}`} onBlur={(e) => edit(s, k, e.target.value)}
                            onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
                            style={(s.locked_fields || []).includes(k) ? { fontWeight: 600 } : undefined} title={(s.locked_fields || []).includes(k) ? "Corrected by estimator" : ""} />
                        )}
                      </td>
                    ))}
                    <td style={{ minWidth: 200 }}>
                      <select className="small" value={s.finish_product_code || ""} onChange={(e) => edit(s, "finish_product_code", e.target.value)} style={{ maxWidth: 190 }}>
                        <option value="">– finish not matched –</option>{mats(["finish", "specialty"]).map((m) => <option key={m.id} value={m.code}>{m.code}</option>)}</select>
                      <select className="small" value={s.primer_product_code || ""} onChange={(e) => edit(s, "primer_product_code", e.target.value)} style={{ maxWidth: 190 }}>
                        <option value="">– no primer –</option>{mats(["primer", "block_filler"]).map((m) => <option key={m.id} value={m.code}>{m.code}</option>)}</select>
                    </td>
                    <td>{s.alternate && <Badge k="info">{s.alternate}</Badge>}</td>
                    <td className="num">{s.approved_qty != null ? `${num(s.approved_qty, 0)} ${s.qty_unit}` : <span className="muted">–</span>}
                      {s.open_measurements ? <div className="small warn">{s.open_measurements} unapproved</div> : null}</td>
                    <td>{(s.sources || []).map((src: Row, i: number) => <div key={i}><SourceLink src={src} onJump={onJump} /></div>)}</td>
                    <td style={{ minWidth: 340 }}>
                      {(s.issues || []).map((iss: Row, i: number) => (
                        <div key={i} className={`small ${iss.resolved ? "muted" : iss.type === "conflict" ? "err" : "warn"}`} style={{ marginBottom: 3 }}>
                          {iss.resolved ? "✓ " : "● "}{iss.message}
                          {!iss.resolved && <> <button className="link small" onClick={() => resolveIssue(s, iss)}>resolve</button></>}
                        </div>
                      ))}
                    </td>
                    <td><button className="small" onClick={() => history(s)}>History</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      {view === "colors" && (
        <div className="card">
          <h3>Paint & color schedule</h3>
          <table>
            <thead><tr><th>Tag</th><th>Manufacturer</th><th>Product</th><th>Color</th><th>Code</th><th>Sheen</th><th>Primer</th><th>Coats</th><th>Used at</th><th>Alt</th></tr></thead>
            <tbody>{colors.map((c, i) => (
              <tr key={i}><td><b>{c.finish_tag}</b></td><td>{c.manufacturer}</td><td>{c.product}</td>
                <td>{c.color_name || <span className="err">not specified</span>}</td><td>{c.color_code}</td><td>{c.sheen}</td><td className="small">{c.primer}</td>
                <td>{c.finish_coats}</td><td className="small">{[...new Set(c.where)].join(", ")}</td><td>{c.alternate}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {view === "rooms" && (
        <div className="card">
          <h3>Rooms & verified heights</h3>
          <div className="small muted" style={{ marginBottom: 8 }}>Wall area = wall length × verified height − openings. A room without a height cannot be approved until you cite a height or enter a labelled allowance.</div>
          <table>
            <thead><tr><th>Room</th><th>Name</th><th className="num">Height</th><th>Basis</th><th>Source</th><th className="num">Schedule area</th><th /></tr></thead>
            <tbody>{rooms.map((r) => (
              <tr key={r.id}><td><b>{r.number}</b></td><td>{r.name}</td>
                <td className="num">{r.ceiling_height_ft != null ? ftin(r.ceiling_height_ft) : <span className="err">missing</span>}</td>
                <td>{r.height_basis && <Badge k={r.height_basis} />}</td><td className="small">{r.height_source}</td>
                <td className="num">{r.schedule_area_sf ? `${num(r.schedule_area_sf, 0)} SF` : ""}</td>
                <td><button className="small" onClick={() => setHeight(r)}>Set height</button></td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {view === "questions" && (
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
            <h3 style={{ margin: 0 }}>Questions for the GC</h3>
            <div className="row">
              <button onClick={async () => {
                const v = await ask({ title: "Add question", fields: [{ name: "question", label: "Question", type: "textarea", required: true }, { name: "reference", label: "Sheet reference" }] });
                if (v) { await api.post(`/projects/${pid}/questions`, v); load(); }
              }}>Add question</button>
              <a href={`/api/projects/${pid}/questions.csv`}><button className="primary">Export open questions (CSV)</button></a>
            </div>
          </div>
          <table>
            <thead><tr><th>#</th><th>Question</th><th>Reference</th><th>Status</th><th>Answer</th></tr></thead>
            <tbody>{qs.map((q, i) => (
              <tr key={q.id} className={q.status !== "open" ? "dim" : ""}><td>{i + 1}</td><td>{q.question}{q.auto ? <span className="small muted"> (auto)</span> : null}</td>
                <td className="small">{q.reference}</td>
                <td><select className="small" value={q.status} onChange={async (e) => { await api.patch(`/questions/${q.id}`, { status: e.target.value }); load(); }}>
                  {["open", "answered", "withdrawn"].map((o) => <option key={o}>{o}</option>)}</select></td>
                <td><input className="cell" defaultValue={q.answer} onBlur={async (e) => { if (e.target.value !== q.answer) { await api.patch(`/questions/${q.id}`, { answer: e.target.value }); load(); } }} /></td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </>
  );
}
