import React, { useEffect, useMemo, useState } from "react";
import { api, Row, money, num } from "../api";
import { useUI } from "../components/ui";

const SURF_LABEL: Record<string, string> = {
  wall: "Walls", ceiling: "Ceilings", door: "Doors", frame: "Door frames", trim: "Base / trim", exterior_wall: "Exterior walls",
  exposed_structure: "Exposed structure", specialty: "Specialty",
};
const SURF_UNIT: Record<string, string> = { door: "EA", frame: "EA", trim: "LF" };

// Takeoff summary + unit pricing: quantities by room and section, material needed, your price per SF / EA / LF.
export default function EstimateTakeoff({ pid, onChanged, goTab }: { pid: number; onChanged: () => void; goTab?: (t: any) => void }) {
  const { toast, ask } = useUI();
  const [s, setS] = useState<Row | null>(null);
  const [est, setEst] = useState<Row | null>(null);
  const [meas, setMeas] = useState<Row[]>([]);
  const load = () => Promise.all([api.get(`/projects/${pid}/estimate-settings`), api.get(`/projects/${pid}/estimate`), api.get(`/projects/${pid}/measurements`)])
    .then(([a, b, c]) => { setS(a); setEst(b); setMeas(c); });
  useEffect(() => { load(); }, [pid]);
  const save = async (patch: Row) => {
    try { const ns = await api.put(`/projects/${pid}/estimate-settings`, { ...s, ...patch }); setS(ns); setEst(await api.get(`/projects/${pid}/estimate`)); onChanged(); }
    catch (e: any) { toast(e.message, true); }
  };

  const lines: Row[] = est?.lines || [];
  const base = lines.filter((l) => !l.alternate);
  const pending = meas.filter((m) => m.status !== "approved");
  const sum = (f: (l: Row) => boolean, k = "quantity") => base.filter(f).reduce((a, l) => a + (l[k] || 0), 0);
  const rooms = useMemo(() => {
    const g = new Map<string, { key: string; title: string; lines: Row[] }>();
    for (const l of lines) {
      const key = l.alternate ? `~${l.alternate}` : l.room_number ? `r${l.room_number}` : l.elevation ? `e${l.elevation}` : "zGeneral";
      const title = l.alternate ? `Alternate ${l.alternate}` : l.room_number ? `Room ${l.room_number} ${(l.room_name || "").toLowerCase().replace(/\b\w/g, (c: string) => c.toUpperCase())}` : l.elevation ? `Elevation ${l.elevation}` : "General / no room";
      const e = g.get(key) || { key, title, lines: [] };
      e.lines.push(l); g.set(key, e);
    }
    return [...g.values()].sort((a, b) => a.key.localeCompare(b.key, undefined, { numeric: true }));
  }, [lines]);
  if (!s || !est) return <div className="empty">Loading…</div>;
  const unitMode = s.price_method !== "cost";
  const t = est.totals;
  const surfaces = [...new Set([...Object.keys(SURF_LABEL), ...base.map((l) => l.surface)])];
  const used = surfaces.filter((x) => base.some((l) => l.surface === x));
  const gal = (l: Row) => (l.primer_gal || 0) + (l.finish_gal || 0);
  const roomCount = new Set(base.filter((l) => l.room_number).map((l) => l.room_number)).size;
  const setRate = (surf: string, v: string) => save({ unit_rates: { ...s.unit_rates, [surf]: v === "" ? null : Number(v) } });
  const setLineRate = (mid: number, v: string) => {
    const lr = { ...(s.line_rates || {}) };
    if (v === "") delete lr[String(mid)]; else lr[String(mid)] = Number(v);
    save({ line_rates: lr });
  };
  const RateInput = ({ value, placeholder, onSave, w = 80 }: { value: any; placeholder?: string; onSave: (v: string) => void; w?: number }) => {
    const [v, setV] = useState(value ?? "");
    useEffect(() => setV(value ?? ""), [value]);
    return <input type="number" step="any" style={{ width: w, textAlign: "right" }} value={v} placeholder={placeholder}
      onChange={(e) => setV(e.target.value)} onBlur={() => String(v) !== String(value ?? "") && onSave(String(v))}
      onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} />;
  };
  const Card = ({ label, value }: { label: string; value: string }) => (
    <div className="card" style={{ margin: 0, padding: "10px 12px" }}><div className="small muted">{label}</div><div style={{ fontSize: 20, fontWeight: 700 }}>{value}</div></div>);

  return (
    <div>
      <div className="card">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div className="row">
            <b>Price this bid by:</b>
            <button className={unitMode ? "on" : ""} onClick={() => save({ price_method: "unit" })}>Unit prices ($/SF, $/EA, $/LF)</button>
            <button className={!unitMode ? "on" : ""} onClick={() => save({ price_method: "cost" })}>Cost build-up (labor + material + markup)</button>
          </div>
          <div style={{ textAlign: "right" }}><div className="small muted">Base bid</div><div className="big">{money(t.final_price)}</div></div>
        </div>
        {pending.length > 0 && (
          <div className="notice warning small" style={{ marginTop: 8 }}>
            {pending.length} measurement{pending.length === 1 ? " is" : "s are"} not approved yet and {pending.length === 1 ? "is" : "are"} not in these totals.{" "}
            <button className="small primary" onClick={async () => {
              const r = await api.post(`/projects/${pid}/approve-ready`);
              await load(); onChanged();
              if (r.skipped.length) await ask({ title: `Approved ${r.approved.length}, skipped ${r.skipped.length}`, ok: "OK", fields: [],
                message: <div style={{ maxHeight: 260, overflow: "auto" }}>{r.skipped.map((x: Row) => <div key={x.id} className="small">• <b>{x.label}</b>: {x.why}</div>)}</div> });
              else toast(`Approved ${r.approved.length} measurement${r.approved.length === 1 ? "" : "s"}`);
            }}>Approve all ready</button>{" "}
            {goTab && <button className="small" onClick={() => goTab("Takeoff")}>Review in Takeoff</button>}
          </div>
        )}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(130px,1fr))", gap: 10, marginBottom: 14 }}>
        <Card label="Rooms" value={String(roomCount)} />
        <Card label="Doors" value={num(sum((l) => l.surface === "door"), 0)} />
        <Card label="Door frames" value={num(sum((l) => l.surface === "frame"), 0)} />
        <Card label="Wall SF" value={num(sum((l) => l.surface === "wall"), 0)} />
        <Card label="Ceiling SF" value={num(sum((l) => l.surface === "ceiling" || l.surface === "exposed_structure"), 0)} />
        <Card label="Exterior SF" value={num(sum((l) => l.surface === "exterior_wall"), 0)} />
        <Card label="Base / trim LF" value={num(sum((l) => l.surface === "trim"), 0)} />
        <Card label="Paint needed" value={`${num(base.reduce((a, l) => a + gal(l), 0), 1)} gal`} />
      </div>

      <div className="split" style={{ gridTemplateColumns: "minmax(360px, 34%) 1fr" }}>
        <div>
          <div className="card">
            <h3>Your unit prices</h3>
            <div className="small muted" style={{ marginBottom: 6 }}>{unitMode ? "Price per unit, including labor, material and profit. Each line = quantity × price." : "Not used while pricing by cost build-up."}</div>
            <table><thead><tr><th>Section</th><th className="num">Quantity</th><th className="num">$ / unit</th><th className="num">Total</th></tr></thead>
              <tbody>{surfaces.filter((x) => used.includes(x) || s.unit_rates?.[x] != null).map((x) => {
                const ls = base.filter((l) => l.surface === x);
                const q = ls.reduce((a, l) => a + (l.quantity || 0), 0);
                const unit = ls[0]?.unit || SURF_UNIT[x] || "SF";
                return (
                  <tr key={x}>
                    <td>{SURF_LABEL[x] || x}</td>
                    <td className="num small">{ls.length ? `${num(q, 0)} ${unit}` : "–"}</td>
                    <td className="num"><span className="small muted">$</span><RateInput value={s.unit_rates?.[x]} placeholder="0.00" onSave={(v) => setRate(x, v)} /><span className="small muted">/{unit}</span></td>
                    <td className="num"><b>{money(ls.reduce((a, l) => a + (l.unit_total || 0), 0))}</b></td>
                  </tr>
                );
              })}</tbody></table>
            <div className="row" style={{ marginTop: 8 }}>
              <button className="small" onClick={async () => { await api.put("/unit-rates", s.unit_rates); toast("Saved as your default prices for new projects"); }}>Save as my default prices</button>
            </div>
          </div>
          <div className="card">
            <h3>Totals</h3>
            <table className="steps"><tbody>
              {est.steps.map((st: Row, i: number) => <tr key={i} className={i === est.steps.length - 1 ? "total" : ""}><td className="small">{st.label}</td><td className="num">{money(st.amount)}</td></tr>)}
            </tbody></table>
            {est.alternates.length > 0 && <div className="small" style={{ marginTop: 6 }}>{est.alternates.map((a: Row) => <div key={a.alternate}>{a.alternate}: {a.net_price >= 0 ? "add" : "deduct"} <b>{money(Math.abs(a.net_price))}</b> (not in base bid)</div>)}</div>}
            {unitMode && t.cost > 0 && <div className="small muted" style={{ marginTop: 6 }}>Cost check (price book): about {money(t.cost)} cost → {money(t.final_price - t.cost - (t.allowances || 0))} profit.</div>}
            <div className="row" style={{ marginTop: 10 }}>
              {goTab && <button className="primary" onClick={() => goTab("Proposal")}>Make the proposal →</button>}
            </div>
          </div>
        </div>
        <div className="card">
          <h3>By room and section</h3>
          {!lines.length && <div className="small muted">No approved measurements yet. Measure on the Takeoff tab, then approve them (or use "Approve all ready" above).</div>}
          {rooms.map((g) => {
            const sub = g.lines.reduce((a, l) => a + (l.unit_total || 0), 0);
            return (
              <div key={g.key} style={{ marginBottom: 14 }}>
                <div className="row" style={{ justifyContent: "space-between", borderBottom: "2px solid var(--ink)", paddingBottom: 2 }}>
                  <b>{g.title}</b><b>{unitMode ? money(sub) : ""}</b></div>
                <table><thead><tr><th>Section</th><th className="num">Quantity</th><th className="num">Coats</th><th className="num">Paint</th>
                  {unitMode && <><th className="num">$ / unit</th><th className="num">Total</th></>}</tr></thead>
                  <tbody>{g.lines.map((l) => (
                    <tr key={l.measurement_id}>
                      <td className="small">{SURF_LABEL[l.surface] || l.surface}{l.elevation && l.room_number ? ` (${l.elevation})` : ""}{l.finish_tag ? <span className="muted"> · {l.finish_tag}</span> : ""}
                        {(l.color_code || l.color_name) && <span className="muted"> · {[l.color_code, l.color_name].filter(Boolean).join(" ")}</span>}</td>
                      <td className="num small">{num(l.quantity, 0)} {l.unit}</td>
                      <td className="num small">{l.coats || "–"}{l.primer_coats ? ` +${l.primer_coats}p` : ""}</td>
                      <td className="num small" title={l.gal_estimated ? `Estimated at ${s.default_coverage_sf_per_gal} SF/gal (no product picked)` : "From the price book product coverage"}>
                        {gal(l) ? `${num(gal(l), 1)} gal` : "–"}{l.gal_estimated ? "*" : ""}</td>
                      {unitMode && <>
                        <td className="num"><RateInput w={70} value={s.line_rates?.[String(l.measurement_id)]} placeholder={l.unit_rate_source === "line" ? "" : (s.unit_rates?.[l.surface] ?? "").toString()} onSave={(v) => setLineRate(l.measurement_id, v)} /></td>
                        <td className="num small"><b>{l.unit_rate == null ? <span className="warn">no price</span> : money(l.unit_total)}</b></td>
                      </>}
                    </tr>))}</tbody></table>
              </div>
            );
          })}
          <div className="small muted">* gallons estimated at {s.default_coverage_sf_per_gal} SF per gallon per coat (+{s.waste_pct}% waste) where no paint product is picked. Type a price on a line to price just that line differently; leave it blank to use the section price.</div>
        </div>
      </div>
    </div>
  );
}
