"""Project-level document analysis: revisions / superseded sheets, duplicates, missing documents."""
from __future__ import annotations

from . import classify, db


class FindingSink:
    """Collects findings for one analysis pass and syncs them by fingerprint, preserving estimator
    resolutions (resolved / acknowledged) across re-runs."""

    def __init__(self, project_id: int, prefix: str):
        self.project_id = project_id
        self.prefix = prefix
        self.items: dict[str, dict] = {}

    def add(self, key: str, kind: str, severity: str, message: str, refs: list | None = None) -> str:
        fp = f"{self.prefix}{key}"
        rank = {"blocker": 0, "warning": 1, "info": 2}
        prev = self.items.get(fp)
        if prev and rank[prev["severity"]] <= rank[severity]:
            prev["refs"] += [r for r in (refs or []) if r not in prev["refs"]]
            return fp  # keep the first / more severe wording
        self.items[fp] = {"kind": kind, "severity": severity, "message": message, "refs": refs or []}
        return fp

    def sync(self) -> None:
        existing = {f["fingerprint"]: f for f in db.q(
            "SELECT * FROM findings WHERE project_id=? AND fingerprint LIKE ?", (self.project_id, self.prefix + "%"))}
        for fp, f in existing.items():
            if fp not in self.items:
                db.execute("DELETE FROM findings WHERE id=?", (f["id"],))
        for fp, item in self.items.items():
            if fp in existing:
                db.update("findings", existing[fp]["id"], item)
            else:
                db.insert("findings", {"project_id": self.project_id, "fingerprint": fp, "status": "open", **item})


def page_label(p: dict) -> str:
    sheet = p.get("sheet_number") or "(no sheet #)"
    return f"{sheet} — {p.get('filename', '')} p.{p['pdf_page_number']}"


def project_pages(project_id: int) -> list[dict]:
    return db.q(
        """SELECT p.*, d.filename, d.upload_seq, d.work_pdf_path FROM pages p JOIN documents d ON d.id=p.document_id
           WHERE p.project_id=? ORDER BY d.upload_seq, p.page_index""", (project_id,))


def analyze_documents(project_id: int) -> dict:
    sink = FindingSink(project_id, "a:")
    pages = project_pages(project_id)
    db.execute("UPDATE pages SET superseded_by=NULL, duplicate_of=NULL WHERE project_id=?", (project_id,))

    by_sheet: dict[str, list[dict]] = {}
    for p in pages:
        if p["sheet_number"]:
            by_sheet.setdefault(p["sheet_number"], []).append(p)

    for sheet, group in by_sheet.items():
        if len(group) < 2:
            continue
        # exact duplicates (same content) -> keep the first, mark the rest
        first_by_hash: dict[str, dict] = {}
        distinct = []
        for p in group:
            h = p["text_hash"]
            if h and h in first_by_hash:
                orig = first_by_hash[h]
                db.update("pages", p["id"], {"duplicate_of": orig["id"]})
                sink.add(f"dup:{p['id']}", "duplicate", "warning",
                         f"Sheet {sheet} appears twice with identical content ({page_label(orig)} and {page_label(p)}). "
                         f"The copy is excluded from takeoff to prevent double counting.",
                         [{"page_id": orig["id"]}, {"page_id": p["id"]}])
                continue
            if h:
                first_by_hash[h] = p
            distinct.append(p)
        if len(distinct) < 2:
            continue
        ordered = sorted(distinct, key=lambda p: (p["revision_rank"], p["rev_date"] or "", p["upload_seq"], p["page_index"]))
        current = ordered[-1]
        ranks = [p["revision_rank"] for p in ordered]
        if ranks.count(current["revision_rank"]) > 1:
            same = [p for p in ordered if p["revision_rank"] == current["revision_rank"]]
            sink.add(f"revconflict:{sheet}", "conflict", "blocker",
                     f"Sheet {sheet} has {len(same)} different versions with the same revision mark "
                     f"({current['revision'] or '0'}). Confirm with the GC which one is current. "
                     f"Using the most recently received copy until resolved.",
                     [{"page_id": p["id"]} for p in same])
        for p in ordered[:-1]:
            db.update("pages", p["id"], {"superseded_by": current["id"]})
            sink.add(f"sup:{p['id']}", "superseded", "info",
                     f"{page_label(p)} (Rev {p['revision']}, {p['rev_date'] or 'no date'}) is superseded by "
                     f"{page_label(current)} (Rev {current['revision']}, {current['rev_date'] or 'no date'}).",
                     [{"page_id": p["id"]}, {"page_id": current["id"]}])

    present = set(by_sheet.keys()) | {k.split(' p')[0] for k in by_sheet if k[:1].isdigit()}
    current_pages = [p for p in db.q("SELECT p.*, d.filename FROM pages p JOIN documents d ON d.id=p.document_id "
                                     "WHERE p.project_id=? AND p.superseded_by IS NULL AND p.duplicate_of IS NULL",
                                     (project_id,))]
    # Missing: listed in a sheet index but not received
    for p in current_pages:
        for entry in classify.sheet_index_entries(p["text"]):
            if entry not in present:
                is_spec = entry[0].isdigit()
                paint_related = entry.startswith("09 9") or entry.startswith("A-")
                sink.add(f"missing:{entry}", "missing_document", "blocker" if paint_related else "warning",
                         f"{'Spec section' if is_spec else 'Sheet'} {entry} is listed in the drawing index on "
                         f"{page_label(p)} but was not found in the bid package.",
                         [{"page_id": p["id"], "snippet": entry}])
    # Missing: referenced specification sections / sheets
    for p in current_pages:
        for sec in classify.referenced_specs(p["text"]):
            if sec not in present:
                sev = "blocker" if sec.startswith("09 9") else "warning"
                sink.add(f"missing:{sec}", "missing_document", sev,
                         f"Spec section {sec} is referenced on {page_label(p)} but is not in the bid package.",
                         [{"page_id": p["id"], "snippet": f"SECTION {sec}"}])
        for sh in classify.referenced_sheets(p["text"]):
            if sh not in present:
                sink.add(f"missing:{sh}", "missing_document", "warning",
                         f"Sheet {sh} is referenced on {page_label(p)} but is not in the bid package.",
                         [{"page_id": p["id"], "snippet": sh}])
    # pages with no sheet id at all
    for p in current_pages:
        if not p["sheet_number"]:
            sink.add(f"nosheet:{p['id']}", "info", "info",
                     f"Could not read a sheet number on {p['filename']} p.{p['pdf_page_number']}. Set it manually in the page index.",
                     [{"page_id": p["id"]}])
    sink.sync()
    return {"sheets": len(present), "findings": len(sink.items)}
