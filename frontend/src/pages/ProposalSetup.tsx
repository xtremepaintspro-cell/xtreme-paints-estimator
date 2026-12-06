import React, { useEffect, useState } from "react";
import { api, Row } from "../api";
import { useUI } from "../components/ui";

// Section definitions shared by the company template editor and the per-project override editor.
const SECTIONS: { key: string; label: string; kind: "text" | "line" | "list" | "rates" | "terms"; help?: string }[] = [
  { key: "title", label: "Proposal title", kind: "line" },
  { key: "cover_letter", label: "Cover letter", kind: "text", help: "Blank line = new paragraph." },
  { key: "scope_summary", label: "Scope of work – opening paragraph", kind: "text" },
  { key: "schedule", label: "Schedule assumptions", kind: "list" },
  { key: "payment_terms", label: "Payment terms", kind: "list" },
  { key: "warranty", label: "Warranty", kind: "text" },
  { key: "insurance", label: "Insurance and bonds", kind: "list" },
  { key: "unit_prices", label: "Unit prices (add / deduct)", kind: "rates", help: "Rows without a price are left off." },
  { key: "tm_rates", label: "Extra work (time & material) rates", kind: "rates", help: "Rows without a rate are left off." },
  { key: "terms", label: "Terms and conditions", kind: "terms" },
  { key: "governing_state", label: "Governing law – state", kind: "line", help: "e.g. Texas. Blank = 'the state in which the Project is located'." },
  { key: "acceptance_text", label: "Acceptance paragraph", kind: "text" },
];
const PLACEHOLDERS = "{company} {project} {location} {owner} {recipient} {attention} {attention_or_team} {base_bid} {valid_days} {valid_until} {bid_date} {date} {state}";

