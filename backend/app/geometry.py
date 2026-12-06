"""Deterministic takeoff geometry: calibration, measurement quantities, vector suggestions, double-count checks.

All coordinates are PDF points on the displayed (rotated) page. A calibration converts points to feet. No scale is
ever assumed: a measurement without a calibration (or an explicit/allowance basis) has no quantity.
"""
from __future__ import annotations

import math

from .units import find_all_dimensions, parse_scale

DEFAULT_SF_PER_UNIT = {"door": 21.0, "frame": 8.5, "trim": 0.5}   # editable per measurement
DEFAULT_FACES = {"door": 2.0}


def dist(p, q) -> float:
    return math.hypot(q[0] - p[0], q[1] - p[1])


def polyline_length(pts) -> float:
    return sum(dist(a, b) for a, b in zip(pts, pts[1:]))


def polygon_area(pts) -> float:
    if len(pts) < 3:
        return 0.0
    s = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
        s += x0 * y1 - x1 * y0
    return abs(s) / 2


def polygon_perimeter(pts) -> float:
    if len(pts) < 2:
        return 0.0
    return polyline_length(list(pts) + [pts[0]])


def _angle(p, q) -> float:
    return math.degrees(math.atan2(q[1] - p[1], q[0] - p[0])) % 180


def _nearest_label(labels: list[dict], pt) -> tuple[dict | None, float]:
    best, bd = None, 1e18
    for lb in labels:
        b = lb["bbox"]
        c = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        d = dist(c, pt)
        if d < bd:
            best, bd = lb, d
    return best, bd


