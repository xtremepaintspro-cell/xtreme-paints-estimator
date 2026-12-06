import React, { useEffect, useState } from "react";
import { api, Row, money, num } from "../api";
import { Badge, useUI } from "../components/ui";
import { CompanySetup, ProjectProposal } from "./ProposalSetup";

export default function Proposal({ pid, goTab }: { pid: number; goTab: (t: any) => void }) {
  const [view, setView] = useState<"review" | "project" | "company">("review");
  const nav = (
    <div className="row" style={{ marginBottom: 10 }}>
      {([["review", "Review & revisions"], ["project", "Proposal for this project"], ["company", "Company & default terms"]] as const).map(([k, l]) => (
        <button key={k} className={`small ${view === k ? "on" : ""}`} onClick={() => setView(k)}>{l}</button>))}
      <span style={{ flex: 1 }} />
      <a className="small" href={`/api/projects/${pid}/proposal-preview.pdf`} target="_blank">Preview proposal PDF (unsaved)</a>
    </div>
  );
  return (
    <>
      {nav}
      {view === "review" && <ProposalReview pid={pid} goTab={goTab} setView={setView} />}
      {view === "project" && <ProjectProposal pid={pid} onOpenCompany={() => setView("company")} />}
      {view === "company" && <CompanySetup />}
    </>
  );
}

