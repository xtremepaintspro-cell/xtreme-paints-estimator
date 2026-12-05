import React, { createContext, useContext, useState } from "react";

type Field = { name: string; label: string; type?: "text" | "number" | "textarea" | "select"; options?: string[]; value?: any; required?: boolean; help?: string };
type AskOpts = { title: string; message?: React.ReactNode; fields: Field[]; ok?: string };
type Ctx = { ask: (o: AskOpts) => Promise<Record<string, any> | null>; toast: (msg: string, error?: boolean) => void };
const UICtx = createContext<Ctx>(null as any);
export const useUI = () => useContext(UICtx);

export function UIProvider({ children }: { children: React.ReactNode }) {
  const [dlg, setDlg] = useState<(AskOpts & { resolve: (v: any) => void }) | null>(null);
  const [vals, setVals] = useState<Record<string, any>>({});
  const [t, setT] = useState<{ msg: string; error?: boolean } | null>(null);
  const ask = (o: AskOpts) =>
    new Promise<Record<string, any> | null>((resolve) => {
      setVals(Object.fromEntries(o.fields.map((f) => [f.name, f.value ?? (f.type === "select" ? f.options?.[0] : "")])));
      setDlg({ ...o, resolve });
    });
  const toast = (msg: string, error = false) => {
    setT({ msg, error });
    setTimeout(() => setT(null), error ? 7000 : 3000);
  };
  const close = (v: any) => {
    dlg?.resolve(v);
    setDlg(null);
  };
  const missing = dlg?.fields.some((f) => f.required && !String(vals[f.name] ?? "").trim());
  return (
    <UICtx.Provider value={{ ask, toast }}>
      {children}
      {dlg && (
        <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && close(null)}>
          <form className="modal" onSubmit={(e) => { e.preventDefault(); if (!missing) close(vals); }} onKeyDown={(e) => e.key === "Escape" && close(null)}>
            <h3>{dlg.title}</h3>
            {dlg.message && <div style={{ marginBottom: 10 }}>{dlg.message}</div>}
            {dlg.fields.map((f, i) => (
              <label key={f.name} style={{ marginBottom: 10 }}>
                {f.label}{f.required ? " *" : ""}
                {f.type === "textarea" ? (
                  <textarea autoFocus={i === 0} value={vals[f.name]} onChange={(e) => setVals({ ...vals, [f.name]: e.target.value })} />
                ) : f.type === "select" ? (
                  <select value={vals[f.name]} onChange={(e) => setVals({ ...vals, [f.name]: e.target.value })}>
                    {f.options!.map((o) => <option key={o}>{o}</option>)}
                  </select>
                ) : (
                  <input autoFocus={i === 0} type={f.type === "number" ? "number" : "text"} step="any" value={vals[f.name]}
                    onChange={(e) => setVals({ ...vals, [f.name]: e.target.value })} />
                )}
                {f.help && <span className="small muted">{f.help}</span>}
              </label>
            ))}
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" onClick={() => close(null)}>Cancel</button>
              <button className="primary" type="submit" disabled={missing}>{dlg.ok || "Save"}</button>
            </div>
          </form>
        </div>
      )}
      {t && <div className={`toast ${t.error ? "error" : ""}`}>{t.msg}</div>}
    </UICtx.Provider>
  );
}

export function Badge({ k, children }: { k?: string; children?: React.ReactNode }) {
  return <span className={`badge ${k || ""}`}>{children ?? k}</span>;
}

export function SourceLink({ src, onJump }: { src: any; onJump: (pageId: number, bbox?: number[]) => void }) {
  if (!src) return null;
  return (
    <button className="link small" title={src.snippet} onClick={() => onJump(src.page_id, src.bbox)}>
      {src.sheet || "?"} p.{src.pdf_page}
    </button>
  );
}
