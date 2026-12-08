import React, { useEffect, useState } from "react";
import { api, Row, money, num } from "../api";
import { useUI } from "../components/ui";

const SURF: Record<string, string> = {
  wall: "Walls", ceiling: "Ceilings", door: "Doors (per face)", frame: "Door frames", trim: "Base / trim", exterior_wall: "Exterior walls",
  exposed_structure: "Exposed structure", specialty: "Specialty",
};
const SRC: Record<string, string> = { starter: "starter price", company: "your default", project: "this project", line: "line price" };
const STATUS: Record<string, string> = { approved: "approved", draft: "measured", suggested: "suggested", estimated: "estimated" };

// What the system thinks the job costs right now: every measurement (approved or not), rooms estimated from the
// schedule where nothing is measured, priced at your prices or the starter prices, with a low-high range.
export default function AutoQuote({ pid, current, goView }: { pid: number; current: number; goView: (v: any) => void }) {
  const { toast, ask } = useUI();
  const [d, setD] = useState<Row | null>(null);
  const [busy, setBusy] = useState(false);
  const [showLines, setShowLines] = useState(false);
  const load = () => api.get(`/projects/${pid}/auto-quote`).then(setD).catch((e) => toast(e.message, true));
  useEffect(() => { load(); }, [pid]);
  const runIt = async (read_plans: boolean) => {
    setBusy(true);
    try { await api.post(`/projects/${pid}/auto-quote`, { read_plans }); await load(); toast("Auto quote updated"); }
    catch (e: any) { toast(e.message, true); }
    setBusy(false);
  };
  const result = async (outcome: string) => {
    let final_price: any = null;
    if (outcome === "won") {
      const v = await ask({ title: "Bid won", message: "What was the final contract price? The auto quote learns from it.",
        fields: [{ name: "price", label: "Final price ($)", type: "number", required: false }] });
      if (!v) return;
      final_price = v.price === "" || v.price == null ? null : Number(v.price);
    }
    try { await api.post(`/projects/${pid}/bid-result`, { outcome, final_price }); await load(); toast(outcome === "pending" ? "Cleared" : `Marked ${outcome}`); }
    catch (e: any) { toast(e.message, true); }
  };
  if (!d) return <div className="empty">Loading…</div>;
  const q = d.quote;
  const L = d.learned;

  return (
    <>
      <div className="card">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div>
            <h3 style={{ margin: 0 }}>Auto quote</h3>
            <div className="small muted">A quick price from everything the system knows so far, including measurements not yet approved. It never changes your estimate.</div>
          </div>
          <div className="row">
            <button className="primary" disabled={busy} onClick={() => runIt(true)}>{busy ? "Working…" : q ? "Read plans & update" : "Make auto quote"}</button>
            {q && <button disabled={busy} onClick={() => runIt(false)} title="Recalculate without reading the plans again">Recalculate</button>}
          </div>
        </div>
        {!q && <div className="notice info small" style={{ marginTop: 10 }}>
          Click <b>Make auto quote</b>. The system reads the calibrated floor plans for rooms and walls, counts doors from the door schedule,
          estimates any room that is not measured from its size in the room schedule, and prices it all.</div>}
      </div>

      {q && (
        <>
          <div className="card">
            <div className="row" style={{ gap: 0, alignItems: "stretch" }}>
              {[["Low", q.low], ["Likely", q.likely], ["High", q.high]].map(([k, v]) => (
                <div key={k as string} style={{ flex: 1, textAlign: "center", padding: "6px 0", borderRight: k !== "High" ? "1px solid var(--line)" : "none" }}>
                  <div className="small muted">{k}</div>
                  <div style={{ fontSize: k === "Likely" ? 30 : 20, fontWeight: 700 }}>{money(v as number)}</div>
                </div>
              ))}
            </div>
            <div className="small muted" style={{ marginTop: 8, textAlign: "center" }}>
              Paint needed ≈ {num(q.gallons, 0)} gal · made {new Date(q.generated_at).toLocaleString()}
              {current > 0 && <> · your estimate now: <b>{money(current)}</b> ({current >= q.likely ? "+" : "−"}{num(Math.abs(current - q.likely) / q.likely * 100, 0)}% vs likely)</>}
              {q.allowances > 0 && <> · includes {money(q.allowances)} allowances</>}
            </div>
            {q.learned?.adjustment !== 0 && q.learned?.adjustment != null && (
              <div className="notice ok small">Adjusted {q.learned.adjustment > 0 ? "up" : "down"} {money(Math.abs(q.learned.adjustment))} (x{q.learned.factor}) to match your {q.learned.bids} won bids.</div>)}
            {q.alternates?.length > 0 && <div className="small" style={{ marginTop: 6 }}>Alternates (not in the price): {q.alternates.map((a: Row) => `${a.alternate} ${a.net_price >= 0 ? "add" : "deduct"} ${money(Math.abs(a.net_price))}`).join(" · ")}</div>}
          </div>

          {(q.uncertain.length > 0 || q.notes.length > 0) && (
            <div className="card">
              <h3>What could move the price</h3>
              {q.uncertain.map((u: string, i: number) => <div key={i} className="notice warning small">{u}</div>)}
              {q.notes.map((u: string, i: number) => <div key={"n" + i} className="notice info small">{u}</div>)}
            </div>
          )}

          <div className="grid2">
            <div className="card">
              <h3>By surface</h3>
              <table><thead><tr><th>Surface</th><th className="num">Quantity</th><th className="num">Price</th><th className="num">Total</th></tr></thead>
                <tbody>{q.by_surface.map((s: Row) => (
                  <tr key={s.surface}><td>{SURF[s.surface] || s.surface}</td><td className="num">{num(s.quantity, 0)} {s.unit}</td>
                    <td className="num">{money(s.rate)}/{s.unit} <span className="small muted">{SRC[s.rate_source]}</span></td><td className="num">{money(s.amount)}</td></tr>))}
                </tbody></table>
            </div>
            <div className="card">
              <h3>How sure is it</h3>
              <table><thead><tr><th>Quantities from</th><th className="num">Lines</th><th className="num">Amount</th><th className="num">±</th></tr></thead>
                <tbody>{q.by_status.map((s: Row) => (
                  <tr key={s.status}><td>{s.label}</td><td className="num">{s.lines}</td><td className="num">{money(s.amount)}</td><td className="num">{s.spread_pct}%</td></tr>))}
                </tbody></table>
              <div className="small muted" style={{ marginTop: 6 }}>Approve measurements in Takeoff to narrow the range.</div>
            </div>
          </div>

          <div className="card">
            <div className="row" style={{ justifyContent: "space-between" }}>
              <h3 style={{ margin: 0 }}>Biggest rooms and areas</h3>
              <button className="small" onClick={() => setShowLines(!showLines)}>{showLines ? "Hide" : "Show"} every line ({q.lines.length})</button>
            </div>
            {!showLines ? (
              <table style={{ marginTop: 8 }}><thead><tr><th>Room / area</th><th className="num">Total</th><th className="num">Share</th></tr></thead>
                <tbody>{q.by_room.slice(0, 12).map((r: Row) => (
                  <tr key={r.room}><td>{r.room} {(r.name || "").toLowerCase().replace(/\b\w/g, (c: string) => c.toUpperCase())} {r.estimated && <span className="small warn">(estimated)</span>}</td>
                    <td className="num">{money(r.amount)}</td><td className="num">{q.raw ? num(r.amount / q.raw * 100, 0) : 0}%</td></tr>))}
                </tbody></table>
            ) : (
              <table style={{ marginTop: 8 }}><thead><tr><th>Line</th><th>From</th><th className="num">Qty</th><th className="num">Price</th><th className="num">Total</th></tr></thead>
                <tbody>{q.lines.map((l: Row, i: number) => (
                  <tr key={i}><td>{l.label}{l.note && <div className="small muted">{l.note}</div>}</td><td className="small">{STATUS[l.status]}</td>
                    <td className="num">{num(l.quantity, 0)} {l.unit}</td><td className="num">{l.rate != null ? money(l.rate) : "-"}</td><td className="num">{money(l.amount)}</td></tr>))}
                </tbody></table>
            )}
          </div>

          <div className="card">
            <h3>Prices used</h3>
            <div className="small muted">Starter prices are typical commercial prices (labor + paint) until you enter your own. Doors are priced per face (one side of one door).</div>
            <div className="row" style={{ marginTop: 6 }}>
              {q.rates.map((r: Row) => <span key={r.surface} className="small" style={{ border: "1px solid var(--line)", borderRadius: 4, padding: "2px 8px" }}>
                {SURF[r.surface]}: <b>{money(r.rate)}/{r.unit}</b> <span className="muted">{SRC[r.source]}</span></span>)}
            </div>
            <div className="row" style={{ marginTop: 10 }}>
              <button className="small" onClick={async () => { await api.post(`/projects/${pid}/auto-quote/use-prices`); toast("Prices copied into this project's unit prices"); }}>Use these prices for this project's estimate</button>
              <button className="small" onClick={() => goView("takeoff")}>Change prices…</button>
            </div>
          </div>

          <div className="card">
            <h3>Did you get the job?</h3>
            <div className="small muted">Mark the result once you know. Won bids teach the auto quote your real prices
              {L?.bids ? ` (learned from ${L.bids} won bid${L.bids === 1 ? "" : "s"} so far, x${L.factor})` : " (needs 2 won bids to start adjusting)"}.</div>
            <div className="row" style={{ marginTop: 8 }}>
              <button className={d.result?.outcome === "won" ? "on" : ""} onClick={() => result("won")}>Won</button>
              <button className={d.result?.outcome === "lost" ? "on" : ""} onClick={() => result("lost")}>Lost</button>
              {d.result && <button className="small" onClick={() => result("pending")}>Clear</button>}
              {d.result?.final_price != null && <span className="small muted">Final price recorded: {money(d.result.final_price)}</span>}
            </div>
          </div>
        </>
      )}
    </>
  );
}