def calibrate(p1, p2, known_ft: float, page: dict, check_p1=None, check_p2=None, check_known_ft=None,
              region=None, typed_scale: str = "") -> dict:
    """Build a calibration from two picked points and a known length, or from a typed scale such as
    1/8" = 1'-0". Optionally verify against a second known dimension. Returns calibration fields + warnings."""
    typed = None
    if typed_scale:
        found = parse_scale(typed_scale)
        if not found:
            raise ValueError("Could not read that scale. Type it like 1/8\" = 1'-0\" or 3/16\" = 1'-0\".")
        typed = found[0]
        ft_per_pt = typed["ft_per_pt"]
        p1 = p2 = None
        known_ft = None
    else:
        if known_ft is None or known_ft <= 0:
            raise ValueError("Known length must be a positive number of feet.")
        d = dist(p1, p2)
        if d < 5:
            raise ValueError("Calibration points are too close together; pick the ends of a long dimension.")
        ft_per_pt = known_ft / d
    out = {"p1": list(p1) if p1 else [], "p2": list(p2) if p2 else [], "known_length_ft": known_ft or 0,
           "ft_per_pt": ft_per_pt, "region": region, "typed_scale": typed["text"] if typed else "",
           "warnings": [], "check_measured_ft": None, "check_error_pct": None,
           "stated_scale_ft_per_pt": None, "stated_scale_error_pct": None}
    if typed:
        out["warnings"].append({"code": "typed_scale", "severity": "warning",
                                "message": f"Scale typed as {typed['text']}. This assumes the sheet is printed at full size; "
                                           f"half-size sets, reduced PDFs and scans are not. Add a check dimension to verify."})
    if check_p1 and check_p2 and check_known_ft:
        measured = dist(check_p1, check_p2) * ft_per_pt
        err = (measured - check_known_ft) / check_known_ft * 100
        out.update(check_p1=list(check_p1), check_p2=list(check_p2), check_known_ft=check_known_ft,
                   check_measured_ft=round(measured, 3), check_error_pct=round(err, 2))
        if typed and abs(err) <= 0.75:
            out["warnings"] = [w for w in out["warnings"] if w["code"] != "typed_scale"]
        perpendicular = bool(p1) and abs(((_angle(p1, p2) - _angle(check_p1, check_p2)) + 90) % 180 - 90) > 45
        if abs(err) > 2:
            out["warnings"].append({"code": "distortion", "severity": "blocker",
                                    "message": f"Check dimension measures {measured:.2f} ft vs {check_known_ft:.2f} ft known "
                                               f"({err:+.1f}%). The sheet is likely distorted{' (non-uniform X/Y scaling)' if perpendicular else ''} "
                                               f"or the wrong dimension was picked. Do not use without review."})
        elif abs(err) > 0.75:
            out["warnings"].append({"code": "check_mismatch", "severity": "warning",
                                    "message": f"Check dimension is off by {err:+.2f}% - acceptable for estimating but verify."})
    elif typed:
        pass
    elif page.get("is_raster"):
        out["warnings"].append({"code": "raster_unverified", "severity": "warning",
                                "message": "Scanned sheet: add a second known dimension (ideally perpendicular) to detect scan distortion."})
    else:
        out["warnings"].append({"code": "unverified", "severity": "info",
                                "message": "No second dimension checked. Add one when available."})
    if p1:
        mid = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)
    elif region:
        mid = ((region[0] + region[2]) / 2, (region[1] + region[3]) / 2)
    elif check_p1 and check_p2:
        mid = ((check_p1[0] + check_p2[0]) / 2, (check_p1[1] + check_p2[1]) / 2)
    else:
        mid = ((page.get("width") or 0) / 2, (page.get("height") or 0) / 2)
    labels = [dict(s, kind="scale") for s in (page.get("stated_scales") or [])] + \
             [dict(n, kind="nts") for n in (page.get("nts_regions") or [])]
    if region:
        rx0, ry0, rx1, ry1 = region
        inside = [lb for lb in labels if rx0 - 40 <= lb["bbox"][0] <= rx1 + 40 and ry0 - 40 <= lb["bbox"][1] <= ry1 + 80]
        labels = inside or labels
    lb, _ = _nearest_label(labels, mid)
    if lb is not None and lb["kind"] == "nts":
        out["warnings"].append({"code": "nts", "severity": "blocker",
                                "message": f"The nearest view label says \"{lb['text']}\". Views marked not to scale must not be measured; "
                                           f"use explicit dimensions instead, or record an override reason."})
    elif lb is not None:
        stated = lb["ft_per_pt"]
        err = (ft_per_pt - stated) / stated * 100
        out["stated_scale_ft_per_pt"] = stated
        out["stated_scale_error_pct"] = round(err, 2)
        if abs(err) > 2:
            out["warnings"].append({"code": "stated_scale_mismatch", "severity": "warning",
                                    "message": f"Calibration differs from the stated scale \"{lb['text']}\" by {err:+.1f}%. "
                                               f"The sheet may be printed at a different size, or the view uses another scale. "
                                               f"Your calibration is used; the stated scale is never assumed."})
    return out


def blocking_warnings(cal: dict) -> list[dict]:
    if cal.get("override_reason"):
        return []
    return [w for w in (cal.get("warnings") or []) if w.get("severity") == "blocker"]


def calibration_for_point(cals: list[dict], pt) -> dict | None:
    """Viewport calibration whose region contains pt (smallest wins), else the sheet-wide calibration."""
    inside = []
    for c in cals:
        r = c.get("region")
        if r and r[0] <= pt[0] <= r[2] and r[1] <= pt[1] <= r[3]:
            inside.append(((r[2] - r[0]) * (r[3] - r[1]), c))
    if inside:
        return min(inside, key=lambda t: t[0])[1]
    sheet = [c for c in cals if not c.get("region")]
    return sheet[-1] if sheet else None


def deduction_total(deds) -> float:
    total = 0.0
    for d in deds or []:
        w, h, n = d.get("width_ft"), d.get("height_ft"), d.get("qty", 1)
        if w is None or h is None:
            continue
        total += float(w) * float(h) * float(n or 0)
    return total


