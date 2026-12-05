// Thin API client. All keys and pricing logic live on the server.
export type Row = Record<string, any>;

async function handle(r: Response) {
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {}
    throw new Error(msg);
  }
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r.text();
}

export const api = {
  get: (u: string) => fetch(`/api${u}`).then(handle),
  post: (u: string, body?: any) =>
    fetch(`/api${u}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) }).then(handle),
  put: (u: string, body: any) =>
    fetch(`/api${u}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(handle),
  patch: (u: string, body: any) =>
    fetch(`/api${u}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(handle),
  del: (u: string) => fetch(`/api${u}`, { method: "DELETE" }).then(handle),
  upload: (u: string, files: File[] | File, field = "files") => {
    const fd = new FormData();
    (Array.isArray(files) ? files : [files]).forEach((f) => fd.append(field, f));
    return fetch(`/api${u}`, { method: "POST", body: fd }).then(handle);
  },
};

export const money = (n: number | null | undefined) =>
  n == null ? "-" : n.toLocaleString("en-US", { style: "currency", currency: "USD" });
export const num = (n: number | null | undefined, d = 2) =>
  n == null ? "-" : n.toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: 0 });
export const ftin = (ft: number | null | undefined) => {
  if (ft == null) return "-";
  const total = Math.round(ft * 12 * 4) / 4;
  const f = Math.floor(total / 12);
  const i = total - f * 12;
  return `${f}'-${Number.isInteger(i) ? i : i.toFixed(2)}"`;
};

export const SURFACES = ["wall", "ceiling", "door", "frame", "trim", "exposed_structure", "exterior_wall", "specialty"];
export const GROUP_LABELS: Record<string, string> = {
  floor_plans: "Floor plans", exterior_elevations: "Exterior elevations", reflected_ceiling_plans: "Reflected ceiling plans",
  finish_schedules: "Room finish schedules", door_frame_schedules: "Door & frame schedules", details: "Details",
  specifications: "Specifications", addenda: "Addenda", other_trades: "Other trades", general: "General / cover", other: "Other",
};
export const scopeLabel = (s: Row) =>
  `${s.room_number ? `${s.room_number} ${s.room_name}` : s.elevation} · ${String(s.surface).replace("_", " ")}${
    s.room_number && s.elevation ? ` (${s.elevation})` : ""} · ${s.finish_tag || "no tag"}${s.alternate ? ` · ${s.alternate}` : ""}`;
