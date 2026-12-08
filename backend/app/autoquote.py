"""Auto quote: what the system thinks the job costs, before the takeoff is finished.

Uses every measurement on the project (approved, draft and suggested), estimates rooms from the finish/room schedule
where nothing was measured yet, prices it all at unit prices (your project prices, then your company prices, then the
built-in starter prices) and returns a likely price with a low-high range. The range is wider where the quantities
are less certain. Won bids teach it: the starter-price part is scaled by how your final prices compared with it.

Never changes the takeoff, the estimate settings or a saved revision.
"""
from __future__ import annotations

import copy
import json
import math
import re
import statistics
from datetime import datetime

from . import db, estimate, takeoff

# Typical commercial repaint / new-construction prices (labor + paint), used until the company enters its own.
# Door quantities are door faces (one side of one door), frames are each, base/trim per linear foot.
STARTER_RATES = {
    "wall": 1.10, "ceiling": 1.25, "door": 55.0, "frame": 45.0, "trim": 1.50,
    "exterior_wall": 1.60, "exposed_structure": 1.75, "specialty": 2.50,
}
# +/- share of a line's amount, by how sure the quantity is
SPREAD = {"approved": 0.03, "draft": 0.08, "suggested": 0.12, "estimated": 0.25, "typical": 0.40}
STARTER_SPREAD = 0.05          # extra when the price itself is a starter price
DEFAULT_HEIGHT = 9.0
TYPICAL_ROOM_SF = [("corridor", 300), ("hall", 300), ("lobby", 450), ("reception", 300), ("waiting", 300),
                   ("conference", 300), ("meeting", 250), ("training", 400), ("break", 200), ("kitchen", 180),
                   ("restroom", 80), ("toilet", 60), ("rr", 80), ("janitor", 40), ("jan", 40), ("storage", 100),
                   ("stor", 100), ("closet", 30), ("mech", 120), ("elec", 80), ("it", 80), ("server", 100),
                   ("exam", 110), ("office", 130), ("open", 800), ("work", 200)]
TYPICAL_SF = 150
SHAPE = 1.15                   # rooms are rarely square: perimeter ~ 4 x sqrt(area) x 1.15
DOOR_SF = 21.0
STATUS_LABEL = {"approved": "Approved measurements", "draft": "Measured, not yet approved",
                "suggested": "Suggested by the system from the plans", "estimated": "Estimated from the room schedule",
                "typical": "Typical room size (no size on the plans yet)"}


def _key(pid: int) -> str:
    return f"autoquote:{pid}"


def _put(key: str, data) -> None:
    if db.q1("SELECT 1 FROM app_settings WHERE key=?", (key,)):
        db.execute("UPDATE app_settings SET data=? WHERE key=?", (json.dumps(data), key))
    else:
        db.execute("INSERT INTO app_settings (key, data) VALUES (?,?)", (key, json.dumps(data)))


def _get(key: str, default=None):
    row = db.q1("SELECT data FROM app_settings WHERE key=?", (key,))
    return row["data"] if row else default


def last(pid: int) -> dict | None:
    return _get(_key(pid))


def history() -> list[dict]:
    return _get("autoquote_history", []) or []


def learned_factor() -> dict:
    """Median of final price / auto quote over won bids that were mostly starter-priced (needs 2+)."""
    won = [h for h in history() if h.get("outcome") == "won" and h.get("auto_raw") and h.get("final_price")
           and (h.get("starter_share") or 0) >= 0.5]
    if len(won) < 2:
        return {"factor": 1.0, "bids": len(won)}
    f = statistics.median(h["final_price"] / h["auto_raw"] for h in won[-10:])
    return {"factor": round(min(1.4, max(0.7, f)), 3), "bids": len(won)}


def _rates(settings: dict) -> tuple[dict, dict]:
    company = estimate.default_unit_rates()
    proj = settings.get("unit_rates") or {}
    rates, source = {}, {}
    for k, v in STARTER_RATES.items():
        if proj.get(k) not in (None, "") and proj.get(k) != company.get(k):
            rates[k], source[k] = float(proj[k]), "project"
        elif company.get(k) not in (None, ""):
            rates[k], source[k] = float(company[k]), "company"
        else:
            rates[k], source[k] = v, "starter"
    return rates, source


