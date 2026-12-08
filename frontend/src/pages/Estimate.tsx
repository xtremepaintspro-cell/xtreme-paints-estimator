import React, { useEffect, useState } from "react";
import { api, Row, money, num } from "../api";
import { Badge, useUI } from "../components/ui";
import EstimateTakeoff from "./EstimateTakeoff";
import AutoQuote from "./AutoQuote";

const PB_TYPES = ["material", "sundry", "labor_rate", "production", "equipment"];

export default function Estimate({ pid, goTab }: { pid: number; goTab?: (t: any) => void }) {
  const { toast, ask } = useUI();
  const [s, setS] = useState<Row | null>(null);
  const [est, setEst] = useState<Row | null>(null);
  const [pb, setPb] = useState<Row[]>([]);
  const [view, setView] = useState<"auto" | "takeoff" | "summary" | "lines" | "materials" | "settings" | "pricebook">("takeoff");
  const [dirty, setDirty] = useState(false);
  const [pbType, setPbType] = useState("material");

  const loadEst = () => api.get(`/projects/${pid}/estimate`).then(setEst).catch((e) => toast(e.message, true));
  const loadPb = () => api.get(`/pricebook`).then(setPb);
  useEffect(() => { api.get(`/projects/${pid}/estimate-settings`).then(setS); loadEst(); loadPb(); }, [pid]);

  const set = (k: string, v: any) => { setS({ ...s!, [k]: v }); setDirty(true); };
  const saveSettings = async () => {
    const clean = { ...s!, ...Object.fromEntries((["inclusions", "exclusions", "qualifications"] as const).map((k) => [k, (s![k] || []).map((x: string) => x.trim()).filter(Boolean)])) };
    try { setS(await api.put(`/projects/${pid}/estimate-settings`, clean)); setDirty(false); await loadEst(); toast("Recalculated"); }
    catch (e: any) { toast(e.message, true); }
  };
  const override = async (target: string, label: string, current?: number) => {
    const v = await ask({ title: `Override ${label}`, message: current != null ? `Calculated: ${num(current)}` : undefined,
      fields: [{ name: "value", label: "New value", type: "number", required: true }, { name: "reason", label: "Reason (shown in the internal estimate)", type: "textarea", required: true }] });
    if (!v) return;
    const ov = [...(s!.overrides || []).filter((o: Row) => o.target !== target), { target, value: Number(v.value), reason: v.reason }];
    const ns = await api.put(`/projects/${pid}/estimate-settings`, { ...s, overrides: ov });
    setS(ns); loadEst();
  };
  if (!s || !est) return <div className="empty">Loading…</div>;
  const t = est.totals;
  const pct = (k: string, label: string) => (
    <label>{label}<input type="number" step="any" value={s[k]} onChange={(e) => set(k, e.target.value === "" ? 0 : Number(e.target.value))} /></label>);

  return (
    <>
      <div className="row" style={{ marginBottom: 12 }}>
        {(["auto", "takeoff", "summary", "lines", "materials", "settings", "pricebook"] as const).map((v) => (
          <button key={v} className={view === v ? "on" : ""} onClick={() => { setView(v); if (v !== "takeoff" && v !== "auto") { api.get(`/projects/${pid}/estimate-settings`).then(setS); loadEst(); } }}>
            {{ auto: "Auto quote", takeoff: "Takeoff & unit prices", summary: t.price_method === "unit" ? "Cost check" : "Summary", lines: `Line items (${est.lines.length})`, materials: "Material order", settings: "Rates & markups", pricebook: "Price book" }[v]}</button>
        ))}
        <span style={{ flex: 1 }} />
        <span className="big">{money(t.final_price)}</span>
      </div>
      {est.warnings.length > 0 && view !== "takeoff" && view !== "auto" && <div className="card">{est.warnings.map((w: string, i: number) => <div key={i} className="notice warning small">{w}</div>)}</div>}
      {view === "auto" && <AutoQuote pid={pid} current={t.final_price} goView={(v) => { setView(v); loadEst(); }} />}
      {view === "takeoff" && <EstimateTakeoff pid={pid} goTab={goTab} onChanged={() => { loadEst(); api.get(`/projects/${pid}/estimate-settings`).then(setS); }} />}

      {view === "summary" && (
        <div className="grid2">
          <div className="card">
            <h3>How the price is built</h3>
            <table className="steps"><tbody>
              {est.steps.map((st: Row, i: number) => (
                <tr key={i} className={/price|total/i.test(st.label) && i === est.steps.length - 1 ? "total" : ""}>
                  <td>{st.label}</td><td className="num">{money(st.amount)}</td></tr>
              ))}
            </tbody></table>
            <div className="small" style={{ marginTop: 10 }}>
              <div className="row" style={{ justifyContent: "space-between" }}><span>Cost (direct + overhead + contingency)</span><b>{money(t.cost)}</b></div>
              <div className="row" style={{ justifyContent: "space-between" }}><span>Price with {s.markup_pct}% markup on cost</span><span className={t.pricing_mode === "markup" ? "" : "muted"}>{money(t.price_if_markup)}</span></div>
              <div className="row" style={{ justifyContent: "space-between" }}><span>Price for {s.target_margin_pct}% target margin = cost ÷ (1 − {s.target_margin_pct / 100})</span><span className={t.pricing_mode === "margin" ? "" : "muted"}>{money(t.price_if_margin)}</span></div>
              <div className="row" style={{ justifyContent: "space-between" }}><span>Using: <b>{t.pricing_mode}</b> → profit {money(t.profit)} = {t.gross_margin_pct}% margin / {t.markup_on_cost_pct}% markup</span></div>
              <div className="row" style={{ justifyContent: "space-between" }}><span>Labor hours</span><b>{num(t.labor_hours, 1)}</b></div>
            </div>
            <div className="row" style={{ marginTop: 10 }}>
              <button className="small" onClick={() => override("final_price", "final price", t.final_price)}>Override final price…</button>
            </div>
            {est.overrides_applied.length > 0 && <><h4>Overrides applied</h4>{est.overrides_applied.map((o: Row, i: number) => (
              <div key={i} className="notice info small">{o.target} = {o.value} — {o.reason} <button className="link small" onClick={async () => {
                const ns = await api.put(`/projects/${pid}/estimate-settings`, { ...s, overrides: s.overrides.filter((x: Row) => x.target !== o.target) }); setS(ns); loadEst();
              }}>remove</button></div>))}</>}
          </div>
          <div>
            <div className="card">
              <h3>Alternates (priced separately)</h3>
              {!est.alternates.length && <div className="small muted">No alternates with approved quantities.</div>}
              {est.alternates.map((a: Row) => (
                <div key={a.alternate} style={{ marginBottom: 10 }}>
                  <div className="row" style={{ justifyContent: "space-between" }}><b>{a.alternate}</b><b>{a.net_price >= 0 ? "ADD " : "DEDUCT "}{money(Math.abs(a.net_price))}</b></div>
                  <div className="small">{a.description}</div><div className="small muted">{a.calc}</div>
                </div>
              ))}
            </div>
            <div className="card">
              <h3>Allowances (added after markup)</h3>
              {(s.allowances || []).map((a: Row, i: number) => (
                <div key={i} className="row" style={{ marginBottom: 4 }}>
                  <input style={{ flex: 1 }} value={a.description} onChange={(e) => set("allowances", s.allowances.map((x: Row, j: number) => j === i ? { ...x, description: e.target.value } : x))} />
                  <input type="number" style={{ width: 110 }} value={a.amount} onChange={(e) => set("allowances", s.allowances.map((x: Row, j: number) => j === i ? { ...x, amount: Number(e.target.value) } : x))} />
                  <button className="small" onClick={() => set("allowances", s.allowances.filter((_: any, j: number) => j !== i))}>×</button>
                </div>
              ))}
              <div className="row"><button className="small" onClick={() => set("allowances", [...(s.allowances || []), { description: "Allowance", amount: 0 }])}>+ allowance</button>
                {dirty && <button className="small primary" onClick={saveSettings}>Save & recalculate</button>}</div>
            </div>
          </div>
        </div>
      )}

      {view === "lines" && (
        <div className="card">
          <div className="scroll" style={{ maxHeight: "calc(100vh - 240px)" }}>
            <table>
              <thead><tr><th>Item</th><th className="num">Qty</th><th>Basis</th><th>Products</th><th className="num">Primer gal</th><th className="num">Finish gal</th>
                <th className="num">Hours</th><th className="num">Material</th><th className="num">Labor</th><th /></tr></thead>
              <tbody>{est.lines.map((l: Row) => (
                <tr key={l.measurement_id}>
                  <td>{l.label}{l.alternate && <> <Badge k="info">{l.alternate}</Badge></>}{l.inherited_from_base && <div className="small muted">quantity from base item</div>}
                    {l.warnings.map((w: string, i: number) => <div key={i} className="small warn">{w}</div>)}</td>
                  <td className="num">{num(l.quantity, 0)} {l.unit}{l.unit !== "SF" && <div className="small muted">{num(l.material_sf, 0)} SF paint</div>}</td>
                  <td><Badge k={l.basis} />{l.height_basis === "allowance" && <div><Badge k="allowance">height allowance</Badge></div>}</td>
                  <td className="small">{l.finish_code}{l.primer_code && <div className="muted">{l.primer_code}</div>}<div className="muted">{l.color_name} {l.sheen}</div></td>
                  <td className="num">{num(l.primer_gal, 1)}</td><td className="num">{num(l.finish_gal, 1)}</td>
                  <td className="num" title={Object.entries(l.hours).map(([k, v]) => `${k} ${v}`).join(", ")}>{num(l.labor_hours, 1)}
                    {l.labor_hours !== l.computed_hours && <div className="small warn">calc {num(l.computed_hours, 1)}</div>}</td>
                  <td className="num">{money(l.material_cost)}</td><td className="num">{money(l.labor_cost)}</td>
                  <td><button className="small" onClick={() => override(`labor_hours:${l.measurement_id}`, `labor hours for ${l.label}`, l.computed_hours)}>Hours…</button></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          <div className="small muted" style={{ marginTop: 6 }}>Gallons = paintable SF × coats ÷ coverage × (1 + waste). Hours = SF ÷ production rate per activity (prep, protect, prime, finish, cleanup). Hover hours for the split.</div>
        </div>
      )}

      {view === "materials" && (
        <div className="card">
          <h3>Material order (by product and color, rounded to packages)</h3>
          <table>
            <thead><tr><th>Product</th><th>Color</th><th>Sheen</th><th className="num">Needed gal</th><th>Packages</th><th className="num">Cost</th><th>Price source</th></tr></thead>
            <tbody>{est.materials.map((m: Row, i: number) => (
              <tr key={i} className={m.included ? "" : "dim"}>
                <td><b>{m.code}</b><div className="small">{m.description}</div></td><td>{m.color_name} {m.color_code}</td><td>{m.sheen}</td>
                <td className="num">{num(m.gallons, 1)}</td>
                <td>{m.packages.map((p: Row, j: number) => <div key={j} className="small">{p.count} × {p.size_gal} gal @ {money(p.unit_price)}
                  <button className="link small" onClick={() => override(`material_package_price:${m.code}:${p.size_gal}`, `${m.code} ${p.size_gal} gal price`, p.unit_price)}> edit</button></div>)}</td>
                <td className="num">{money(m.cost)}{!m.included && <div className="small">by others</div>}</td>
                <td className="small muted">{m.price_source}<div>{m.effective_date}</div></td>
              </tr>
            ))}</tbody>
          </table>
          <h4>Sundries & consumables</h4>
          <table><tbody>{est.sundries.map((x: Row, i: number) => (
            <tr key={i} className={x.included ? "" : "dim"}><td>{x.description}</td><td className="small muted">{num(x.basis_qty, 0)} {x.basis} ÷ {x.per_package}/pkg</td><td className="num">{x.packages} @ {money(x.unit_price)}</td><td className="num">{money(x.extended)}</td></tr>
          ))}</tbody></table>
          <h4>Equipment</h4>
          <table><tbody>{est.equipment.map((x: Row, i: number) => (
            <tr key={i}><td>{x.description}</td><td className="num">{x.days} days @ {money(x.rate)}</td><td className="num">{money(x.extended)}</td></tr>
          ))}</tbody></table>
        </div>
      )}

      {view === "settings" && (
        <div className="card">
          <div className="grid2">
            <div>
              <h4>Bid type & pricing</h4>
              <div className="grid2" style={{ gap: 8 }}>
                <label>Bid type<select value={s.bid_type} onChange={(e) => set("bid_type", e.target.value)}>
                  <option value="standard">Standard (we supply material)</option><option value="labor_only">Labor only</option>
                  <option value="material_by_owner">Paint by owner</option><option value="material_by_gc">Paint by GC</option></select></label>
                <label>Price with<select value={s.pricing_mode} onChange={(e) => set("pricing_mode", e.target.value)}>
                  <option value="markup">Markup on cost</option><option value="margin">Target gross margin</option></select></label>
                {pct("markup_pct", "Markup % (on cost)")}{pct("target_margin_pct", "Target margin % (of price)")}
                {pct("overhead_pct", "Overhead %")}{pct("contingency_pct", "Contingency %")}
                {pct("waste_pct", "Paint waste %")}{pct("tax_pct", "Sales tax %")}
                <label>Tax applies to<select value={s.tax_applies_to} onChange={(e) => set("tax_applies_to", e.target.value)}>
                  {["materials", "materials_and_equipment", "none"].map((o) => <option key={o}>{o}</option>)}</select></label>
                <label>Labor rate code<select value={s.labor_rate_code} onChange={(e) => set("labor_rate_code", e.target.value)}>
                  {pb.filter((p) => p.record_type === "labor_rate").map((p) => <option key={p.id} value={p.code}>{p.code} ({money(p.rate)}/hr)</option>)}</select></label>
              </div>
              <h4>Project costs</h4>
              <div className="grid2" style={{ gap: 8 }}>
                {pct("mobilization", "Mobilization $")}{pct("travel_trips", "Travel trips")}{pct("travel_cost_per_trip", "Cost per trip $")}
                <label style={{ flexDirection: "row", alignItems: "center", gap: 6 }}><input type="checkbox" checked={s.night_work} onChange={(e) => set("night_work", e.target.checked)} /> Night / off-hours work</label>
                {pct("night_premium_pct", "Night labor premium %")}{pct("proposal_valid_days", "Proposal valid (days)")}
              </div>
              <h4>Equipment & lifts</h4>
              {(s.equipment || []).map((eq: Row, i: number) => (
                <div key={i} className="row" style={{ marginBottom: 4 }}>
                  <select value={eq.code} onChange={(e) => set("equipment", s.equipment.map((x: Row, j: number) => j === i ? { ...x, code: e.target.value } : x))}>
                    {pb.filter((p) => p.record_type === "equipment").map((p) => <option key={p.id} value={p.code}>{p.description} ({money(p.rate)}/day)</option>)}</select>
                  <input type="number" style={{ width: 70 }} value={eq.days} onChange={(e) => set("equipment", s.equipment.map((x: Row, j: number) => j === i ? { ...x, days: Number(e.target.value) } : x))} /> days
                  <button className="small" onClick={() => set("equipment", s.equipment.filter((_: any, j: number) => j !== i))}>×</button>
                </div>
              ))}
              <button className="small" onClick={() => set("equipment", [...(s.equipment || []), { code: pb.find((p) => p.record_type === "equipment")?.code, days: 1 }])}>+ equipment</button>
            </div>
            <div>
              {(["inclusions", "exclusions", "qualifications"] as const).map((k) => (
                <label key={k} style={{ marginBottom: 10 }}>{k[0].toUpperCase() + k.slice(1)} (one per line, printed on the proposal)
                  <textarea style={{ minHeight: 110 }} value={(s[k] || []).join("\n")} onChange={(e) => set(k, e.target.value.split("\n"))} /></label>
              ))}
              <div className="notice info small">Company details, logo, payment terms, warranty and contract terms are now set in <b>Proposal → Company & default terms</b>.</div>
            </div>
          </div>
          <div className="row" style={{ marginTop: 12 }}>
            <button className="primary" disabled={!dirty} onClick={saveSettings}>Save & recalculate</button>
            {dirty && <span className="small warn">Unsaved changes</span>}
          </div>
        </div>
      )}

      {view === "pricebook" && (
        <div className="card">
          <div className="row" style={{ marginBottom: 8 }}>
            {PB_TYPES.map((tp) => <button key={tp} className={`small ${pbType === tp ? "on" : ""}`} onClick={() => setPbType(tp)}>{tp.replace("_", " ")} ({pb.filter((p) => p.record_type === tp).length})</button>)}
            <span style={{ flex: 1 }} />
            <label className="small" style={{ flexDirection: "row", alignItems: "center", cursor: "pointer", color: "var(--blue)" }}>Import CSV…
              <input type="file" accept=".csv" hidden onChange={async (e) => {
                const f = e.target.files?.[0]; if (!f) return;
                const replace = await ask({ title: `Import ${f.name}`, fields: [{ name: "mode", label: "Mode", type: "select", options: ["merge", "replace"] }],
                  message: "Merge adds new rows and updates rows with the same code, package size and effective date (price history is kept). Replace deletes the current price book first.", ok: "Import" });
                if (!replace) return;
                const fd = new FormData(); fd.append("file", f);
                const r = await fetch(`/api/pricebook/import?mode=${replace.mode}`, { method: "POST", body: fd });
                const j = await r.json();
                if (!r.ok) toast(j.detail, true); else { toast(`Imported ${j.imported} rows`); loadPb(); loadEst(); }
                e.target.value = "";
              }} /></label>
            <a className="small" href="/api/pricebook/export.csv">Export CSV</a>
            <a className="small" href="/api/pricebook/sample.csv">Sample CSV</a>
            <button className="small primary" onClick={async () => {
              const v = await ask({ title: "Add supplier quote / price", message: <div className="small">A quote with a newer effective date replaces older prices for the same code and package size. Older rows stay as history.</div>,
                fields: [{ name: "record_type", label: "Type", type: "select", options: PB_TYPES, value: pbType }, { name: "code", label: "Code (same as the item it prices)", required: true },
                  { name: "description", label: "Description" }, { name: "package_size", label: "Package size (gal)", type: "number" }, { name: "package_price", label: "Package price $", type: "number" },
                  { name: "coverage_sf_per_gal", label: "Coverage SF/gal (materials)", type: "number" }, { name: "rate", label: "Rate $ (labor/equipment)", type: "number" },
                  { name: "price_source", label: "Source (supplier, quote #)", required: true }, { name: "effective_date", label: "Effective date", value: new Date().toISOString().slice(0, 10), required: true }] });
              if (!v) return;
              const base = pb.filter((p) => p.code === v.code).slice(-1)[0] || {};
              const body = { ...base, ...Object.fromEntries(Object.entries(v).filter(([, x]) => x !== "")), is_quote: 1 };
              delete (body as Row).id;
              await api.post("/pricebook/items", body).then(() => { toast("Quote added – estimate recalculated"); loadPb(); loadEst(); }).catch((e) => toast(e.message, true));
            }}>Add supplier quote</button>
          </div>
          <div className="scroll" style={{ maxHeight: "calc(100vh - 260px)" }}>
            <table>
              <thead><tr><th>Code</th><th>Description</th>
                {pbType === "material" && <><th>Category</th><th className="num">Pkg gal</th><th className="num">Pkg price</th><th className="num">SF/gal</th></>}
                {pbType === "sundry" && <><th>Basis</th><th className="num">Per pkg</th><th className="num">Pkg price</th></>}
                {pbType === "production" && <><th>Activity</th><th>Surface</th><th className="num">Rate</th><th>Unit</th><th className="num">Crew</th></>}
                {(pbType === "labor_rate" || pbType === "equipment") && <th className="num">Rate</th>}
                <th>Source</th><th>Effective</th><th /></tr></thead>
              <tbody>{pb.filter((p) => p.record_type === pbType).map((p) => {
                const cell = (k: string) => <input className="cell" style={{ width: 80, textAlign: "right" }} defaultValue={p[k] ?? ""} key={`${p.id}-${k}-${p[k]}`}
                  onBlur={async (e) => { if (String(p[k] ?? "") !== e.target.value) { await api.patch(`/pricebook/items/${p.id}`, { [k]: e.target.value }).catch((x) => toast(x.message, true)); loadPb(); loadEst(); } }} />;
                return (
                  <tr key={p.id}><td><b>{p.code}</b>{p.is_quote ? <> <Badge k="ok">quote</Badge></> : null}</td><td className="small">{p.description}<div className="muted">{p.manufacturer}</div></td>
                    {pbType === "material" && <><td className="small">{p.category}</td><td className="num">{p.package_size}</td><td className="num">{cell("package_price")}</td><td className="num">{cell("coverage_sf_per_gal")}</td></>}
                    {pbType === "sundry" && <><td>{p.usage_basis}</td><td className="num">{cell("usage_per_package")}</td><td className="num">{cell("package_price")}</td></>}
                    {pbType === "production" && <><td>{p.activity}</td><td>{p.surface}</td><td className="num">{cell("production_rate")}</td><td className="small">{p.production_unit}</td><td className="num">{cell("crew_size")}</td></>}
                    {(pbType === "labor_rate" || pbType === "equipment") && <td className="num">{cell("rate")}</td>}
                    <td className="small muted">{p.price_source}</td><td className="small">{p.effective_date}</td>
                    <td><button className="small" onClick={async () => {
                      if (!(await ask({ title: `Delete price row ${p.code} (${p.effective_date})?`, fields: [], ok: "Delete", message: "Saved estimate revisions keep their frozen prices; the live estimate will use the next-latest row." }))) return;
                      await api.del(`/pricebook/items/${p.id}`); loadPb(); loadEst(); }}>×</button></td>
                  </tr>);
              })}</tbody>
            </table>
          </div>
        </div>
      )}
    </>
  );
}
