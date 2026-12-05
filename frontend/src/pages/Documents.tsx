import React, { useEffect, useMemo, useState } from "react";
import { api, Row, GROUP_LABELS } from "../api";
import { Badge, useUI } from "../components/ui";
import PageViewer from "../components/PageViewer";
import type { Jump } from "../App";

type Props = { pid: number; health: Row; jump: { pageId: number; bbox?: number[] | null; n: number } | null; onJump: Jump };

export default function Documents({ pid, health, jump, onJump }: Props) {
  const { toast, ask } = useUI();
  const [docs, setDocs] = useState<Row[]>([]);
  const [pages, setPages] = useState<Row[]>([]);
  const [findings, setFindings] = useState<Row[]>([]);
  const [refs, setRefs] = useState<Row[]>([]);
  const [group, setGroup] = useState("");
  const [paintingOnly, setPaintingOnly] = useState(false);
  const [sel, setSel] = useState<Row | null>(null);
  const [hl, setHl] = useState<number[] | null>(null);
  const [panel, setPanel] = useState<"index" | "findings" | "painting">("index");
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [showResolved, setShowResolved] = useState(false);

  const load = async () => {
    const [d, p, f, r] = await Promise.all([api.get(`/projects/${pid}/documents`), api.get(`/projects/${pid}/pages`),
      api.get(`/projects/${pid}/findings`), api.get(`/projects/${pid}/painting-refs`)]);
    setDocs(d); setPages(p); setFindings(f); setRefs(r);
    return p as Row[];
  };
  useEffect(() => { load(); }, [pid]);
  useEffect(() => {
    if (!jump) return;
    api.get(`/pages/${jump.pageId}`).then((p) => { setSel(p); setHl(jump.bbox || null); });
  }, [jump?.n]);

  const open = async (pageId: number, bbox?: number[] | null) => {
    const p = await api.get(`/pages/${pageId}`);
    setSel(p); setHl(bbox || null);
  };

  const upload = async (files: File[]) => {
    if (!files.length) return;
    setBusy(true);
    try {
      const r = await api.upload(`/projects/${pid}/documents`, files);
      toast(`Read ${r.ingested.length} file(s)${r.errors.length ? ` – ${r.errors.join("; ")}` : ""}`, r.errors.length > 0);
      await load();
    } catch (e: any) { toast(e.message, true); }
    setBusy(false);
  };

  const groups = useMemo(() => {
    const c: Record<string, number> = {};
    pages.forEach((p) => (p.doc_types || []).forEach((t: string) => (c[t] = (c[t] || 0) + 1)));
    return c;
  }, [pages]);
  const shown = pages.filter((p) => (!group || (p.doc_types || []).includes(group)) && (!paintingOnly || p.is_painting));
  const sheetOf = (id: number) => pages.find((p) => p.id === id);
  const openF = findings.filter((f) => f.status === "open");

  const editPage = async (p: Row) => {
    const v = await ask({ title: `Correct page index – ${p.filename} p.${p.pdf_page_number}`, fields: [
      { name: "sheet_number", label: "Sheet number", value: p.sheet_number }, { name: "title", label: "Title", value: p.title },
      { name: "revision", label: "Revision", value: p.revision }, { name: "rev_date", label: "Revision date", value: p.rev_date },
      { name: "doc_types", label: "Document types (comma separated)", value: (p.doc_types || []).join(", "), help: Object.keys(GROUP_LABELS).join(", ") }] });
    if (!v) return;
    await api.patch(`/pages/${p.id}`, { ...v, doc_types: v.doc_types.split(",").map((s: string) => s.trim()).filter(Boolean) }).catch((e) => toast(e.message, true));
    load();
  };
  const resolveFinding = async (f: Row, status: string) => {
    const v = await ask({ title: status === "resolved" ? "Resolve finding" : "Acknowledge finding", message: f.message,
      fields: [{ name: "resolution", label: "How was it resolved / why acknowledged?", type: "textarea", required: true }] });
    if (!v) return;
    await api.patch(`/findings/${f.id}`, { status, resolution: v.resolution }).catch((e) => toast(e.message, true));
    load();
  };
  const ocrRegion = async () => {
    if (!sel) return;
    const v = await ask({ title: "OCR a region of this page", message: "Enter the region in PDF points (x0, y0, x1, y1). The cursor position is shown in the viewer status bar.",
      fields: [{ name: "bbox", label: "x0, y0, x1, y1", required: true }] });
    if (!v) return;
    const bbox = v.bbox.split(/[ ,]+/).map(Number);
    try {
      const r = await api.post(`/pages/${sel.id}/ocr-region`, { bbox });
      await ask({ title: `OCR result (${r.confidence != null ? Math.round(r.confidence) : "?"}% confidence)`, fields: [], message: <div className="snippet">{r.text || "(no text found)"}</div>, ok: "Close" });
    } catch (e: any) { toast(e.message, true); }
  };

  return (
    <div className="split">
      <div>
        <div className="card">
          <h3>Bid documents</h3>
          <div className={`dz ${over ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); upload(Array.from(e.dataTransfer.files)); }}>
            {busy ? "Reading files (text, vectors, OCR on scans)…" : <>Drop PDFs, PNG or JPG here, or <label style={{ display: "inline", color: "var(--blue)", cursor: "pointer", fontSize: 14 }}>
              choose files<input type="file" multiple accept=".pdf,.png,.jpg,.jpeg" hidden onChange={(e) => upload(Array.from(e.target.files || []))} /></label></>}
            {!health.ocr_available && <div className="small warn">Tesseract OCR not found – scanned pages will have no text until it is installed.</div>}
          </div>
          {docs.length > 0 && (
            <table style={{ marginTop: 10 }}>
              <tbody>
                {docs.map((d) => (
                  <tr key={d.id}><td>#{d.upload_seq}</td><td><a href={`/api/documents/${d.id}/original`} target="_blank">{d.filename}</a></td>
                    <td>{d.kind}</td><td className="num">{d.page_count} p</td>
                    <td><button className="small" onClick={async () => {
                      if (await ask({ title: `Remove ${d.filename}?`, fields: [], ok: "Remove", message: "Its pages, references and any measurements on them are removed." })) {
                        await api.del(`/documents/${d.id}`); load();
                      }
                    }}>Remove</button></td></tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
        <div className="card">
          <div className="row" style={{ marginBottom: 8 }}>
            <button className={panel === "index" ? "on" : ""} onClick={() => setPanel("index")}>Page index ({pages.length})</button>
            <button className={panel === "findings" ? "on" : ""} onClick={() => setPanel("findings")}>Findings ({openF.length})</button>
            <button className={panel === "painting" ? "on" : ""} onClick={() => setPanel("painting")}>Painting info ({refs.length})</button>
          </div>
          {panel === "index" && (
            <>
              <div className="row" style={{ marginBottom: 8 }}>
                <select value={group} onChange={(e) => setGroup(e.target.value)}>
                  <option value="">All groups</option>
                  {Object.entries(GROUP_LABELS).filter(([k]) => groups[k]).map(([k, l]) => <option key={k} value={k}>{l} ({groups[k]})</option>)}
                </select>
                <label style={{ flexDirection: "row", alignItems: "center" }}><input type="checkbox" checked={paintingOnly} onChange={(e) => setPaintingOnly(e.target.checked)} /> Painting-related only</label>
              </div>
              <div className="scroll">
                <table>
                  <thead><tr><th>Sheet</th><th>Title</th><th>Rev</th><th>Types</th><th>Source</th><th /></tr></thead>
                  <tbody>
                    {shown.map((p) => (
                      <tr key={p.id} className={`click ${sel?.id === p.id ? "sel" : ""} ${p.superseded_by || p.duplicate_of ? "dim" : ""}`} onClick={() => open(p.id)}>
                        <td><b>{p.sheet_number || "?"}</b>{p.is_painting ? " 🎨" : ""}</td>
                        <td>{p.title}
                          {p.superseded_by && <div><Badge k="warning">superseded by {sheetOf(p.superseded_by)?.sheet_number} rev {sheetOf(p.superseded_by)?.revision}</Badge></div>}
                          {p.duplicate_of && <div><Badge k="info">duplicate copy</Badge></div>}
                          {p.not_to_scale ? <div><Badge k="warning">NTS views</Badge></div> : null}
                        </td>
                        <td>{p.revision}<div className="small muted">{p.rev_date}</div></td>
                        <td className="small">{(p.doc_types || []).map((t: string) => GROUP_LABELS[t] || t).join(", ")}</td>
                        <td className="small">{p.filename} p.{p.pdf_page_number}<div className="muted">{p.text_source}{p.ocr_confidence != null ? ` ${Math.round(p.ocr_confidence)}%` : ""}</div></td>
                        <td><button className="small" onClick={(e) => { e.stopPropagation(); editPage(p); }}>Edit</button></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
          {panel === "findings" && (
            <>
              <label style={{ flexDirection: "row", alignItems: "center" }}><input type="checkbox" checked={showResolved} onChange={(e) => setShowResolved(e.target.checked)} /> Show resolved</label>
              {findings.filter((f) => showResolved || f.status === "open").map((f) => (
                <div key={f.id} className={`notice ${f.status === "open" ? f.severity : "ok"}`}>
                  <div className="row" style={{ justifyContent: "space-between" }}>
                    <span><Badge k={f.severity} /> <Badge>{f.kind.replace(/_/g, " ")}</Badge></span>
                    {f.status === "open" ? (
                      <span className="row"><button className="small" onClick={() => resolveFinding(f, "resolved")}>Resolve</button>
                        <button className="small" onClick={() => resolveFinding(f, "acknowledged")}>Acknowledge</button></span>
                    ) : <Badge k="ok">{f.status}</Badge>}
                  </div>
                  <div style={{ margin: "4px 0" }}>{f.message}</div>
                  {(f.refs || []).map((r: Row, i: number) => r.page_id && (
                    <button key={i} className="link small" style={{ marginRight: 8 }} onClick={() => open(r.page_id, r.bbox)}>
                      {sheetOf(r.page_id)?.sheet_number || "page"} p.{sheetOf(r.page_id)?.pdf_page_number}
                    </button>
                  ))}
                  {f.resolution && <div className="small muted">Resolution: {f.resolution}</div>}
                </div>
              ))}
              {!findings.length && <div className="empty">No findings.</div>}
            </>
          )}
          {panel === "painting" && (
            <div className="scroll">
              <table>
                <thead><tr><th>Sheet</th><th>Category</th><th>Text</th></tr></thead>
                <tbody>
                  {refs.map((r) => (
                    <tr key={r.id} className={`click ${r.superseded_by || r.duplicate_of ? "dim" : ""}`} onClick={() => open(r.page_id, r.bbox)}>
                      <td><b>{r.sheet_number}</b><div className="small muted">p.{r.pdf_page_number}</div></td>
                      <td><Badge>{r.category}</Badge></td><td className="small">{r.snippet}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
      <div>
        {sel ? (
          <div className="card">
            <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
              <div><b>{sel.sheet_number || "?"}</b> {sel.title} <span className="muted small">· {sel.filename} · PDF page {sel.pdf_page_number} · rev {sel.revision || "-"} {sel.rev_date}</span></div>
              <div className="row">
                <a href={`/api/documents/${sel.document_id}/original`} target="_blank" className="small">Original file</a>
                <button className="small" onClick={ocrRegion}>OCR region…</button>
              </div>
            </div>
            {sel.superseded_by && <div className="notice warning">This sheet is superseded by a later revision. Measurements on it are blocked.</div>}
            <PageViewer page={sel} highlight={hl}>
              {(s) => (sel.painting_refs || []).filter((r: Row) => r.bbox).map((r: Row) => (
                <rect key={r.id} x={r.bbox[0] - 2} y={r.bbox[1] - 2} width={r.bbox[2] - r.bbox[0] + 4} height={r.bbox[3] - r.bbox[1] + 4}
                  fill="none" stroke="rgba(200,16,46,.55)" strokeWidth={1 / s} />
              ))}
            </PageViewer>
            <details style={{ marginTop: 8 }}><summary className="small muted">Extracted text ({sel.text_source})</summary>
              <pre className="snippet" style={{ maxHeight: 240, overflow: "auto", display: "block" }}>{sel.text}</pre></details>
          </div>
        ) : <div className="card empty">Select a page to view it. Red boxes mark painting-related text; links in findings and scope jump to the exact spot.</div>}
      </div>
    </div>
  );
}
