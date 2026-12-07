import React, { useEffect, useMemo, useRef, useState } from "react";
import { api, Row, num, ftin, scopeLabel, SURFACES } from "../api";
import { Badge, useUI } from "../components/ui";
import PageViewer, { Pt } from "../components/PageViewer";
import type { Jump } from "../App";
const View3D = React.lazy(() => import("../components/View3D"));

const TOOLS: [string, string, string][] = [
  ["", "Pan", "Drag to pan, wheel to zoom. Click a measurement or highlight to select it."],
  ["edit", "Edit points", "Drag a corner to move it, click a corner then Delete to remove it, drag a + to add a corner"],
  ["region", "Viewport", "Two clicks: box around one view so it can have its own scale"],
  ["calibrate", "Calibrate", "Click both ends of a printed dimension, then optionally a second (check) dimension"],
  ["line", "Line", "Two clicks"],
  ["polyline", "Polyline", "Click points, double-click or Finish to end (wall runs, trim)"],
  ["polygon", "Polygon", "Click corners, double-click or Finish to close (rooms, ceilings, elevations)"],
  ["count", "Count", "Click each item, then Finish (doors, frames)"],
  ["room", "Whole room", "Click each room corner, then Finish. Then click each door in the room (optional) and Finish again: walls, ceiling, base, doors and frames in one step"],
  ["doors", "Doors & frames", "Click each door, then Finish: counts doors and their frames together"],
  ["hl-rect", "Highlight box", "Two clicks: colored box with a label (notes only, not priced)"],
  ["hl-poly", "Highlight area", "Click corners, double-click or Finish: colored area with a label (notes only)"],
];
const KINDS = ["wall_area", "ceiling_area", "area", "length", "count"];
const COMMON_SCALES = ["1/16\" = 1'-0\"", "3/32\" = 1'-0\"", "1/8\" = 1'-0\"", "3/16\" = 1'-0\"", "1/4\" = 1'-0\"", "3/8\" = 1'-0\"",
  "1/2\" = 1'-0\"", "3/4\" = 1'-0\"", "1\" = 1'-0\"", "1 1/2\" = 1'-0\"", "1\" = 10'", "1\" = 20'", "1\" = 30'", "1\" = 40'"];
const HL_COLORS = ["#ffd400", "#ff6b00", "#e0004d", "#9b30d9", "#1f6fff", "#00a86b", "#7a7a7a"];
const dist = (a: Pt, b: Pt) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const statusColor = (m: Row) => (m.status === "approved" ? "#1d7a3a" : m.status === "suggested" ? "#7b3fc4" : "#1f5fbf");
const mColor = (m: Row) => m.color || statusColor(m);
const ptsStr = (p: Pt[]) => p.map((q) => q.join(",")).join(" ");
const rectPts = (p: Pt[]): Pt[] => [p[0], [p[1][0], p[0][1]], p[1], [p[0][0], p[1][1]]];
const markupPts = (k: Row): Pt[] => (k.kind === "rect" && k.points.length === 2 ? rectPts(k.points) : k.points);

function anchor(m: Row): Pt | null {
  const p = (m.points || []) as Pt[];
  if (!p.length) return null;
  if (m.tool === "count") return p[0];
  if (m.tool === "polygon") return [p.reduce((a, q) => a + q[0], 0) / p.length, p.reduce((a, q) => a + q[1], 0) / p.length];
  const i = Math.max(0, Math.floor((p.length - 1) / 2));
  const b = p[Math.min(i + 1, p.length - 1)];
  return [(p[i][0] + b[0]) / 2, (p[i][1] + b[1]) / 2];
}

function Label({ at, text, size, color, s }: { at: Pt; text: string; size: number; color: string; s: number }) {
  const fs = size / s;
  const w = text.length * fs * 0.58 + fs * 0.8;
  return (
    <g pointerEvents="none">
      <rect x={at[0] - w / 2} y={at[1] - fs * 0.75} width={w} height={fs * 1.5} rx={fs * 0.3} fill="rgba(255,255,255,.92)" stroke={color} strokeWidth={1.2 / s} />
      <text x={at[0]} y={at[1] + fs * 0.35} fontSize={fs} fontWeight={700} textAnchor="middle" fill={color} fontFamily="Segoe UI, Arial">{text}</text>
    </g>
  );
}

type Undo = { label: string; run: () => Promise<any> };