function ProposalReview({ pid, goTab, setView }: { pid: number; goTab: (t: any) => void; setView: (v: any) => void }) {
  const { ask, toast } = useUI();
  const [check, setCheck] = useState<Row[]>([]);
  useEffect(() => { api.get(`/projects/${pid}/proposal`).then((r) => setCheck(r.checklist)); }, [pid]);
  const [rv, setRv] = useState<Row | null>(null);
  const [revs, setRevs] = useState<Row[]>([]);
  const load = () => Promise.all([api.get(`/projects/${pid}/review`), api.get(`/projects/${pid}/revisions`)]).then(([a, b]) => { setRv(a); setRevs(b); });
  useEffect(() => { load(); }, [pid]);
  if (!rv) return <div className="empty">Loading…</div>;

  const save = async (approve: boolean) => {
    let ack = "";
    if (approve && rv.blockers.length) {
      const v = await ask({ title: `Approve with ${rv.blockers.length} open item(s)?`, ok: "Approve bid",
        message: <div style={{ maxHeight: 220, overflow: "auto" }}>{rv.blockers.map((b: string, i: number) => <div key={i} className="notice blocker small">{b}</div>)}</div>,
        fields: [{ name: "ack", label: "Acknowledgement (why the bid can go out with these open; saved with the revision)", type: "textarea", required: true }] });
      if (!v) return;
      ack = v.ack;
    }
    const lv = await ask({ title: approve ? "Approve and freeze this estimate" : "Save draft revision", ok: "Save",
      message: <div className="small">The revision freezes quantities, scope, price book rows and settings. Later price-book or takeoff changes do not alter it.</div>,
      fields: [{ name: "label", label: "Label", value: approve ? "Bid" : "Draft" }] });
    if (!lv) return;
    try {
      const r = await api.post(`/projects/${pid}/revisions`, { approve, acknowledgement: ack, label: lv.label });
      toast(`Revision ${r.number} saved – ${money(r.final_price)}`);
      load();
    } catch (e: any) { toast(e.message, true); }
  };
  const Section = ({ title, n, k, children }: { title: string; n: number; k: string; children: React.ReactNode }) => (
    <div className="card">
      <h3>{n === 0 ? "✓" : <Badge k={k}>{n}</Badge>} {title}</h3>
      {n > 0 && <div style={{ maxHeight: 220, overflow: "auto" }}>{children}</div>}
    </div>
  );

  return (
    <div className="split" style={{ gridTemplateColumns: "1fr 1fr" }}>
      <div>
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <div><div className="muted small">Live estimate</div><div className="big">{money(rv.final_price)}</div></div>
            <div className="row">
              <button onClick={() => save(false)}>Save draft revision</button>
              <button className="primary" onClick={() => save(true)}>Approve bid…</button>
            </div>
          </div>
          <div className="small" style={{ marginTop: 8 }}>
            {rv.approved_measurements} approved measurements · {Object.entries(rv.approved_totals).map(([u, q]) => `${num(q as number, 0)} ${u}`).join(" · ")}
          </div>
          {rv.blockers.length === 0 ? <div className="notice ok">Ready: no open blockers.</div>
            : <div className="notice warning">{rv.blockers.length} item(s) need attention before approval, or an acknowledgement.</div>}
        </div>
        <Section title="Scope items without an approved quantity" n={rv.items_without_quantity.length} k="blocker">
          {rv.items_without_quantity.map((x: Row) => <div key={x.id} className="small">• {x.label}</div>)}
          <button className="small" onClick={() => goTab("Takeoff")}>Go to Takeoff</button>
        </Section>
        <Section title="Measurements not approved" n={rv.unapproved_measurements.length} k="warning">
          {rv.unapproved_measurements.map((x: Row) => <div key={x.id} className="small">• {x.label} <Badge k={x.status} /> {(x.problems || [])[0] && <span className="err">{x.problems[0]}</span>}</div>)}
        </Section>
        <Section title="Blocking findings (conflicts, distortion)" n={rv.findings.blocker.length} k="blocker">
          {rv.findings.blocker.map((f: Row) => <div key={f.id} className="small">• {f.message}</div>)}
          <button className="small" onClick={() => goTab("Documents")}>Review in Documents</button>
        </Section>
        <Section title="Open scope issues (missing info, color by owner…)" n={rv.open_item_issues.length} k="warning">
          {rv.open_item_issues.map((x: Row, i: number) => <div key={i} className="small">• <b>{x.label}</b>: {x.issue}</div>)}
          <button className="small" onClick={() => goTab("Paint Scope")}>Go to Paint Scope</button>
        </Section>
        <Section title="Allowances in quantities (not from documents)" n={rv.allowances.length} k="allowance">
          {rv.allowances.map((x: Row) => <div key={x.id} className="small">• {x.label}: {x.note}</div>)}
        </Section>
        <Section title="Warnings" n={rv.findings.warning.length + rv.estimate_warnings.length} k="warning">
          {rv.estimate_warnings.map((w: string, i: number) => <div key={i} className="small">• {w}</div>)}
          {rv.findings.warning.map((f: Row) => <div key={f.id} className="small">• {f.message}</div>)}
        </Section>
      </div>
      <div>
        {check.length > 0 && <div className="card">
          <h3>Before you send the proposal</h3>
          {check.map((c, i) => <div key={i} className={`notice ${c.level} small`}>{c.message}</div>)}
          <div className="row"><button className="small" onClick={() => setView("company")}>Company & default terms</button>
            <button className="small" onClick={() => setView("project")}>Proposal for this project</button></div>
        </div>}
        <div className="card">
          <h3>Estimate revisions</h3>
          {!revs.length && <div className="small muted">No saved revisions. Exports are made from saved revisions so they always match a frozen set of inputs.</div>}
          <table>
            <thead><tr><th>Rev</th><th>Label</th><th>Saved</th><th className="num">Price</th><th>Exports</th></tr></thead>
            <tbody>{revs.map((r) => (
              <tr key={r.id}>
                <td><b>{r.number}</b></td>
                <td>{r.label} {r.approved ? <Badge k="approved">approved</Badge> : <Badge k="draft">draft</Badge>}
                  {(r.acknowledgements || []).map((a: Row, i: number) => <div key={i} className="small muted" title={a.blockers.join("\n")}>Acknowledged {a.blockers.length} open item(s): {a.note}</div>)}</td>
                <td className="small">{r.created_at.slice(0, 16).replace("T", " ")}</td>
                <td className="num"><b>{money(r.final_price)}</b></td>
                <td className="small">
                  <div><a href={`/api/revisions/${r.id}/proposal.pdf`} target="_blank">Customer proposal (PDF)</a></div>
                  <div><a href={`/api/revisions/${r.id}/materials.csv`}>Material order (CSV)</a></div>
                  <div><a href={`/api/revisions/${r.id}/internal.csv`}>Internal estimate (CSV)</a></div>
                </td>
              </tr>
            ))}</tbody>
          </table>
          <div className="small muted" style={{ marginTop: 8 }}>The customer proposal is a full commercial proposal: cover page, cover letter, pricing, scope, paint systems, inclusions, exclusions, qualifications, schedule, payment terms, warranty, insurance, extra-work rates, terms and conditions, and signature page. It never shows your costs, hours, markup or profit.</div>
        </div>
      </div>
    </div>
  );
}