def compute(m: dict, cal: dict | None) -> dict:
    """Recalculate a measurement's quantity. Returns fields to store and a list of open problems."""
    pts = m.get("points") or []
    tool = m["tool"]
    kind = m["measure_kind"]
    out = {"length_ft": None, "area_sf": None, "perimeter_ft": None, "count": None, "quantity": None, "unit": None,
           "segments": []}
    problems = []
    if kind == "count":
        out["unit"] = "EA"
    elif kind == "length":
        out["unit"] = "LF"
    else:
        out["unit"] = "SF"

    if tool == "manual":
        q = m.get("quantity")
        out["quantity"] = q
        out["unit"] = m.get("unit") or out["unit"]
        if q is None:
            problems.append("Enter a quantity.")
        if m.get("basis") == "calibrated":
            problems.append("Manual quantities must be marked explicit (with source) or allowance.")
        if not (m.get("basis_note") or "").strip():
            problems.append("Record the source of the explicit dimension or the reason for the allowance.")
        if kind == "count" and q is not None:
            out["count"] = int(round(float(q) / float(m.get("faces_per_unit") or 1)))
        return {**out, "problems": problems}

    if kind == "count":
        n = len(pts)
        out["count"] = n
        out["quantity"] = round(n * float(m.get("faces_per_unit") or 1), 2)
        return {**out, "problems": problems}

    if cal is None:
        problems.append("No calibration covers this measurement. Calibrate the sheet or viewport first.")
        return {**out, "problems": problems}
    k = cal["ft_per_pt"]
    if tool == "polygon":
        out["area_sf"] = round(polygon_area(pts) * k * k, 2)
        out["perimeter_ft"] = round(polygon_perimeter(pts) * k, 2)
        length = out["perimeter_ft"]
    else:
        length = round(polyline_length(pts) * k, 2)
    out["length_ft"] = length
    ded = deduction_total(m.get("deductions"))
    if kind == "wall_area":
        h = m.get("height_ft")
        ring = list(pts) + [pts[0]] if tool == "polygon" and len(pts) > 2 else list(pts)
        seg_len = [dist(a, b) * k for a, b in zip(ring, ring[1:])]
        overrides = m.get("segment_heights") or []
        segs, total, missing = [], 0.0, False
        for i, L in enumerate(seg_len):
            ov = overrides[i] if i < len(overrides) and isinstance(overrides[i], dict) else None
            if ov and ov.get("height_ft") not in (None, ""):
                sh, src, basis = float(ov["height_ft"]), (ov.get("source") or "").strip(), ov.get("basis") or "explicit"
                if not src:
                    problems.append(f"Segment {i + 1} height needs a source sheet or allowance reason.")
            elif h is not None:
                sh, src, basis = float(h), "", "default"
            else:
                sh, src, basis, missing = None, "", "", True
            segs.append({"n": i + 1, "length_ft": round(L, 2), "height_ft": sh, "basis": basis, "source": src})
            if sh is not None:
                total += L * sh
        out["segments"] = segs
        if missing:
            problems.append("Wall height is missing. Enter a verified height (and its source) or mark it as an estimator allowance.")
        else:
            out["quantity"] = round(total - ded, 2)
    elif kind in ("ceiling_area", "area"):
        if tool != "polygon":
            problems.append("Area measurements need a closed polygon.")
        else:
            out["quantity"] = round(out["area_sf"] - ded, 2)
    elif kind == "length":
        out["quantity"] = length
    if out["quantity"] is not None and out["quantity"] < 0:
        problems.append("Deductions exceed the gross quantity.")
    for w in blocking_warnings(cal):
        problems.append("Calibration problem: " + w["message"])
    return {**out, "problems": problems}


# ---------------------------------------------------------------- vector suggestions