function SectionEditor({ kind, value, onChange }: { kind: string; value: any; onChange: (v: any) => void }) {
  if (kind === "line") return <input style={{ width: "100%" }} value={value || ""} onChange={(e) => onChange(e.target.value)} />;
  if (kind === "text") return <textarea style={{ width: "100%", minHeight: 130 }} value={value || ""} onChange={(e) => onChange(e.target.value)} />;
  if (kind === "list") return (
    <textarea style={{ width: "100%", minHeight: 120 }} value={(value || []).join("\n")} placeholder="One item per line"
      onChange={(e) => onChange(e.target.value.split("\n"))} />
  );
  if (kind === "rates") {
    const rows: Row[] = value || [];
    const set = (i: number, k: string, v: any) => onChange(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
    return (
      <div>
        <table><thead><tr><th>Description</th><th>Unit</th><th>Price $</th><th>…or text</th><th /></tr></thead>
          <tbody>{rows.map((r, i) => (
            <tr key={i}>
              <td><input style={{ width: "100%" }} value={r.description || ""} onChange={(e) => set(i, "description", e.target.value)} /></td>
              <td><input style={{ width: 70 }} value={r.unit || ""} placeholder="SF / hour" onChange={(e) => set(i, "unit", e.target.value)} /></td>
              <td><input style={{ width: 80 }} type="number" step="any" value={r.rate ?? ""} onChange={(e) => set(i, "rate", e.target.value === "" ? null : e.target.value)} /></td>
              <td><input style={{ width: 120 }} value={r.rate_text || ""} placeholder="Cost plus 15%" onChange={(e) => set(i, "rate_text", e.target.value)} /></td>
              <td><button className="small" onClick={() => onChange(rows.filter((_, j) => j !== i))}>×</button></td>
            </tr>))}</tbody></table>
        <button className="small" onClick={() => onChange([...rows, { description: "", unit: "", rate: null, rate_text: "" }])}>+ row</button>
      </div>
    );
  }
  const terms: Row[] = value || [];
  const set = (i: number, k: string, v: any) => onChange(terms.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  const move = (i: number, d: number) => {
    const n = [...terms]; const [x] = n.splice(i, 1); n.splice(i + d, 0, x); onChange(n);
  };
  return (
    <div>
      {terms.map((t, i) => (
        <div key={i} style={{ borderBottom: "1px solid #eee", padding: "6px 0" }}>
          <div className="row" style={{ gap: 4 }}>
            <b style={{ width: 22 }}>{i + 1}.</b>
            <input style={{ flex: 1 }} value={t.title || ""} placeholder="Title" onChange={(e) => set(i, "title", e.target.value)} />
            <button className="small" disabled={i === 0} onClick={() => move(i, -1)} title="Move up">↑</button>
            <button className="small" disabled={i === terms.length - 1} onClick={() => move(i, 1)} title="Move down">↓</button>
            <button className="small" onClick={() => onChange(terms.filter((_, j) => j !== i))} title="Remove">×</button>
          </div>
          <textarea style={{ width: "100%", minHeight: 64, marginTop: 4 }} value={t.text || ""} onChange={(e) => set(i, "text", e.target.value)} />
        </div>
      ))}
      <button className="small" onClick={() => onChange([...terms, { title: "", text: "" }])}>+ term</button>
    </div>
  );
}

// ---------------------------------------------------------------- company profile + default template
export function CompanySetup() {
  const { toast, ask } = useUI();
  const [co, setCo] = useState<Row | null>(null);
  const [tpl, setTpl] = useState<Row | null>(null);
  const [dirty, setDirty] = useState(false);
  useEffect(() => { api.get("/company").then(setCo); api.get("/proposal-template").then((r) => setTpl(r.template)); }, []);
  if (!co || !tpl) return <div className="empty">Loading…</div>;
  const setC = (k: string, v: string) => { setCo({ ...co, [k]: v }); setDirty(true); };
  const setT = (k: string, v: any) => { setTpl({ ...tpl, [k]: v }); setDirty(true); };
  const save = async () => {
    try {
      const [c, t] = await Promise.all([api.put("/company", co), api.put("/proposal-template", tpl)]);
      setCo(c); setTpl(t); setDirty(false); toast("Saved – used by every project's next proposal");
    } catch (e: any) { toast(e.message, true); }
  };
  const field = (k: string, label: string, ph = "") => (
    <label key={k}>{label}<input value={co[k] || ""} placeholder={ph} onChange={(e) => setC(k, e.target.value)} /></label>);
  return (
    <div>
      <div className="notice info small">These are your company-wide defaults. Every project uses them unless you change a section for that project. Saved proposals keep the wording they were saved with.</div>
      <div className="split" style={{ gridTemplateColumns: "380px 1fr" }}>
        <div>
          <div className="card">
            <h3>Company profile</h3>
            <div className="row" style={{ alignItems: "center", marginBottom: 8 }}>
              {co.logo ? <img src={`/api/company/logo/${co.logo}`} style={{ maxWidth: 200, maxHeight: 80, border: "1px solid var(--line)", background: "#fff", padding: 4 }} />
                : <span className="small muted">No logo – a text wordmark is used.</span>}
              <label className="small" style={{ flexDirection: "row", cursor: "pointer", color: "var(--blue)" }}>{co.logo ? "Replace logo…" : "Upload logo…"}
                <input type="file" accept="image/*" hidden onChange={async (e) => {
                  const f = e.target.files?.[0]; if (!f) return;
                  try { const c = await api.upload("/company/logo", f, "file"); setCo({ ...co, logo: c.logo }); toast("Logo uploaded"); }
                  catch (x: any) { toast(x.message, true); }
                  e.target.value = "";
                }} /></label>
              {co.logo && <button className="small" onClick={async () => { const c = await api.del("/company/logo"); setCo({ ...co, logo: c.logo }); }}>Remove</button>}
            </div>
            <div className="grid2" style={{ gap: 6 }}>
              {field("name", "Company name")}{field("tagline", "Tagline")}
              {field("phone", "Phone")}{field("email", "Email")}
              {field("website", "Website")}{field("license", "License / registration no.")}
            </div>
            <label style={{ marginTop: 6 }}>Address<input value={co.address || ""} onChange={(e) => setC("address", e.target.value)} /></label>
            <h4>Signs the proposal</h4>
            <div className="grid2" style={{ gap: 6 }}>{field("signer_name", "Name")}{field("signer_title", "Title", "President")}</div>
            <h4>Estimator contact (cover page)</h4>
            <div className="grid2" style={{ gap: 6 }}>{field("estimator_name", "Name")}{field("estimator_phone", "Phone")}{field("estimator_email", "Email")}</div>
          </div>
          <div className="card small">
            <b>Placeholders</b> you can use in any text – they are filled in for each project:
            <div style={{ fontFamily: "monospace", marginTop: 4 }}>{PLACEHOLDERS}</div>
          </div>
          <div className="notice warning small">The default terms are a general starting point, not legal advice. Lien, retainage and prompt-payment rules differ by state – have your attorney review them once before you rely on them.</div>
        </div>
        <div>
          {SECTIONS.map((sct) => (
            <div className="card" key={sct.key}>
              <h3>{sct.label}</h3>
              {sct.help && <div className="small muted" style={{ marginBottom: 4 }}>{sct.help}</div>}
              <SectionEditor kind={sct.kind} value={tpl[sct.key]} onChange={(v) => setT(sct.key, v)} />
            </div>
          ))}
          <div className="row">
            <button className="small" onClick={async () => {
              const v = await ask({ title: "Reset proposal wording to the built-in defaults?", message: "Company profile and logo are kept. This cannot be undone.", fields: [], ok: "Reset" });
              if (v) { const r = await api.post("/proposal-template/reset"); setTpl(r); toast("Reset to defaults"); }
            }}>Reset wording to defaults</button>
          </div>
        </div>
      </div>
      <div className="savebar">
        <button className="primary" disabled={!dirty} onClick={save}>Save company defaults</button>
        {dirty && <span className="small warn">Unsaved changes</span>}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- per-project proposal
export function ProjectProposal({ pid, onOpenCompany }: { pid: number; onOpenCompany: () => void }) {
  const { toast } = useUI();
  const [d, setD] = useState<Row | null>(null);
  const [f, setF] = useState<Row | null>(null);
  const [dirty, setDirty] = useState(false);
  const load = () => api.get(`/projects/${pid}/proposal`).then((r) => { setD(r); setF(r.project); setDirty(false); });
  useEffect(() => { load(); }, [pid]);
  if (!d || !f) return <div className="empty">Loading…</div>;
  const set = (k: string, v: any) => { setF({ ...f, [k]: v }); setDirty(true); };
  const ov = f.overrides || {};
  const setOv = (k: string, v: any) => set("overrides", { ...ov, [k]: v });
  const toggle = (k: string, on: boolean) => {
    const n = { ...ov };
    if (on) n[k] = JSON.parse(JSON.stringify(d.template[k])); else delete n[k];
    set("overrides", n);
  };
  const save = async () => {
    try { const r = await api.put(`/projects/${pid}/proposal`, f); setD(r); setF(r.project); setDirty(false); toast("Saved"); }
    catch (e: any) { toast(e.message, true); }
  };
  const inp = (k: string, label: string, ph = "", type = "text") => (
    <label key={k}>{label}<input type={type} value={f[k] || ""} placeholder={ph} onChange={(e) => set(k, e.target.value)} /></label>);
  return (
    <div>
      <div className="split" style={{ gridTemplateColumns: "380px 1fr" }}>
        <div>
          <div className="card">
            <h3>Sent to</h3>
            <div className="small muted" style={{ marginBottom: 6 }}>Company name, owner and address come from the project. Add the contact person here.</div>
            {inp("attention", "Attention (contact name, title)", "Jordan Smith, Senior Estimator")}
            <div className="grid2" style={{ gap: 6, marginTop: 6 }}>
              {inp("recipient_email", "Email")}{inp("recipient_phone", "Phone")}
            </div>
            <label style={{ marginTop: 6 }}>Mailing address<input value={f.recipient_address || ""} onChange={(e) => set("recipient_address", e.target.value)} /></label>
            <h4>Dates</h4>
            <div className="grid2" style={{ gap: 6 }}>
              {inp("proposal_date", "Proposal date (blank = save date)", "", "date")}{inp("start_date", "Anticipated start", "March 2027")}
              {inp("duration", "Estimated duration", "6 weeks")}
            </div>
            <label style={{ marginTop: 6 }}>Note added to the cover letter (optional)
              <textarea style={{ minHeight: 60 }} value={f.notes_to_customer || ""} onChange={(e) => set("notes_to_customer", e.target.value)} /></label>
            <h4>Include</h4>
            {[["include_systems", "Paint systems and colors table"], ["include_unit_prices", "Unit prices"], ["include_tm_rates", "Extra work rates"]].map(([k, l]) => (
              <label key={k} style={{ flexDirection: "row", alignItems: "center", gap: 6 }}><input type="checkbox" checked={f[k] !== false} onChange={(e) => set(k, e.target.checked)} /> {l}</label>))}
          </div>
          <div className="card small">
            Logo, company details, payment terms, warranty and contract terms come from your <button className="link small" onClick={onOpenCompany}>company defaults</button>.
            Inclusions, exclusions and qualifications are set per project in <b>Estimate → Settings</b>.
          </div>
        </div>
        <div>
          <div className="card">
            <h3>Wording for this project</h3>
            <div className="small muted">Every section uses your company default. Tick "Change for this project" to edit a section for this job only.</div>
          </div>
          {SECTIONS.map((sct) => {
            const on = sct.key in ov;
            return (
              <div className="card" key={sct.key} style={on ? { borderColor: "var(--red)" } : undefined}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <h3 style={{ margin: 0 }}>{sct.label}</h3>
                  <label className="small" style={{ flexDirection: "row", alignItems: "center", gap: 4 }}>
                    <input type="checkbox" checked={on} onChange={(e) => toggle(sct.key, e.target.checked)} /> Change for this project</label>
                </div>
                {on ? <div style={{ marginTop: 6 }}><SectionEditor kind={sct.kind} value={ov[sct.key]} onChange={(v) => setOv(sct.key, v)} /></div>
                  : <Preview kind={sct.kind} value={d.template[sct.key]} />}
              </div>
            );
          })}
        </div>
      </div>
      <div className="savebar">
        <button className="primary" disabled={!dirty} onClick={save}>Save proposal</button>
        <a className="small" href={`/api/projects/${pid}/proposal-preview.pdf`} target="_blank" onClick={(e) => { if (dirty) { e.preventDefault(); toast("Save first, then preview", true); } }}>Preview PDF</a>
        {dirty && <span className="small warn">Unsaved changes</span>}
      </div>
    </div>
  );
}

function Preview({ kind, value }: { kind: string; value: any }) {
  const box = { maxHeight: 110, overflow: "auto", marginTop: 6, color: "var(--muted)" } as React.CSSProperties;
  if (kind === "line" || kind === "text") return <div className="small" style={{ ...box, whiteSpace: "pre-wrap" }}>{value || <i>(blank)</i>}</div>;
  if (kind === "list") return <ul className="small" style={box}>{(value || []).map((x: string, i: number) => <li key={i}>{x}</li>)}</ul>;
  if (kind === "rates") return <div className="small" style={box}>{(value || []).map((r: Row, i: number) => (
    <div key={i}>{r.description} – {r.rate_text || (r.rate != null ? `$${r.rate}${r.unit ? "/" + r.unit : ""}` : <span className="warn">no rate (left off)</span>)}</div>))}</div>;
  return <ol className="small" style={box}>{(value || []).map((t: Row, i: number) => <li key={i}><b>{t.title}.</b> {t.text}</li>)}</ol>;
}