export default function Takeoff({ pid, onJump }: { pid: number; onJump: Jump }) {
  const { ask, toast } = useUI();
  const [pages, setPages] = useState<Row[]>([]);
  const [page, setPage] = useState<Row | null>(null);
  const [meas, setMeas] = useState<Row[]>([]);
  const [marks, setMarks] = useState<Row[]>([]);
  const [scope, setScope] = useState<Row[]>([]);
  const [tool, setTool] = useState("");
  const [pts, setPts] = useState<Pt[]>([]);
  const [region, setRegion] = useState<number[] | null>(null);
  const [cal, setCal] = useState<{ mode: "pick" | "typed"; p1?: Pt; p2?: Pt; c1?: Pt; c2?: Pt } | null>(null);
  const [draft, setDraft] = useState<{ tool: string; points: Pt[] } | null>(null);
  const [selId, setSelId] = useState<number | null>(null);
  const [selMark, setSelMark] = useState<number | null>(null);
  const [snapOn, setSnapOn] = useState(true);
  const [vectors, setVectors] = useState<number[][]>([]);
  const [showAll, setShowAll] = useState(false);
  const [sheetView, setSheetView] = useState<"thumbs" | "list">("thumbs");
  const [labelsOn, setLabelsOn] = useState(true);
  const [labelSize, setLabelSize] = useState(13);
  const [hlColor, setHlColor] = useState(HL_COLORS[0]);
  const [editPts, setEditPts] = useState<Pt[] | null>(null);
  const [vtx, setVtx] = useState<number | null>(null);
  const dragIdx = useRef<number | null>(null);
  const [undo, setUndo] = useState<Undo[]>([]);
  const [totalsBy, setTotalsBy] = useState<"room" | "tag" | "surface">("room");
  const [room, setRoom] = useState<{ mode: "room" | "doors"; outline: Pt[]; doors: Pt[]; phase: "doors" | "form" } | null>(null);
  const [rooms, setRooms] = useState<Row[]>([]);
  const [view3d, setView3d] = useState(false);

  const loadPages = () => api.get(`/projects/${pid}/pages`).then(setPages);
  const loadMeas = () => api.get(`/projects/${pid}/measurements`).then(setMeas);
  const loadMarks = () => api.get(`/projects/${pid}/markups`).then(setMarks);
  const loadPage = (id: number) => api.get(`/pages/${id}`).then(setPage);
  useEffect(() => {
    loadPages(); loadMeas(); loadMarks(); api.get(`/projects/${pid}/scope`).then(setScope); api.get(`/projects/${pid}/rooms`).then(setRooms);
  }, [pid]);
  useEffect(() => {
    if (!page && pages.length) {
      const first = pages.find((p) => !p.superseded_by && !p.duplicate_of && (p.doc_types || []).includes("floor_plans")) || pages[0];
      loadPage(first.id);
    }
  }, [pages]);
  useEffect(() => {
    setVectors([]); reset(); setSelMark(null);
    if (page && !page.is_raster && snapOn) api.get(`/pages/${page.id}/vectors`).then((v) => setVectors(v.segments || []));
  }, [page?.id, snapOn]);

  const reset = () => { setPts([]); setCal(null); setDraft(null); setRoom(null); };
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

  const pageMeas = meas.filter((m) => m.page_id === page?.id);
  const pageMarks = marks.filter((k) => k.page_id === page?.id);
  const sel = meas.find((m) => m.id === selId) || null;
  const mark = marks.find((k) => k.id === selMark) || null;
  const inScope = scope.filter((s) => s.in_scope);
  useEffect(() => { setEditPts(null); setVtx(null); }, [selId]);

  // ---------------------------------------------------------------- actions with undo
  const refreshAll = async () => {
    await Promise.all([loadMeas(), loadMarks(), page && loadPage(page.id), api.get(`/projects/${pid}/scope`).then(setScope)]);
  };
  const pushUndo = (label: string, run: () => Promise<any>) => setUndo((u) => [...u.slice(-49), { label, run }]);
  const call = async (fn: () => Promise<any>, ok?: string) => {
    try { const r = await fn(); if (ok) toast(ok); await refreshAll(); return r; } catch (e: any) { toast(e.message, true); return null; }
  };
  const doUndo = async () => {
    if (pts.length) { setPts((p) => p.slice(0, -1)); return; }
    if (room?.phase === "doors" && room.doors.length) { setRoom({ ...room, doors: room.doors.slice(0, -1) }); return; }
    if (cal || draft || room) { reset(); return; }
    const last = undo[undo.length - 1];
    if (!last) return toast("Nothing to undo");
    setUndo((u) => u.slice(0, -1));
    await call(last.run, `Undone: ${last.label}`);
  };
  const MEAS_KEEP = ["page_id", "scope_item_id", "tool", "points", "measure_kind", "label", "height_ft", "height_source", "height_basis",
    "deductions", "faces_per_unit", "sf_per_unit", "quantity", "unit", "basis", "basis_note", "notes", "source_ref", "segment_heights", "color", "calibration_id"];
  const copyMeas = (m: Row) => Object.fromEntries(MEAS_KEEP.filter((k) => k in m).map((k) => [k, m[k]]));

  const createMeasurement = async (body: Row) => {
    const m = await call(() => api.post(`/projects/${pid}/measurements`, body));
    if (m) { pushUndo("new measurement", () => api.del(`/measurements/${m.id}`)); setSelId(m.id); }
    return m;
  };
  const patchMeasurement = async (m: Row, body: Row, label = "edit") => {
    const before = Object.fromEntries(Object.keys(body).map((k) => [k, m[k]]));
    const wasApproved = m.status === "approved";
    const r = await call(() => api.patch(`/measurements/${m.id}`, body), label === "edit" ? "Saved" : undefined);
    if (r) pushUndo(label, async () => {
      await api.patch(`/measurements/${m.id}`, before);
      if (wasApproved) await api.post(`/measurements/${m.id}/approve`, { duplicate_ok_reason: m.duplicate_ok_reason || null }).catch(() => null);
    });
    return r;
  };
  const deleteMeasurement = async (m: Row) => {
    const r = await call(() => api.del(`/measurements/${m.id}`), "Deleted");
    if (r) { pushUndo("delete measurement", () => api.post(`/projects/${pid}/measurements`, copyMeas(m))); setSelId(null); }
  };
  const approve = async (m: Row) => {
    const ok = async (reason?: string) => {
      await api.post(`/measurements/${m.id}/approve`, reason ? { duplicate_ok_reason: reason } : {});
      pushUndo("approve", () => api.post(`/measurements/${m.id}/unapprove`));
    };
    try { await ok(); toast("Approved"); }
    catch (e: any) {
      if (e.message.includes("double count")) {
        const v = await ask({ title: "Possible double count", message: <div className="notice warning">{e.message}</div>,
          fields: [{ name: "r", label: "Why is this not a double count?", type: "textarea", required: true }], ok: "Approve anyway" });
        if (v) await ok(v.r).then(() => toast("Approved with reason")).catch((x) => toast(x.message, true));
      } else toast(e.message, true);
    }
    refreshAll();
  };
  const unapprove = async (m: Row) => {
    const r = await call(() => api.post(`/measurements/${m.id}/unapprove`));
    if (r) pushUndo("unapprove", () => api.post(`/measurements/${m.id}/approve`, { duplicate_ok_reason: m.duplicate_ok_reason || null }));
  };
  const addCalibration = async (body: Row) => {
    const c = await api.post(`/pages/${page!.id}/calibrations`, body);
    pushUndo("calibration", () => api.del(`/calibrations/${c.id}`));
    return c;
  };
  const deleteCalibration = async (c: Row) => {
    const r = await call(() => api.del(`/calibrations/${c.id}`), "Calibration deleted");
    if (r) pushUndo("delete calibration", () => api.post(`/pages/${c.page_id}/calibrations`, {
      name: c.name, region: c.region, known_source: c.known_source, override_reason: c.override_reason,
      ...(c.typed_scale ? { typed_scale: c.typed_scale } : { p1: c.p1, p2: c.p2, known_length_ft: c.known_length_ft }),
      ...(c.check_p1 ? { check_p1: c.check_p1, check_p2: c.check_p2, check_known_ft: c.check_known_ft } : {}),
    }));
  };
  const createRoom = async (body: Row) => {
    const r = await call(() => api.post(`/projects/${pid}/room-takeoff`, { page_id: page!.id, ...body }), undefined);
    if (!r) return;
    toast(`${r.created.length} measurement${r.created.length === 1 ? "" : "s"} created – review and approve each one`);
    pushUndo(room?.mode === "doors" ? "doors & frames" : "whole room", async () => {
      for (const i of r.created) await api.del(`/measurements/${i}`);
      for (const i of r.scope_created) await api.del(`/scope/${i}`);
    });
    setRoom(null); setSelId(r.created[0] ?? null); setSelMark(null);
  };
  const createWithScope = async (body: Row, ns?: Row) => {
    if (!ns) return createMeasurement(body);
    const si = await call(() => api.post(`/projects/${pid}/scope`, { ...ns, finish_coats: ns.finish_coats === "" ? null : ns.finish_coats, reason: "Added from the Takeoff tab" }));
    if (!si) return null;
    const m = await call(() => api.post(`/projects/${pid}/measurements`, { ...body, scope_item_id: si.id }));
    if (m) { pushUndo("new measurement", async () => { await api.del(`/measurements/${m.id}`); await api.del(`/scope/${si.id}`); }); setSelId(m.id); }
    else await api.del(`/scope/${si.id}`).catch(() => null);
    return m;
  };
  const createdBatch = (label: string, ids: number[]) => ids.length && pushUndo(label, () => Promise.all(ids.map((i) => api.del(`/measurements/${i}`))));
  const createMarkup = async (kind: string, points: Pt[]) => {
    const v = await ask({ title: "Highlight", message: <div className="small">Highlights are notes on the drawing. They never change quantities or price.</div>,
      fields: [{ name: "label", label: "Label", required: true }, { name: "note", label: "Note (optional)" },
        { name: "color", label: "Color", type: "select", options: HL_COLORS, value: hlColor }] });
    if (!v) return;
    setHlColor(v.color);
    const k = await call(() => api.post(`/projects/${pid}/markups`, { page_id: page!.id, kind, points, color: v.color, label: v.label, note: v.note }));
    if (k) { pushUndo("highlight", () => api.del(`/markups/${k.id}`)); setSelMark(k.id); setSelId(null); }
  };
  const patchMarkup = async (k: Row, body: Row) => {
    const before = Object.fromEntries(Object.keys(body).map((x) => [x, k[x]]));
    const r = await call(() => api.patch(`/markups/${k.id}`, body));
    if (r) pushUndo("edit highlight", () => api.patch(`/markups/${k.id}`, before));
  };
  const deleteMarkup = async (k: Row) => {
    const r = await call(() => api.del(`/markups/${k.id}`), "Highlight deleted");
    if (r) { pushUndo("delete highlight", () => api.post(`/projects/${pid}/markups`, { page_id: k.page_id, kind: k.kind, points: k.points, color: k.color, label: k.label, note: k.note })); setSelMark(null); }
  };

  // ---------------------------------------------------------------- drawing
  const onPoint = (p: Pt) => {
    if (tool === "region" || tool === "hl-rect") {
      const n = [...pts, p];
      if (n.length < 2) return setPts(n);
      setPts([]);
      if (tool === "hl-rect") return createMarkup("rect", [[Math.min(n[0][0], n[1][0]), Math.min(n[0][1], n[1][1])], [Math.max(n[0][0], n[1][0]), Math.max(n[0][1], n[1][1])]]);
      setRegion([Math.min(n[0][0], n[1][0]), Math.min(n[0][1], n[1][1]), Math.max(n[0][0], n[1][0]), Math.max(n[0][1], n[1][1])]);
      setTool("calibrate"); setCal({ mode: "pick" });
      toast("Viewport set. Now calibrate inside it: pick a dimension or type the scale.");
      return;
    }
    if (tool === "calibrate") {
      const c = cal || { mode: "pick" as const };
      const n = [...pts, p];
      if (n.length < 2) return setPts(n);
      setPts([]);
      if (c.mode === "pick" && !c.p2) setCal({ ...c, p1: n[0], p2: n[1] });
      else if (!c.c2) setCal({ ...c, c1: n[0], c2: n[1] });
      return;
    }
    if (tool === "edit" || !tool) return;
    if (tool === "room" && room?.phase === "doors") { setRoom({ ...room, doors: [...room.doors, p] }); return; }
    if ((tool === "room" || tool === "doors") && room?.phase === "form") return;
    const n = [...pts, p];
    if (tool === "line" && n.length === 2) { setDraft({ tool, points: n }); setPts([]); return; }
    setPts(n);
  };
  const finish = () => {
    const clean = pts.filter((p, i) => i === 0 || dist(p, pts[i - 1]) > 0.5);
    if (tool === "hl-poly") { if (clean.length >= 3) { setPts([]); createMarkup("polygon", clean); } return; }
    if (tool === "room") {
      if (room?.phase === "doors") { setRoom({ ...room, phase: "form" }); return; }
      if (room) return;
      if (clean.length < 3) return toast("Click at least 3 room corners first", true);
      setRoom({ mode: "room", outline: clean, doors: [], phase: "doors" }); setPts([]);
      toast("Outline done. Now click each door in this room, then Finish – or Finish now if there are none.");
      return;
    }
    if (tool === "doors") {
      if (!clean.length || room) return;
      setRoom({ mode: "doors", outline: [], doors: clean, phase: "form" }); setPts([]);
      return;
    }
    const need = tool === "polygon" ? 3 : tool === "count" ? 1 : 2;
    if (clean.length < need) return;
    setDraft({ tool, points: clean }); setPts([]);
  };
  // edit-points handles
  const curPts: Pt[] = editPts || ((sel?.points || []) as Pt[]);
  const closed = sel?.tool === "polygon";
  const mids: Pt[] = sel && sel.tool !== "count" ? curPts.slice(0, closed ? undefined : -1).map((a, i) => {
    const b = curPts[(i + 1) % curPts.length];
    return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] as Pt;
  }) : [];
  const onDragStart = (p: Pt, s: number) => {
    if (tool !== "edit" || !sel || sel.page_id !== page?.id || !curPts.length) return false;
    const r = 9 / s;
    const vi = curPts.findIndex((q) => dist(q, p) < r);
    if (vi >= 0) { dragIdx.current = vi; setVtx(vi); setEditPts([...curPts]); return true; }
    const mi = mids.findIndex((q) => dist(q, p) < r);
    if (mi >= 0) {
      const n = [...curPts]; n.splice(mi + 1, 0, mids[mi]);
      dragIdx.current = mi + 1; setVtx(mi + 1); setEditPts(n); return true;
    }
    return false;
  };
  const onDragMove = (p: Pt) => {
    const i = dragIdx.current;
    if (i == null) return;
    setEditPts((e) => { const n = [...(e || curPts)]; n[i] = p; return n; });
  };
  const onDragEnd = async (p: Pt, moved: boolean) => {
    const i = dragIdx.current;
    dragIdx.current = null;
    if (i == null || !sel) return;
    const n = [...(editPts || curPts)];
    const inserted = n.length !== (sel.points || []).length;
    if (moved) n[i] = p;
    if (!moved && !inserted) { setEditPts(null); return; }   // plain click = select corner
    await patchMeasurement(sel, { points: n }, inserted ? "add corner" : "move corner");
    setEditPts(null);
  };
  const deleteVertex = async () => {
    if (!sel || vtx == null) return;
    const min = sel.tool === "polygon" ? 3 : sel.tool === "count" ? 1 : 2;
    if ((sel.points || []).length <= min) return toast(`A ${sel.tool} needs at least ${min} point(s). Delete the measurement instead.`, true);
    const n = (sel.points as Pt[]).filter((_, i) => i !== vtx);
    setVtx(null);
    await patchMeasurement(sel, { points: n }, "delete corner");
  };
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const t = (e.target as HTMLElement).tagName;
      if (t === "INPUT" || t === "TEXTAREA" || t === "SELECT") return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); doUndo(); return; }
      if (e.key === "Escape") { reset(); setVtx(null); }
      if (e.key === "Enter") finish();
      if ((e.key === "Delete" || e.key === "Backspace") && tool === "edit" && vtx != null) { e.preventDefault(); deleteVertex(); return; }
      if (e.key === "Backspace") setPts((p) => p.slice(0, -1));
    };
    addEventListener("keydown", k);
    return () => removeEventListener("keydown", k);
  });

  // ---------------------------------------------------------------- totals
  const totals = useMemo(() => {
    const g = new Map<string, { key: string; units: Record<string, { ok: number; pend: number }>; n: number }>();
    for (const m of meas) {
      if (m.quantity == null) continue;
      const key = totalsBy === "room" ? (m.room_number ? `${m.room_number}` : "(exterior / no room)") :
        totalsBy === "tag" ? (m.finish_tag || "(no tag)") + (m.alternate ? ` ${m.alternate}` : "") : String(m.surface || "?").replace("_", " ");
      const e = g.get(key) || { key, units: {}, n: 0 };
      const u = (e.units[m.unit] ||= { ok: 0, pend: 0 });
      if (m.status === "approved") u.ok += m.quantity; else u.pend += m.quantity;
      e.n++;
      g.set(key, e);
    }
    return [...g.values()].sort((a, b) => a.key.localeCompare(b.key, undefined, { numeric: true }));
  }, [meas, totalsBy]);

  if (!pages.length) return <div className="card empty">Upload drawings in the Documents tab first.</div>;
  const listed = pages.filter((p) => showAll || (!p.superseded_by && !p.duplicate_of && ((p.doc_types || []).some((t: string) =>
    ["floor_plans", "exterior_elevations", "reflected_ceiling_plans", "details"].includes(t)) || p.is_raster)));
  const qtyText = (m: Row) => `${[m.room_number, m.finish_tag].filter(Boolean).join(" ")}${m.room_number || m.finish_tag ? " · " : ""}${m.quantity != null ? `${num(m.quantity, 0)} ${m.unit}` : "?"}`;
  const drawing = pts.length > 0 || !!cal || !!draft || !!room;

  return (
    <div className="takeoff" style={{ gridTemplateColumns: sheetView === "thumbs" ? "250px 1fr 370px" : "220px 1fr 370px" }}>
      <div className="card" style={{ padding: 8, maxHeight: "calc(100vh - 140px)", overflow: "auto" }}>
        <div className="row" style={{ justifyContent: "space-between", padding: "0 4px 6px" }}>
          <h3 style={{ margin: 0 }}>Sheets</h3>
          <span><button className={`small ${sheetView === "thumbs" ? "on" : ""}`} onClick={() => setSheetView("thumbs")}>Thumbnails</button>
            <button className={`small ${sheetView === "list" ? "on" : ""}`} onClick={() => setSheetView("list")}>List</button></span>
        </div>
        <label className="small" style={{ flexDirection: "row", alignItems: "center", padding: "0 4px 6px" }}>
          <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> show all pages</label>
        {listed.map((p) => {
          const n = meas.filter((m) => m.page_id === p.id);
          const ks = marks.filter((k) => k.page_id === p.id);
          const active = page?.id === p.id;
          return (
            <div key={p.id} onClick={() => loadPage(p.id)} className="small" style={{ padding: 6, cursor: "pointer", borderRadius: 4, marginBottom: 4,
              background: active ? "#fff0f2" : undefined, border: active ? "2px solid var(--red)" : "2px solid transparent", opacity: p.superseded_by || p.duplicate_of ? 0.5 : 1 }}>
              {sheetView === "thumbs" && (
                <div style={{ position: "relative", background: "#fff", border: "1px solid var(--line)", marginBottom: 4 }}>
                  <img src={`/api/pages/${p.id}/render?zoom=0.3`} loading="lazy" style={{ width: "100%", display: "block" }} alt={p.sheet_number} />
                  <svg viewBox={`0 0 ${p.width} ${p.height}`} style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }}>
                    {ks.map((k) => <polygon key={`k${k.id}`} points={ptsStr(markupPts(k))} fill={k.color} fillOpacity={0.35} stroke={k.color} strokeWidth={3} />)}
                    {n.map((m) => m.tool === "count"
                      ? (m.points || []).map((q: Pt, i: number) => <circle key={`${m.id}-${i}`} cx={q[0]} cy={q[1]} r={8} fill={mColor(m)} />)
                      : React.createElement(m.tool === "polygon" ? "polygon" : "polyline", { key: m.id, points: ptsStr(m.points || []),
                        fill: m.tool === "polygon" ? mColor(m) : "none", fillOpacity: 0.2, stroke: mColor(m), strokeWidth: 5 }))}
                  </svg>
                </div>
              )}
              <b>{p.sheet_number || "?"}</b> {p.revision && <span className="muted">rev {p.revision}</span>}
              <div className="muted">{p.title}</div>
              {n.length > 0 && <div>{n.filter((m) => m.status === "approved").length}/{n.length} approved{ks.length ? ` · ${ks.length} highlight${ks.length > 1 ? "s" : ""}` : ""}</div>}
              {p.superseded_by && <Badge k="warning">superseded</Badge>}
            </div>
          );
        })}
        <hr />
        <button className="small" style={{ width: "100%", marginBottom: 6 }} onClick={async () => {
          const r = await call(() => api.post(`/projects/${pid}/suggest-schedules`), "Counted doors/frames listed in schedules (explicit)");
          if (r) createdBatch("schedule counts", r.created || []);
        }}>Count doors & frames from schedules</button>
        <button className="small" style={{ width: "100%" }} onClick={async () => {
          const opts = inScope.map((s) => `${s.id}: ${scopeLabel(s)}`);
          const v = await ask({ title: "Explicit quantity or allowance (no drawing)", message: <div className="small">For quantities written in the documents (e.g. "approx. 1,200 SF") or your own allowance. Both are labelled and need a source or reason.</div>,
            fields: [{ name: "scope", label: "Scope item", type: "select", options: opts }, { name: "quantity", label: "Quantity", type: "number", required: true },
              { name: "unit", label: "Unit", type: "select", options: ["SF", "LF", "EA"] }, { name: "basis", label: "Basis", type: "select", options: ["explicit", "allowance"] },
              { name: "note", label: "Source sheet / reason", required: true }] });
          if (!v) return;
          await createMeasurement({ tool: "manual", scope_item_id: Number(v.scope.split(":")[0]), quantity: Number(v.quantity),
            unit: v.unit, measure_kind: v.unit === "EA" ? "count" : v.unit === "LF" ? "length" : "area", basis: v.basis, basis_note: v.note });
        }}>Add explicit qty / allowance</button>
      </div>

      <div>
        {page && (
          <>
            <div className="toolbar">
              {TOOLS.map(([k, l, h]) => (
                <button key={k} className={`small ${tool === k && !(k === "calibrate" && cal?.mode === "typed") ? "on" : ""}`} title={h}
                  disabled={!!page.superseded_by && k !== ""}
                  onClick={() => { setTool(k); setPts([]); setDraft(null); setRoom(null); setCal(k === "calibrate" ? { mode: "pick" } : null); setVtx(null); if (k) setView3d(false); }}>{l}</button>
              ))}
              <button className={`small ${cal?.mode === "typed" ? "on" : ""}`} disabled={!!page.superseded_by} title="Type the drawing scale, e.g. 1/8&quot; = 1'-0&quot;"
                onClick={() => { setTool("calibrate"); setPts([]); setDraft(null); setCal({ mode: "typed" }); }}>Type scale</button>
              {["polyline", "polygon", "count", "hl-poly", "room", "doors"].includes(tool) && room?.phase !== "form" && <button className="small primary" onClick={finish}>
                {room?.phase === "doors" ? `Finish doors (${room.doors.length})` : `Finish (${pts.length})`}</button>}
              <span style={{ flex: 1 }} />
              <button className={`small ${view3d ? "on" : ""}`} onClick={() => setView3d(!view3d)} title="See this sheet's measured walls, ceilings and doors in 3D">{view3d ? "Back to 2D" : "3D view"}</button>
              <button className="small" onClick={doUndo} disabled={!drawing && !undo.length}
                title={pts.length ? "Remove last point" : undo.length ? `Undo: ${undo[undo.length - 1].label} (Ctrl+Z)` : "Nothing to undo"}>↶ Undo{!drawing && undo.length ? ` ${undo[undo.length - 1].label}` : ""}</button>
              {drawing && <button className="small" onClick={reset}>Cancel (Esc)</button>}
            </div>
            <div className="toolbar small" style={{ alignItems: "center" }}>
              <label style={{ flexDirection: "row", alignItems: "center" }}>
                <input type="checkbox" checked={snapOn} onChange={(e) => setSnapOn(e.target.checked)} disabled={!!page.is_raster} /> snap to linework</label>
              <label style={{ flexDirection: "row", alignItems: "center", marginLeft: 10 }}>
                <input type="checkbox" checked={labelsOn} onChange={(e) => setLabelsOn(e.target.checked)} /> quantity labels</label>
              <select className="small" value={labelSize} onChange={(e) => setLabelSize(Number(e.target.value))} disabled={!labelsOn} title="Label size">
                {[[10, "small"], [13, "medium"], [17, "large"], [22, "extra large"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
              {tool.startsWith("hl-") && <span className="row" style={{ gap: 3, marginLeft: 10 }}>color:
                {HL_COLORS.map((c) => <span key={c} onClick={() => setHlColor(c)} style={{ width: 16, height: 16, background: c, borderRadius: 3, cursor: "pointer", outline: hlColor === c ? "2px solid #000" : "none" }} />)}</span>}
              {tool === "edit" && !sel && <span className="warn" style={{ marginLeft: 10 }}>Select a measurement (click it on the drawing or in the list) to edit its corners.</span>}
              {tool === "edit" && sel && <span style={{ marginLeft: 10 }}>Editing #{sel.id}{vtx != null && <> · corner {vtx + 1} selected <button className="small" onClick={deleteVertex}>Delete corner</button></>}</span>}
              <span style={{ flex: 1 }} />
              <button className="small" disabled={!!page.is_raster || !page.calibrations?.length} title="Find closed room outlines and wall runs for rooms tagged on this sheet"
                onClick={async () => {
                  const r = await call(() => api.post(`/pages/${page.id}/suggest`));
                  if (r) { createdBatch("suggestions", r.created || []); toast(`${r.created.length} suggestions created – review each one before approving.`); }
                }}>Suggest from linework</button>
            </div>
            {page.superseded_by && <div className="notice warning">This sheet is superseded by a later revision – measuring is blocked. Pick the current sheet.</div>}
            {page.is_raster ? <div className="notice info small">Scanned sheet: no vector linework. Calibrate with two dimensions (ideally perpendicular) to detect distortion, then trace manually.</div> : null}
            {view3d ? <React.Suspense fallback={<div className="viewer empty">Loading 3D…</div>}>
              <View3D page={page} meas={pageMeas} marks={pageMarks} /></React.Suspense> :
            <PageViewer page={page} tool={tool || undefined} onPoint={onPoint} snap={snap}
              onDragStart={onDragStart} onDragMove={onDragMove} onDragEnd={onDragEnd}
              onDouble={() => (["polyline", "polygon", "hl-poly"].includes(tool) || (tool === "room" && !room)) && finish()}
              status={room?.phase === "doors" ? "Click each door in this room, then Finish (Enter). Finish with no doors to skip." : tool ? TOOLS.find((t) => t[0] === tool)?.[2] : undefined}>
              {(s) => (
                <>
                  {pageMarks.map((k) => {
                    const p = markupPts(k);
                    const c: Pt = [p.reduce((a, q) => a + q[0], 0) / p.length, Math.min(...p.map((q) => q[1]))];
                    return (
                      <g key={`k${k.id}`} onClick={(e) => { if (!tool) { e.stopPropagation(); setSelMark(k.id); setSelId(null); } }} style={{ cursor: "pointer" }}>
                        <polygon points={ptsStr(p)} fill={k.color} fillOpacity={k.id === selMark ? 0.4 : 0.25} stroke={k.color} strokeWidth={(k.id === selMark ? 4 : 2) / s} />
                        {k.label && <Label at={[c[0], c[1] + (labelSize * 1.1) / s]} text={k.label} size={labelSize} color={k.color === "#ffd400" ? "#8a6d00" : k.color} s={s} />}
                      </g>
                    );
                  })}
                  {(page.calibrations || []).map((c: Row) => (
                    <g key={c.id}>
                      {c.region && <rect x={c.region[0]} y={c.region[1]} width={c.region[2] - c.region[0]} height={c.region[3] - c.region[1]}
                        fill="none" stroke="#e08a00" strokeDasharray={`${6 / s}`} strokeWidth={1.5 / s} />}
                      {c.p1?.length === 2 && <line x1={c.p1[0]} y1={c.p1[1]} x2={c.p2[0]} y2={c.p2[1]} stroke="#e08a00" strokeWidth={3 / s} />}
                      {c.check_p1 && <line x1={c.check_p1[0]} y1={c.check_p1[1]} x2={c.check_p2[0]} y2={c.check_p2[1]} stroke="#e08a00" strokeWidth={2 / s} strokeDasharray={`${4 / s}`} />}
                      {c.region && <text x={c.region[0] + 4 / s} y={c.region[1] + 14 / s} fontSize={12 / s} fill="#a35f00">{c.name}{c.typed_scale ? ` (${c.typed_scale})` : ""}</text>}
                    </g>
                  ))}
                  {region && <rect x={region[0]} y={region[1]} width={region[2] - region[0]} height={region[3] - region[1]} fill="rgba(224,138,0,.07)" stroke="#e08a00" strokeWidth={2 / s} />}
                  {pageMeas.map((m) => {
                    const p = (m.id === selId && editPts ? editPts : m.points || []) as Pt[];
                    const col = mColor(m);
                    const st = { stroke: col, strokeWidth: (m.id === selId ? 4 : 2.2) / s, cursor: "pointer",
                      strokeDasharray: m.color && m.status !== "approved" ? `${8 / s} ${4 / s}` : undefined };
                    const click = (e: React.MouseEvent) => { if (!tool || tool === "edit") { e.stopPropagation(); setSelId(m.id); setSelMark(null); } };
                    if (m.tool === "count") return <g key={m.id} onClick={click}>{p.map((q, i) => <circle key={i} cx={q[0]} cy={q[1]} r={6 / s} fill={col} fillOpacity={0.6} {...st} />)}</g>;
                    if (m.tool === "polygon") return <polygon key={m.id} onClick={click} points={ptsStr(p)} fill={col} fillOpacity={m.id === selId ? 0.25 : 0.1} {...st} />;
                    return <polyline key={m.id} onClick={click} points={ptsStr(p)} fill="none" {...st} />;
                  })}
                  {labelsOn && pageMeas.map((m) => { const a = anchor(m); return a && <Label key={`l${m.id}`} at={a} text={qtyText(m)} size={labelSize} color={mColor(m)} s={s} />; })}
                  {sel && sel.page_id === page.id && sel.measure_kind === "wall_area" && (sel.segments || []).length > 1 && mids.map((q, i) => (
                    <text key={`sn${i}`} x={q[0]} y={q[1] - 8 / s} fontSize={11 / s} fontWeight={700} textAnchor="middle" fill="#c8102e" pointerEvents="none">{i + 1}</text>
                  ))}
                  {tool === "edit" && sel && sel.page_id === page.id && (
                    <g>
                      {mids.map((q, i) => (
                        <g key={`m${i}`}><rect x={q[0] - 5 / s} y={q[1] - 5 / s} width={10 / s} height={10 / s} fill="#fff" stroke="#c8102e" strokeWidth={1.5 / s} />
                          <text x={q[0]} y={q[1] + 3.5 / s} fontSize={10 / s} textAnchor="middle" fill="#c8102e" pointerEvents="none">+</text></g>
                      ))}
                      {curPts.map((q, i) => <circle key={`v${i}`} cx={q[0]} cy={q[1]} r={(i === vtx ? 8 : 6) / s} fill={i === vtx ? "#c8102e" : "#fff"} stroke="#c8102e" strokeWidth={2 / s} />)}
                    </g>
                  )}
                  {pts.length > 0 && (
                    <g>
                      {tool === "hl-rect" || tool === "region" ? null : <polyline points={ptsStr(pts)} fill="none" stroke={tool.startsWith("hl-") ? hlColor : "#c8102e"} strokeWidth={2 / s} />}
                      {pts.map((q, i) => <circle key={i} cx={q[0]} cy={q[1]} r={4 / s} fill={tool.startsWith("hl-") ? hlColor : "#c8102e"} />)}
                    </g>
                  )}
                  {cal?.p2 && <line x1={cal.p1![0]} y1={cal.p1![1]} x2={cal.p2[0]} y2={cal.p2[1]} stroke="#c8102e" strokeWidth={3 / s} />}
                  {cal?.c2 && <line x1={cal.c1![0]} y1={cal.c1![1]} x2={cal.c2[0]} y2={cal.c2[1]} stroke="#c8102e" strokeWidth={2 / s} strokeDasharray={`${5 / s}`} />}
                  {room && room.outline.length > 0 && <polygon points={ptsStr(room.outline)} fill="rgba(200,16,46,.12)" stroke="#c8102e" strokeWidth={3 / s} strokeDasharray={`${8 / s} ${4 / s}`} />}
                  {room && room.doors.map((q, i) => (
                    <g key={`d${i}`}><rect x={q[0] - 7 / s} y={q[1] - 7 / s} width={14 / s} height={14 / s} rx={2 / s} fill="#e08a00" stroke="#fff" strokeWidth={1.5 / s} />
                      <text x={q[0]} y={q[1] + 3.5 / s} fontSize={9 / s} fontWeight={700} textAnchor="middle" fill="#fff">D</text></g>))}
                  {draft && (draft.tool === "count"
                    ? draft.points.map((q, i) => <circle key={i} cx={q[0]} cy={q[1]} r={6 / s} fill="#c8102e" />)
                    : React.createElement(draft.tool === "polygon" ? "polygon" : "polyline", { points: ptsStr(draft.points), fill: draft.tool === "polygon" ? "rgba(200,16,46,.15)" : "none", stroke: "#c8102e", strokeWidth: 3 / s }))}
                </>
              )}
            </PageViewer>}
          </>
        )}
      </div>

      <div style={{ maxHeight: "calc(100vh - 140px)", overflow: "auto" }}>
        {cal && page && (cal.mode === "typed" || cal.p2) && <CalibrationForm page={page} cal={cal} region={region}
          onSave={async (body) => { const c = await addCalibration(body); await refreshAll(); return c; }}
          onDone={(ok) => { if (ok) { setRegion(null); setTool(""); } setCal(null); setPts([]); }} />}
        {cal && !(cal.mode === "typed" || cal.p2) && <div className="card small" style={{ borderColor: "#c8102e" }}>
          <b>Calibrate:</b> click both ends of a printed dimension. Or use <b>Type scale</b> if you know the drawing scale.
          {region ? " The viewport box you drew will get its own scale." : " Draw a Viewport first if this sheet has views at different scales."}</div>}
        {draft && page && <NewMeasurement draft={draft} scope={inScope} onCancel={() => setDraft(null)} onCreate={async (body, ns) => {
          const m = await createWithScope({ page_id: page.id, tool: draft.tool, points: draft.points, ...body }, ns);
          if (m) setDraft(null);
        }} />}
        {room?.phase === "doors" && <div className="card small" style={{ borderColor: "#c8102e" }}>
          <b>Room outline done.</b> Click each door in this room on the drawing ({room.doors.length} so far), then press <b>Finish doors</b>. No doors? Just press Finish.</div>}
        {room?.phase === "form" && page && <RoomForm key={`${room.mode}${room.doors.length}${room.outline.length}`} mode={room.mode} outline={room.outline} doors={room.doors} page={page}
          scope={inScope} rooms={rooms} onCreate={createRoom} onCancel={() => setRoom(null)} />}
        {mark && <MarkupPanel k={mark} onSave={(b) => patchMarkup(mark, b)} onDelete={() => deleteMarkup(mark)} onClose={() => setSelMark(null)} />}
        {sel && <MeasurementPanel key={`${sel.id}-${sel.status}-${(sel.points || []).length}`} m={sel} scope={scope} onJump={onJump}
          onSave={(body) => patchMeasurement(sel, body)}
          onApprove={() => approve(sel)} onUnapprove={() => unapprove(sel)}
          onDelete={() => deleteMeasurement(sel)} onClose={() => setSelId(null)}
          onEditPoints={() => { setTool("edit"); setPts([]); setDraft(null); setCal(null); if (sel.page_id && sel.page_id !== page?.id) loadPage(sel.page_id); }} />}
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between", marginBottom: 6 }}>
            <h3 style={{ margin: 0 }}>Running totals</h3>
            <span>{(["room", "tag", "surface"] as const).map((b) => <button key={b} className={`small ${totalsBy === b ? "on" : ""}`} onClick={() => setTotalsBy(b)}>{b === "tag" ? "finish tag" : b}</button>)}</span>
          </div>
          {!totals.length ? <div className="small muted">No quantities yet.</div> : (
            <table><thead><tr><th>{totalsBy === "tag" ? "Finish tag" : totalsBy}</th><th className="num">Approved</th><th className="num">Pending</th></tr></thead>
              <tbody>{totals.map((t) => (
                <tr key={t.key}><td><b>{t.key}</b> <span className="muted small">({t.n})</span></td>
                  <td className="num small">{Object.entries(t.units).filter(([, v]) => v.ok).map(([u, v]) => <div key={u}>{num(v.ok, 0)} {u}</div>)}</td>
                  <td className="num small warn">{Object.entries(t.units).filter(([, v]) => v.pend).map(([u, v]) => <div key={u}>{num(v.pend, 0)} {u}</div>)}</td></tr>
              ))}</tbody></table>
          )}
          <div className="small muted" style={{ marginTop: 4 }}>All sheets. Pending = drawn or suggested but not approved yet; only approved quantities are priced.</div>
        </div>
        {page && <div className="card">
          <h3>Scales on this sheet</h3>
          {!(page.calibrations || []).length && <div className="small muted">Not calibrated. Pick a printed dimension (Calibrate) or type the scale (Type scale). The printed scale is never assumed on its own.</div>}
          {(page.calibrations || []).map((c: Row) => (
            <div key={c.id} style={{ borderBottom: "1px solid #eee", padding: "6px 0" }}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <b>{c.name}</b>
                <span><button className="small" onClick={() => deleteCalibration(c)}>Delete</button></span>
              </div>
              <div className="small">{c.typed_scale ? <>Typed scale <b>{c.typed_scale}</b></> : <>{ftin(c.known_length_ft)} from {c.known_source || "picked dimension"}</>} → 1 ft = {(1 / c.ft_per_pt).toFixed(3)} pt
                {c.region ? " · viewport" : " · whole sheet"}</div>
              {c.check_error_pct != null && <div className={`small ${Math.abs(c.check_error_pct) > 2 ? "err" : "good"}`}>Check: {ftin(c.check_known_ft)} measured {ftin(c.check_measured_ft)} ({c.check_error_pct > 0 ? "+" : ""}{c.check_error_pct}%)</div>}
              {c.stated_scale_error_pct != null && !c.typed_scale && <div className="small muted">vs. stated scale: {c.stated_scale_error_pct > 0 ? "+" : ""}{c.stated_scale_error_pct}%</div>}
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
          <h3>On {page.sheet_number}</h3>
          {!pageMeas.length && !pageMarks.length && <div className="small muted">No measurements or highlights yet.</div>}
          <table><tbody>
            {pageMeas.map((m) => (
              <tr key={m.id} className={`click ${m.id === selId ? "sel" : ""}`} onClick={() => { setSelId(m.id); setSelMark(null); }}>
                <td><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 2, background: mColor(m), marginRight: 6 }} /></td>
                <td className="small">{m.label}{(m.problems || []).length ? <div className="err">{m.problems[0]}</div> : null}</td>
                <td className="num small">{m.quantity != null ? `${num(m.quantity, 0)} ${m.unit}` : "–"}</td>
                <td><Badge k={m.status} /></td>
              </tr>
            ))}
            {pageMarks.map((k) => (
              <tr key={`k${k.id}`} className={`click ${k.id === selMark ? "sel" : ""}`} onClick={() => { setSelMark(k.id); setSelId(null); }}>
                <td><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 2, background: k.color, marginRight: 6 }} /></td>
                <td className="small" colSpan={2}>{k.label}{k.note && <div className="muted">{k.note}</div>}</td>
                <td><Badge>highlight</Badge></td>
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

function parseFt(s: string) {
  const m = s.match(/^\s*(\d+(?:\.\d+)?)\s*(?:'|ft)?\s*-?\s*(?:(\d+(?:\.\d+)?)\s*(?:"|in)?)?\s*$/);
  return m ? Number(m[1]) + (m[2] ? Number(m[2]) / 12 : 0) : NaN;
}

function CalibrationForm({ page, cal, region, onSave, onDone }: {
  page: Row; cal: { mode: "pick" | "typed"; p1?: Pt; p2?: Pt; c1?: Pt; c2?: Pt }; region: number[] | null;
  onSave: (b: Row) => Promise<Row>; onDone: (ok: boolean) => void;
}) {
  const { toast } = useUI();
  const typed = cal.mode === "typed";
  const [dims, setDims] = useState<Row[]>([]);
  const [cdims, setCdims] = useState<Row[]>([]);
  const [known, setKnown] = useState("");
  const [src, setSrc] = useState("");
  const [scale, setScale] = useState<string>(() => (page.stated_scales || [])[0]?.text || "1/8\" = 1'-0\"");
  const [check, setCheck] = useState("");
  const [name, setName] = useState(region ? "Viewport" : "Sheet");
  useEffect(() => {
    if (cal.p1 && cal.p2) api.get(`/pages/${page.id}/dimensions?x=${(cal.p1[0] + cal.p2[0]) / 2}&y=${(cal.p1[1] + cal.p2[1]) / 2}`).then(setDims);
  }, [cal.p2?.[0], cal.p2?.[1]]);
  useEffect(() => {
    if (cal.c1 && cal.c2) api.get(`/pages/${page.id}/dimensions?x=${(cal.c1[0] + cal.c2[0]) / 2}&y=${(cal.c1[1] + cal.c2[1]) / 2}`).then(setCdims);
  }, [cal.c2?.[0], cal.c2?.[1]]);
  const stated: string[] = [...new Set<string>((page.stated_scales || []).map((x: Row) => x.text))];
  const save = async () => {
    const body: Row = { name, region };
    if (typed) {
      if (!scale.trim()) return toast("Type the scale, e.g. 1/8\" = 1'-0\"", true);
      body.typed_scale = scale;
    } else {
      const k = parseFt(known);
      if (!(k > 0)) return toast("Enter the known length, e.g. 80'-0\" or 80 or 11'7\"", true);
      Object.assign(body, { p1: cal.p1, p2: cal.p2, known_length_ft: k, known_source: src });
    }
    if (cal.c1 && cal.c2 && check) { body.check_p1 = cal.c1; body.check_p2 = cal.c2; body.check_known_ft = parseFt(check); }
    try {
      const c = await onSave(body);
      const bad = (c.warnings || []).filter((w: Row) => w.severity === "blocker");
      toast(bad.length ? "Saved, but blocked: " + bad[0].message : c.typed_scale && (c.warnings || []).length ? "Typed scale saved – add a check dimension to verify it" : "Calibration saved", bad.length > 0);
      onDone(true);
    } catch (e: any) { toast(e.message, true); }
  };
  return (
    <div className="card" style={{ borderColor: "#c8102e" }}>
      <h3>{typed ? "Type the scale" : "Calibrate"} – {region ? "viewport" : "whole sheet"}</h3>
      <label>Name<input value={name} onChange={(e) => setName(e.target.value)} /></label>
      {typed ? (
        <>
          <label style={{ marginTop: 6 }}>Scale<input autoFocus value={scale} onChange={(e) => setScale(e.target.value)} placeholder={`1/8" = 1'-0"`} /></label>
          <div className="small" style={{ marginTop: 4 }}>
            {stated.length > 0 && <>On this sheet: {stated.map((t) => <button key={t} className="link small" style={{ marginRight: 6 }} onClick={() => setScale(t)}>{t}</button>)}<br /></>}
            Common: <select className="small" value="" onChange={(e) => e.target.value && setScale(e.target.value)}>
              <option value="">choose…</option>{COMMON_SCALES.map((c) => <option key={c}>{c}</option>)}</select>
          </div>
          <div className="notice warning small">A typed scale assumes the sheet is printed full size. Half-size sets, reduced PDFs and scans are not – add a check dimension below.</div>
        </>
      ) : (
        <>
          <div className="small muted">Picked length on sheet: {dist(cal.p1!, cal.p2!).toFixed(1)} pt</div>
          <label>Known length (from a printed dimension)<input autoFocus value={known} onChange={(e) => setKnown(e.target.value)} placeholder={`e.g. 80'-0"`} /></label>
          {dims.length > 0 && <div className="small">Printed dimensions nearby: {dims.map((d, i) => (
            <button key={i} className="link small" style={{ marginRight: 6 }} onClick={() => { setKnown(d.text); setSrc(`${page.sheet_number} dimension ${d.text}`); }}>{d.text}</button>))}</div>}
          <label>Source<input value={src} onChange={(e) => setSrc(e.target.value)} placeholder="sheet + dimension" /></label>
        </>
      )}
      <h4>Check dimension (recommended)</h4>
      {!cal.c2 ? <div className="small muted">Click both ends of a printed dimension{typed ? "" : ", ideally perpendicular to the first,"} to catch wrong print sizes and distorted scans.</div> : (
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

const SURF_FOR_TOOL: Record<string, string> = { polygon: "wall", polyline: "wall", line: "trim", count: "door" };

// Inline form to add a scope item without leaving the Takeoff tab (projects whose schedules could not be read).
export function NewScopeFields({ v, set, surface = true }: { v: Row; set: (k: string, x: any) => void; surface?: boolean }) {
  return (
    <div className="grid2" style={{ gap: 6 }}>
      {surface && <label>Surface<select value={v.surface} onChange={(e) => set("surface", e.target.value)}>
        {SURFACES.map((x) => <option key={x} value={x}>{x.replace("_", " ")}</option>)}</select></label>}
      {surface && <label>Room no.<input value={v.room_number || ""} onChange={(e) => set("room_number", e.target.value)} placeholder="101" /></label>}
      {surface && <label>Room name<input value={v.room_name || ""} onChange={(e) => set("room_name", e.target.value)} placeholder="Lobby" /></label>}
      <label>Finish tag<input value={v.finish_tag || ""} onChange={(e) => set("finish_tag", e.target.value)} placeholder="PT-1" /></label>
      <label>Color<input value={v.color_code || ""} onChange={(e) => set("color_code", e.target.value)} placeholder="SW 7006" /></label>
      <label>Sheen<input value={v.sheen || ""} onChange={(e) => set("sheen", e.target.value)} placeholder="Eggshell" /></label>
      <label>Finish coats<input type="number" value={v.finish_coats ?? 2} onChange={(e) => set("finish_coats", e.target.value === "" ? "" : Number(e.target.value))} /></label>
    </div>
  );
}

function NewMeasurement({ draft, scope, onCreate, onCancel }: {
  draft: { tool: string; points: Pt[] }; scope: Row[]; onCreate: (b: Row, newScope?: Row) => void; onCancel: () => void;
}) {
  const [sid, setSid] = useState("");
  const [kind, setKind] = useState("");
  const [adding, setAdding] = useState(scope.length === 0);
  const [ns, setNs] = useState<Row>({ surface: SURF_FOR_TOOL[draft.tool] || "wall", finish_coats: 2 });
  const si = scope.find((s) => String(s.id) === sid);
  const ok = adding ? !!ns.surface : !!sid;
  return (
    <div className="card" style={{ borderColor: "#c8102e" }}>
      <h3>New {draft.tool} ({draft.points.length} points)</h3>
      {scope.length === 0 && <div className="notice info small">No paint scope yet for this project (no finish schedule was read). Describe what you are measuring below – it is added to the Paint Scope tab too.</div>}
      {!adding ? (
        <>
          <label>Scope item<select value={sid} onChange={(e) => e.target.value === "__new" ? setAdding(true) : setSid(e.target.value)}>
            <option value="">– choose –</option>{scope.map((s) => <option key={s.id} value={s.id}>{scopeLabel(s)}</option>)}
            <option value="__new">+ New scope item…</option></select></label>
          <button className="link small" onClick={() => setAdding(true)}>+ Not in the list? Add a new scope item</button>
        </>
      ) : (
        <>
          <NewScopeFields v={ns} set={(k, x) => setNs({ ...ns, [k]: x })} />
          {scope.length > 0 && <button className="link small" onClick={() => setAdding(false)}>← pick an existing scope item</button>}
        </>
      )}
      <label style={{ marginTop: 6 }}>Measure as<select value={kind} onChange={(e) => setKind(e.target.value)}>
        <option value="">default for {(adding ? ns.surface : si?.surface) || "surface"}</option>{KINDS.map((k) => <option key={k}>{k}</option>)}</select></label>
      <div className="small muted" style={{ margin: "6px 0" }}>Walls: trace the wall run (polyline) or the room outline (polygon perimeter). Tip: the <b>Whole room</b> tool measures walls, ceiling, base, doors and frames in one go.</div>
      <div className="row">
        <button className="primary" disabled={!ok} onClick={() => onCreate(kind ? { measure_kind: kind } : {}, adding ? ns : undefined)}
          {...(!adding ? {} : {})}>Create</button>
        {!ok && <span className="small warn">{adding ? "Pick a surface" : "Choose a scope item"}</span>}
        <button onClick={onCancel}>Discard</button>
      </div>
    </div>
  );
}

const PARTS: [string, string, string][] = [["walls", "Walls", "wall"], ["ceiling", "Ceiling", "ceiling"], ["base", "Base / trim (LF)", "trim"],
  ["doors", "Doors", "door"], ["frames", "Door frames", "frame"]];

function calFor(page: Row, pts: Pt[]): Row | null {
  const cals: Row[] = page?.calibrations || [];
  if (!cals.length || !pts.length) return null;
  const cx = pts.reduce((a, p) => a + p[0], 0) / pts.length, cy = pts.reduce((a, p) => a + p[1], 0) / pts.length;
  return cals.find((c) => c.region && cx >= c.region[0] && cx <= c.region[2] && cy >= c.region[1] && cy <= c.region[3])
    || cals.find((c) => !c.region) || cals[0];
}

function RoomForm({ mode, outline, doors, scope, rooms, page, onCreate, onCancel }: {
  mode: "room" | "doors"; outline: Pt[]; doors: Pt[]; scope: Row[]; rooms: Row[]; page: Row;
  onCreate: (b: Row) => Promise<void>; onCancel: () => void;
}) {
  const [rnum, setNum] = useState("");
  const [name, setName] = useState("");
  const [h, setH] = useState<Row>({ ft: "", basis: "explicit", source: "" });
  const [details, setDetails] = useState<Record<string, boolean>>({});
  const [door, setDoor] = useState({ w: 3, h: 7 });
  const [deduct, setDeduct] = useState(true);
  const avail = (k: string) => mode === "doors" ? ["doors", "frames"].includes(k) : (["doors", "frames"].includes(k) ? doors.length > 0 : true);
  const [parts, setParts] = useState<Row>(() => Object.fromEntries(PARTS.map(([k]) => [k, { on: avail(k) && k !== "base", scope_item_id: "", new: { finish_coats: 2 } }])));
  const busy = useRef(false);
  const room = rooms.find((r) => r.number === rnum);
  useEffect(() => {
    if (room) {
      if (!name) setName(room.name || "");
      if (room.ceiling_height_ft != null && h.ft === "") setH({ ft: room.ceiling_height_ft, basis: "explicit", source: room.height_source || "From the plans" });
    }
    // preselect matching scope items for this room
    setParts((ps: Row) => Object.fromEntries(Object.entries(ps).map(([k, v]: [string, any]) => {
      const surf = PARTS.find((x) => x[0] === k)![2];
      const match = scope.filter((s) => s.surface === surf && (mode === "doors" || !rnum || s.room_number === rnum));
      return [k, { ...v, scope_item_id: v.scope_item_id && match.some((s) => String(s.id) === v.scope_item_id) ? v.scope_item_id : (match[0] ? String(match[0].id) : "") }];
    })));
  }, [rnum]);
  const setP = (k: string, x: Row) => setParts({ ...parts, [k]: { ...parts[k], ...x } });
  const cal = calFor(page, outline.length ? outline : doors);
  const fpp: number | null = cal?.ft_per_pt ?? null;
  const n = outline.length;
  const perim = fpp && n >= 3 ? outline.reduce((a, p, i) => a + dist(p, outline[(i + 1) % n]), 0) * fpp : null;
  const area = fpp && n >= 3 ? Math.abs(outline.reduce((a, p, i) => { const q = outline[(i + 1) % n]; return a + p[0] * q[1] - q[0] * p[1]; }, 0)) / 2 * fpp * fpp : null;
  const hNum = h.ft === "" ? null : Number(h.ft);
  const ded = deduct ? doors.length * door.w * door.h : 0;
  const qty: Record<string, string> = {
    walls: perim == null ? "–" : hNum == null ? `${num(perim, 1)} LF × height?` : `${num(Math.max(0, perim * hNum - ded), 0)} SF`,
    ceiling: area == null ? "–" : `${num(area, 0)} SF`,
    base: perim == null ? "–" : `${num(perim, 1)} LF`,
    doors: `${doors.length} EA`, frames: `${doors.length} EA`,
  };
  const nums = [...new Set([...rooms.map((r) => r.number), ...scope.map((s) => s.room_number).filter(Boolean)])].sort();
  const create = async () => {
    if (busy.current) return;
    busy.current = true;
    const ps = Object.fromEntries(Object.entries(parts).filter(([k, v]: [string, any]) => v.on && avail(k)).map(([k, v]: [string, any]) =>
      [k, v.scope_item_id ? { scope_item_id: Number(v.scope_item_id) } : { new: v.new }]));
    await onCreate({ outline, doors, room_number: rnum, room_name: name, parts: ps, height_ft: h.ft === "" ? null : Number(h.ft),
      height_basis: h.basis, height_source: h.source, door_width_ft: door.w, door_height_ft: door.h, deduct_doors: deduct });
    busy.current = false;
  };
  return (
    <div className="card" style={{ borderColor: "#c8102e" }}>
      <h3>{mode === "room" ? "Whole room" : "Doors & frames"} <span className="muted small">{mode === "room" ? `${outline.length} corners · ` : ""}{doors.length} door{doors.length === 1 ? "" : "s"}</span></h3>
      <div className="grid2" style={{ gap: 6 }}>
        <label>Room no.<input list="xp-rooms" value={rnum} onChange={(e) => setNum(e.target.value)} placeholder={mode === "doors" ? "optional" : "101"} /></label>
        <datalist id="xp-rooms">{nums.map((n) => <option key={n} value={n} />)}</datalist>
        <label>Room name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Lobby" /></label>
      </div>
      {mode === "room" && (
        <>
          <label style={{ marginTop: 6 }}>Wall height (ft)<input autoFocus type="number" step="any" value={h.ft} onChange={(e) => setH({ ...h, ft: e.target.value, source: "" })} placeholder="e.g. 9" /></label>
          <div className="small muted">{room?.ceiling_height_ft != null ? `Plans show ${room.ceiling_height_ft} ft for room ${room.number}${room.height_source ? ` (${room.height_source})` : ""}.` : "Type the height; if the plans list it for this room number it fills in by itself."}</div>
          {!fpp && <div className="notice warning small">This sheet has no scale yet – use Calibrate or Type scale first so quantities can be calculated.</div>}
          <div className="grid2" style={{ gap: 4, marginTop: 8, background: "#f6f7f9", padding: 8, borderRadius: 4 }}>
            <div className="small muted">Perimeter</div><div><b>{perim == null ? "–" : `${num(perim, 1)} LF`}</b></div>
            <div className="small muted">Floor / ceiling area</div><div><b>{area == null ? "–" : `${num(area, 0)} SF`}</b></div>
            <div className="small muted">Wall area</div><div><b>{qty.walls}</b>{ded > 0 && hNum != null ? <span className="small muted"> (less {doors.length} door{doors.length === 1 ? "" : "s"})</span> : null}</div>
            <div className="small muted">Doors / frames</div><div><b>{doors.length}</b></div>
          </div>
        </>
      )}
      <h4>Keep these areas</h4>
      {PARTS.filter(([k]) => avail(k)).map(([k, label, surf]) => {
        const v = parts[k];
        const opts = scope.filter((s) => s.surface === surf);
        return (
          <div key={k} style={{ borderBottom: "1px solid #eee", padding: "5px 0" }}>
            <label style={{ flexDirection: "row", alignItems: "center", gap: 6, fontWeight: 600 }}>
              <input type="checkbox" checked={v.on} onChange={(e) => setP(k, { on: e.target.checked })} /> {label}
              <span style={{ marginLeft: "auto", fontWeight: 700 }}>{qty[k]}</span></label>
            {v.on && (
              <div style={{ paddingLeft: 22, marginTop: 4 }}>
                {opts.length > 0 && <select className="small" style={{ width: "100%" }} value={v.scope_item_id} onChange={(e) => setP(k, { scope_item_id: e.target.value })}>
                  <option value="">New line for this room</option>
                  {opts.map((s) => <option key={s.id} value={s.id}>{scopeLabel(s)}</option>)}</select>}
                {!v.scope_item_id && (details[k]
                  ? <div style={{ marginTop: 4 }}><NewScopeFields surface={false} v={v.new} set={(x, y) => setP(k, { new: { ...v.new, [x]: y } })} /></div>
                  : <button className="link small" onClick={() => setDetails({ ...details, [k]: true })}>+ paint details (tag, color, sheen, coats) – optional</button>)}
              </div>
            )}
          </div>
        );
      })}
      {doors.length > 0 && (
        <div className="row small" style={{ marginTop: 6, gap: 6 }}>
          Door size <input type="number" style={{ width: 50 }} value={door.w} onChange={(e) => setDoor({ ...door, w: Number(e.target.value) })} /> ×
          <input type="number" style={{ width: 50 }} value={door.h} onChange={(e) => setDoor({ ...door, h: Number(e.target.value) })} /> ft
          {mode === "room" && <label style={{ flexDirection: "row", alignItems: "center", gap: 4 }}><input type="checkbox" checked={deduct} onChange={(e) => setDeduct(e.target.checked)} /> deduct from walls</label>}
        </div>
      )}
      <div className="small muted" style={{ margin: "6px 0" }}>Creates one draft measurement per ticked item. Review and approve each one as usual.</div>
      <div className="row">
        <button className="primary" onClick={create} disabled={!Object.entries(parts).some(([k, v]: [string, any]) => v.on && avail(k))}>Create measurements</button>
        <button onClick={onCancel}>Discard</button>
      </div>
    </div>
  );
}

function MarkupPanel({ k, onSave, onDelete, onClose }: { k: Row; onSave: (b: Row) => void; onDelete: () => void; onClose: () => void }) {
  const [label, setLabel] = useState(k.label);
  const [note, setNote] = useState(k.note);
  useEffect(() => { setLabel(k.label); setNote(k.note); }, [k.id, k.label, k.note]);
  return (
    <div className="card" style={{ borderColor: k.color, borderWidth: 2 }}>
      <div className="row" style={{ justifyContent: "space-between" }}><h3 style={{ margin: 0 }}>Highlight</h3><button className="small" onClick={onClose}>×</button></div>
      <div className="small muted" style={{ margin: "4px 0 8px" }}>A note on the drawing. Highlights never change quantities or price.</div>
      <label>Label<input value={label} onChange={(e) => setLabel(e.target.value)} /></label>
      <label style={{ marginTop: 6 }}>Note<input value={note} onChange={(e) => setNote(e.target.value)} /></label>
      <div className="row" style={{ gap: 4, marginTop: 8 }}>
        {HL_COLORS.map((c) => <span key={c} onClick={() => onSave({ color: c })} title={c} style={{ width: 22, height: 22, background: c, borderRadius: 4, cursor: "pointer", outline: k.color === c ? "3px solid #000" : "none" }} />)}
        <input type="color" value={k.color} onChange={(e) => onSave({ color: e.target.value })} title="Custom color" style={{ width: 34, padding: 0, height: 24 }} />
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <button onClick={() => onSave({ label, note })} disabled={label === k.label && note === k.note}>Save</button>
        <span style={{ flex: 1 }} /><button className="small" onClick={onDelete}>Delete</button>
      </div>
    </div>
  );
}

function MeasurementPanel({ m, scope, onSave, onApprove, onUnapprove, onDelete, onClose, onJump, onEditPoints }: {
  m: Row; scope: Row[]; onSave: (b: Row) => void; onApprove: () => void; onUnapprove: () => void; onDelete: () => void; onClose: () => void; onJump: Jump; onEditPoints: () => void;
}) {
  const [f, setF] = useState<Row>({
    scope_item_id: m.scope_item_id ?? "", measure_kind: m.measure_kind, height_ft: m.height_ft ?? "", height_basis: m.height_basis || "",
    height_source: m.height_source || "", faces_per_unit: m.faces_per_unit ?? 1, sf_per_unit: m.sf_per_unit ?? "", notes: m.notes || "",
    basis: m.basis, basis_note: m.basis_note || "", quantity: m.quantity ?? "", deductions: m.deductions || [], label: m.label,
    segment_heights: (m.segments || []).map((_: Row, i: number) => (m.segment_heights || [])[i] || null), color: m.color || "",
  });
  const set = (k: string, v: any) => setF({ ...f, [k]: v });
  const n = (v: any) => (v === "" || v == null ? null : Number(v));
  const save = () => onSave({
    ...f, scope_item_id: n(f.scope_item_id), height_ft: n(f.height_ft), faces_per_unit: n(f.faces_per_unit), sf_per_unit: n(f.sf_per_unit),
    deductions: f.deductions.map((d: Row) => ({ ...d, width_ft: Number(d.width_ft), height_ft: Number(d.height_ft), qty: Number(d.qty || 1) })),
    segment_heights: f.segment_heights.map((sh: Row | null) => (sh && sh.height_ft !== "" && sh.height_ft != null ? { ...sh, height_ft: Number(sh.height_ft) } : null)),
    ...(m.tool === "manual" ? { quantity: n(f.quantity) } : { quantity: undefined }),
  });
  const ded = (i: number, k: string, v: any) => set("deductions", f.deductions.map((d: Row, j: number) => (j === i ? { ...d, [k]: v } : d)));
  const seg = (i: number, k: string, v: any) => set("segment_heights", f.segment_heights.map((s: Row | null, j: number) =>
    (j === i ? { basis: "explicit", source: "", height_ft: "", ...(s || {}), [k]: v } : s)));
  const isWall = f.measure_kind === "wall_area";
  const segs: Row[] = m.segments || [];
  return (
    <div className="card" style={{ borderColor: m.color || undefined, borderWidth: m.color ? 2 : 1 }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h3 style={{ margin: 0 }}>#{m.id} {m.label}</h3><button className="small" onClick={onClose}>×</button>
      </div>
      <div className="row" style={{ margin: "6px 0" }}><Badge k={m.status} /><Badge k={m.basis} /><Badge>{m.tool}</Badge>
        {m.sheet_number && <button className="link small" onClick={() => onJump(m.page_id, null)}>{m.sheet_number} p.{m.pdf_page_number}</button>}
        {m.page_id && m.tool !== "manual" && <button className="small" onClick={onEditPoints}>Edit points</button>}</div>
      <div className="big">{m.quantity != null ? `${num(m.quantity, 1)} ${m.unit}` : "unresolved"}</div>
      <dl className="kv small">
        {m.length_ft != null && <><dt>Length</dt><dd>{num(m.length_ft)} ft ({ftin(m.length_ft)})</dd></>}
        {m.perimeter_ft != null && <><dt>Perimeter</dt><dd>{num(m.perimeter_ft)} ft</dd></>}
        {m.area_sf != null && <><dt>Plan / gross area</dt><dd>{num(m.area_sf)} SF</dd></>}
        {m.count != null && <><dt>Count</dt><dd>{m.count} × {m.faces_per_unit} faces</dd></>}
        {isWall && <><dt>Formula</dt><dd>{segs.some((s) => s.basis !== "default") ? "Σ segment length × segment height − openings" : `${num(m.length_ft ?? m.perimeter_ft)} LF × ${m.height_ft ?? "?"} ft − openings`}</dd></>}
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
          <label>Wall height (ft)<input type="number" value={f.height_ft} onChange={(e) => setF({ ...f, height_ft: e.target.value, height_basis: "explicit", height_source: "" })} /></label>
          <div className="small muted" style={{ alignSelf: "end" }}>{f.height_source && f.height_source !== "Entered by estimator" ? `From: ${f.height_source}` : "Entered by you – final."}</div>
        </div>
      )}
      {isWall && segs.length > 1 && (
        <>
          <h4>Height per wall segment</h4>
          <div className="small muted" style={{ marginBottom: 4 }}>Leave blank to use the default height. Segment numbers are shown on the drawing when this measurement is selected.</div>
          <table><thead><tr><th>#</th><th className="num">Length</th><th>Height ft</th></tr></thead>
            <tbody>{segs.map((sg, i) => {
              const o = f.segment_heights[i] || {};
              return (
                <tr key={i}><td><b>{sg.n}</b></td><td className="num small">{ftin(sg.length_ft)}</td>
                  <td><input type="number" style={{ width: 62 }} value={o.height_ft ?? ""} placeholder={m.height_ft ?? "?"} onChange={(e) => seg(i, "height_ft", e.target.value)} /></td>
                  </tr>
              );
            })}</tbody></table>
        </>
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
      <div className="row small" style={{ marginTop: 6, gap: 4 }}>Color on drawing:
        <span onClick={() => set("color", "")} title="By status (green approved, blue draft, purple suggested)" style={{ padding: "1px 6px", border: "1px solid var(--line)", borderRadius: 3, cursor: "pointer", fontWeight: f.color ? 400 : 700 }}>status</span>
        {HL_COLORS.map((c) => <span key={c} onClick={() => set("color", c)} style={{ width: 18, height: 18, background: c, borderRadius: 3, cursor: "pointer", outline: f.color === c ? "2px solid #000" : "none" }} />)}
        <input type="color" value={f.color || "#1f5fbf"} onChange={(e) => set("color", e.target.value)} style={{ width: 30, padding: 0, height: 20 }} />
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <button onClick={save}>Save</button>
        {m.status === "approved" ? <button onClick={onUnapprove}>Unapprove</button> : <button className="primary" onClick={onApprove}>Approve</button>}
        <span style={{ flex: 1 }} />
        <button className="small" onClick={onDelete}>Delete</button>
      </div>
    </div>
  );
}