def _read_plans(pid: int) -> list[str]:
    """Ask the plan reader for suggestions on every current, calibrated vector sheet, and count doors from schedules."""
    notes = []
    for p in db.q("""SELECT p.id, p.sheet_number, p.stated_scales FROM pages p WHERE p.project_id=? AND p.superseded_by IS NULL
                     AND p.duplicate_of IS NULL AND p.is_raster=0
                     AND NOT EXISTS (SELECT 1 FROM calibrations c WHERE c.page_id=p.id)""", (pid,)):
        scales = {round(x["ft_per_pt"], 6): x["text"] for x in (p["stated_scales"] or []) if x.get("ft_per_pt")}
        if len(scales) == 1:
            text = next(iter(scales.values()))
            try:
                takeoff.add_calibration(p["id"], {"typed_scale": text, "name": "Auto (printed scale)",
                                                  "known_source": f"Auto quote: printed scale {text} - check one dimension"})
                notes.append(f"{p['sheet_number']}: scale set automatically from the printed scale {text} (check it with one known dimension in Takeoff).")
            except Exception as e:
                notes.append(f"{p['sheet_number']}: printed scale {text} could not be used ({e}).")
        elif len(scales) > 1:
            notes.append(f"{p['sheet_number']}: shows more than one scale ({', '.join(sorted(scales.values()))}); set the scale for each view "
                         "in Takeoff so the system can measure it.")
    pages = db.q("""SELECT p.id, p.sheet_number FROM pages p WHERE p.project_id=? AND p.superseded_by IS NULL
                    AND p.duplicate_of IS NULL AND p.is_raster=0
                    AND EXISTS (SELECT 1 FROM calibrations c WHERE c.page_id=p.id)""", (pid,))
    made = 0
    for p in pages:
        # keep sheets the estimator already measured by hand
        if db.q1("SELECT 1 FROM measurements WHERE page_id=? AND status<>'suggested'", (p["id"],)):
            continue
        try:
            r = takeoff.suggest_from_vectors(p["id"])
            made += len(r.get("created") or [])
        except Exception as e:      # sheet without room tags, unresolved scale, ...
            notes.append(f"{p['sheet_number'] or 'Sheet'}: {e}")
    try:
        made += len(takeoff.suggest_from_schedules(pid).get("created") or [])
    except Exception as e:
        notes.append(f"Door schedule: {e}")
    if not pages:
        notes.append("No floor plan has a scale yet: set the scale in Takeoff so the system can measure the rooms.")
    notes.insert(0, f"Plan reader added {made} suggested measurement(s).")
    return notes


def _estimated_lines(pid: int, measured_items: set) -> tuple[list[dict], list[str]]:
    """Room-schedule estimates for in-scope base items that have no measurement at all."""
    rooms = {r["number"]: r for r in db.q("SELECT * FROM rooms WHERE project_id=?", (pid,))}
    lines, skipped = [], []
    typical_ids = set()
    fake = -1
    for si in db.q("SELECT * FROM scope_items WHERE project_id=? AND in_scope=1 AND alternate=''", (pid,)):
        if si["id"] in measured_items:
            continue
        surf = si["surface"]
        room = rooms.get(si["room_number"] or "")
        area = room and room.get("schedule_area_sf")
        h = room and room.get("ceiling_height_ft")
        typical = False
        if not area and surf in ("wall", "ceiling", "trim") and si["room_number"]:
            words = re.findall(r"[a-z]+", (si["room_name"] or (room or {}).get("name") or "").lower())
            area = next((sf for k, sf in TYPICAL_ROOM_SF if k in words or any(w.startswith(k) and len(k) > 3 for w in words)), TYPICAL_SF)
            typical = True
        m = {"id": fake, "label": f"{si['room_number']} {si['room_name']} {surf} (estimated)".strip(), "typical": False, "basis": "allowance",
             "basis_note": "", "height_ft": None, "height_basis": "", "height_source": "", "segments": [], "length_ft": None,
             "area_sf": None, "deductions": [], "sf_per_unit": None, "faces_per_unit": 1}
        if surf in ("door", "frame"):
            m.update(quantity=2.0 if surf == "door" else 1.0, unit="EA", sf_per_unit=DOOR_SF if surf == "door" else 17.0,
                     basis_note="1 door assumed (no count yet)")
        elif area and surf in ("wall", "ceiling", "trim"):
            per = 4 * math.sqrt(area) * SHAPE
            if surf == "wall":
                hh = h or DEFAULT_HEIGHT
                m.update(quantity=round(per * hh - DOOR_SF, 1), unit="SF", height_ft=hh,
                         basis_note=f"{area:,.0f} SF room, ~{per:,.0f} LF of wall x {hh:g} ft" + ("" if h else " (height assumed)"))
            elif surf == "ceiling":
                m.update(quantity=round(area, 1), unit="SF", basis_note=f"{area:,.0f} SF from the room schedule")
            else:
                m.update(quantity=round(per, 1), unit="LF", sf_per_unit=0.5, basis_note=f"~{per:,.0f} LF around a {area:,.0f} SF room")
        else:
            skipped.append(f"{si['room_number'] or si['elevation'] or 'General'} {surf.replace('_', ' ')}")
            continue
        if typical and m.get("quantity") is not None:
            m["basis_note"] = f"typical {(si['room_name'] or 'room').lower()} size ~{area:,.0f} SF assumed; " + m["basis_note"]
        ln = estimate._line(m, si, inherited=False)
        ln["label"] = m["label"]
        if typical:
            typical_ids.add(fake)
        lines.append(ln)
        fake -= 1
    return lines, skipped, typical_ids