def _edge_dir(a, b, centroid) -> str | None:
    """Compass side of an axis-aligned room edge, assuming plan north is up on the sheet."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy)
    if L == 0:
        return None
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    if abs(dy) / L < 0.05:   # horizontal edge
        return "N" if my < centroid[1] else "S"
    if abs(dx) / L < 0.05:   # vertical edge
        return "W" if mx < centroid[0] else "E"
    return None


def suggest_room_polygons(segments: list, tags: list[dict], region=None, ft_per_pt: float = 1.0) -> list[dict]:
    """Find closed room boundaries from vector linework. tags: [{number, point}]. Returns per room
    {number, ring: [[x,y]...], area_pts, reliable, reason}. A room is only 'reliable' when exactly one
    reasonably sized closed face contains its tag and no other tag."""
    from shapely.geometry import LineString, Point, Polygon
    from shapely.ops import polygonize, unary_union

    if region:
        x0, y0, x1, y1 = region
        segments = [s for s in segments if x0 - 5 <= min(s[0], s[2]) and max(s[0], s[2]) <= x1 + 5
                    and y0 - 5 <= min(s[1], s[3]) and max(s[1], s[3]) <= y1 + 5]
    lines = [LineString([(s[0], s[1]), (s[2], s[3])]) for s in segments if (s[0], s[1]) != (s[2], s[3])]
    if not lines:
        return []
    merged = unary_union(lines)
    faces = [Polygon(f.exterior) for f in polygonize(merged)]
    min_area = 20 / (ft_per_pt ** 2)        # ignore faces under 20 SF (tag boxes, symbols)
    max_area = 50000 / (ft_per_pt ** 2)
    faces = [f for f in faces if min_area <= f.area <= max_area]
    out = []
    for t in tags:
        pt = Point(t["point"])
        containing = sorted([f for f in faces if f.contains(pt)], key=lambda f: f.area)
        if not containing:
            out.append({"number": t["number"], "ring": None, "reliable": False,
                        "reason": "No closed boundary found around the room tag (open door gaps or broken linework). Trace it manually."})
            continue
        f = containing[0]
        others = [o for o in tags if o["number"] != t["number"] and f.contains(Point(o["point"]))]
        if others:
            out.append({"number": t["number"], "ring": None, "reliable": False,
                        "reason": f"Smallest closed boundary also contains room(s) {', '.join(o['number'] for o in others)}. Trace manually."})
            continue
        ring = [[round(x, 2), round(y, 2)] for x, y in list(f.exterior.coords)[:-1]]
        out.append({"number": t["number"], "ring": _simplify(ring), "area_pts": f.area, "reliable": True, "reason": ""})
    return out


def _simplify(ring):
    """Drop collinear vertices introduced by noding."""
    out = []
    n = len(ring)
    for i in range(n):
        a, b, c = ring[i - 1], ring[i], ring[(i + 1) % n]
        cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if abs(cross) > 1e-3:
            out.append(b)
    return out or ring


def wall_chains(ring: list, dirs: set[str]) -> list[list]:
    """Split a room ring into contiguous polylines of edges facing the requested compass sides."""
    cx = sum(p[0] for p in ring) / len(ring)
    cy = sum(p[1] for p in ring) / len(ring)
    edges = []
    n = len(ring)
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        edges.append((a, b, _edge_dir(a, b, (cx, cy))))
    if dirs >= {"N", "E", "S", "W"} or "ALL" in dirs:
        return [ring + [ring[0]]]
    sel = [e[2] in dirs for e in edges]
    if all(sel):
        return [ring + [ring[0]]]
    # rotate so we start just after an unselected edge
    start = next(i for i in range(n) if not sel[i])
    chains, cur = [], []
    for k in range(1, n + 1):
        i = (start + k) % n
        a, b, _ = edges[i]
        if sel[i]:
            if not cur:
                cur = [a, b]
            else:
                cur.append(b)
        elif cur:
            chains.append(cur)
            cur = []
    if cur:
        chains.append(cur)
    return chains


def nearby_dimensions(lines: list[dict], pt, limit: int = 6, radius: float = 250) -> list[dict]:
    """Explicit dimension strings printed near a point (used to suggest a known length when calibrating)."""
    out = []
    for ln in lines or []:
        for txt, val in find_all_dimensions(ln["text"]):
            b = ln["bbox"]
            c = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            d = dist(c, pt)
            if d <= radius:
                out.append({"text": txt, "feet": round(val, 4), "bbox": b, "distance": round(d, 1), "line": ln["text"]})
    out.sort(key=lambda x: x["distance"])
    return out[:limit]


def polygons_overlap_ratio(a: list, b: list) -> float:
    from shapely.geometry import Polygon
    try:
        pa, pb = Polygon(a), Polygon(b)
        if not pa.is_valid or not pb.is_valid or pa.area == 0 or pb.area == 0:
            return 0.0
        return pa.intersection(pb).area / min(pa.area, pb.area)
    except Exception:
        return 0.0