def run(pid: int, read_plans: bool = False) -> dict:
    if not db.get("projects", pid):
        raise ValueError("Project not found.")
    notes = _read_plans(pid) if read_plans else []
    inputs = estimate.build_inputs(pid, statuses=("approved", "draft", "suggested"))
    status = {m["id"]: m["status"] for m in db.q("SELECT id, status FROM measurements WHERE project_id=?", (pid,))}
    unresolved = [ln for ln in inputs["lines"] if ln["quantity"] is None]
    inputs["lines"] = [ln for ln in inputs["lines"] if ln["quantity"] is not None]
    measured = {ln["scope_item_id"] for ln in inputs["lines"]} | {ln["scope_item_id"] for ln in unresolved}
    est_lines, skipped, typical_ids = _estimated_lines(pid, measured)
    inputs["lines"] += est_lines

    s = copy.deepcopy(inputs["settings"])
    rates, source = _rates(s)
    s.update(price_method="unit", unit_rates=rates)
    s["overrides"] = [o for o in s.get("overrides", []) if o.get("target") != "final_price"]
    inputs["settings"] = s
    res = estimate.compute(inputs)

    learn = learned_factor()
    out_lines, by_surface, by_room, by_status = [], {}, {}, {}
    raw = low_spread = starter_amt = 0.0
    for cl in res["lines"]:
        if cl["alternate"]:
            continue
        mid = cl["measurement_id"]
        st = ("typical" if mid in typical_ids else "estimated") if mid < 0 else status.get(mid, "draft")
        amt = cl["unit_total"]
        rsrc = "line" if cl.get("unit_rate_source") == "line" else source.get(cl["surface"], "starter")
        sp = SPREAD[st] + (STARTER_SPREAD if rsrc == "starter" else 0)
        if cl.get("height_ft") is None and cl["unit"] == "SF" and cl["surface"] in ("wall", "exterior_wall"):
            sp += 0.05
        raw += amt
        low_spread += amt * sp
        if rsrc == "starter":
            starter_amt += amt
        surf = by_surface.setdefault(cl["surface"], {"surface": cl["surface"], "unit": cl["unit"], "quantity": 0.0, "amount": 0.0,
                                                    "rate": cl["unit_rate"], "rate_source": source.get(cl["surface"], "starter")})
        surf["quantity"] += cl["quantity"] or 0
        surf["amount"] += amt
        rk = cl["room_number"] or cl["elevation"] or "General"
        room = by_room.setdefault(rk, {"room": rk, "name": cl["room_name"] or "", "amount": 0.0, "estimated": False})
        room["amount"] += amt
        room["estimated"] = room["estimated"] or st in ("estimated", "typical")
        bs = by_status.setdefault(st, {"status": st, "label": STATUS_LABEL[st], "amount": 0.0, "lines": 0, "spread_pct": round(SPREAD[st] * 100)})
        bs["amount"] += amt
        bs["lines"] += 1
        out_lines.append({"measurement_id": mid if mid > 0 else None, "label": cl["label"], "room": rk, "surface": cl["surface"],
                          "quantity": cl["quantity"], "unit": cl["unit"], "rate": cl["unit_rate"], "rate_source": rsrc,
                          "amount": amt, "status": st, "note": cl.get("basis_note") or "",
                          "gallons": round((cl.get("primer_gal") or 0) + (cl.get("finish_gal") or 0), 1)})

    allow = sum(a["amount"] for a in res["allowances"])
    adj = starter_amt * (learn["factor"] - 1)
    likely = raw + adj + allow
    spread = low_spread * (learn["factor"] if starter_amt else 1)
    rnd = lambda x: float(round(x / 100) * 100)
    uncertain = []
    if unresolved:
        uncertain.append(f"{len(unresolved)} measurement(s) have no quantity yet (missing height or scale) and are not priced.")
    skipped = sorted(set(skipped))
    if skipped:
        uncertain.append(f"Not priced ({len(skipped)}): " + "; ".join(skipped[:12]) + (" ..." if len(skipped) > 12 else "") +
                         ". Measure these in Takeoff.")
    if by_status.get("typical"):
        uncertain.append(f"{by_status['typical']['lines']} item(s) priced at a typical room size because no size is on the plans yet (+/-40%).")
    if by_status.get("estimated"):
        uncertain.append(f"{by_status['estimated']['lines']} item(s) estimated from room sizes in the schedule (+/-25%). Measure them for a firmer number.")
    if by_status.get("suggested"):
        uncertain.append(f"{by_status['suggested']['lines']} measurement(s) suggested by the system and not reviewed yet.")
    no_h = [l for l in out_lines if l["surface"] == "wall" and l["status"] in ("estimated", "typical") and "height assumed" in l["note"]]
    if no_h:
        uncertain.append(f"{len(no_h)} room(s) priced at an assumed {DEFAULT_HEIGHT:g} ft wall height.")
    starters = sorted(k for k, v in source.items() if v == "starter" and k in by_surface)
    if starters:
        uncertain.append("Starter prices used for: " + ", ".join(k.replace("_", " ") for k in starters) +
                         ". Enter your own under Takeoff & unit prices.")
    if not out_lines:
        uncertain.insert(0, "Nothing to price yet. Upload the plans, read the finish schedule, set the scale on the floor plans, then run the auto quote again.")

    result = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "likely": round(likely, 2), "low": rnd(max(0.0, likely - spread)), "high": rnd(likely + spread),
        "raw": round(raw, 2), "allowances": round(allow, 2), "learned": {**learn, "adjustment": round(adj, 2)},
        "starter_share": round(starter_amt / raw, 3) if raw else 0.0,
        "rates": [{"surface": k, "rate": rates[k], "source": source[k], "unit": "EA" if k in ("door", "frame") else "LF" if k == "trim" else "SF"}
                  for k in STARTER_RATES],
        "by_surface": sorted(({**v, "quantity": round(v["quantity"], 1), "amount": round(v["amount"], 2)} for v in by_surface.values()),
                             key=lambda v: -v["amount"]),
        "by_room": sorted(({**v, "amount": round(v["amount"], 2)} for v in by_room.values()), key=lambda v: -v["amount"]),
        "by_status": [{**by_status[k], "amount": round(by_status[k]["amount"], 2)} for k in SPREAD if k in by_status],
        "gallons": round(sum(l["gallons"] for l in out_lines), 1),
        "lines": sorted(out_lines, key=lambda l: (str(l["room"]), l["surface"])),
        "uncertain": uncertain, "notes": notes,
        "alternates": [{"alternate": a["alternate"], "net_price": a["net_price"]} for a in res["alternates"]],
    }
    _put(_key(pid), result)
    return result


def record_result(pid: int, outcome: str, final_price: float | None) -> dict:
    if outcome not in ("won", "lost", "pending"):
        raise ValueError("Outcome must be won, lost or pending.")
    aq = last(pid)
    if not aq:
        raise ValueError("Run the auto quote on this project first.")
    if final_price is None:
        rev = db.q1("SELECT results FROM revisions WHERE project_id=? ORDER BY number DESC LIMIT 1", (pid,))
        res = rev["results"] if rev else None
        if isinstance(res, str):
            res = json.loads(res)
        final_price = (res or {}).get("totals", {}).get("final_price")
        if final_price is None and outcome == "won":
            raise ValueError("Save a revision of the estimate (or enter the final price) before marking the bid won.")
    h = [x for x in history() if x.get("project_id") != pid]
    if outcome != "pending":
        h.append({"project_id": pid, "outcome": outcome, "final_price": float(final_price) if final_price else None,
                  "auto_raw": aq["raw"] + aq["allowances"], "starter_share": aq["starter_share"],
                  "recorded_at": datetime.now().isoformat(timespec="seconds")})
    _put("autoquote_history", h)
    return {"history": h, "learned": learned_factor()}
