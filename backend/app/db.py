"""SQLite persistence. Plain sqlite3 with JSON columns keeps the first version simple and portable."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("XP_DATA_DIR", BASE_DIR / "data"))
FILES_DIR = DATA_DIR / "files"

_local = threading.local()

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    client TEXT DEFAULT '',
    gc TEXT DEFAULT '',
    address TEXT DEFAULT '',
    bid_date TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    is_demo INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    work_pdf_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    kind TEXT NOT NULL,              -- pdf | image
    page_count INTEGER DEFAULT 0,
    upload_seq INTEGER NOT NULL,     -- order received; later uploads win ties
    uploaded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    page_index INTEGER NOT NULL,     -- 0-based index within the original file
    pdf_page_number INTEGER NOT NULL,-- 1-based, as shown in a PDF reader
    sheet_number TEXT DEFAULT '',
    title TEXT DEFAULT '',
    discipline TEXT DEFAULT '',
    revision TEXT DEFAULT '',
    revision_rank INTEGER DEFAULT 0,
    rev_date TEXT DEFAULT '',
    doc_types TEXT DEFAULT '[]',     -- json list, a page can hold several document types
    primary_group TEXT DEFAULT 'other',
    text TEXT DEFAULT '',
    words TEXT DEFAULT '[]',         -- json [[x0,y0,x1,y1,"word",conf], ...] in page points
    lines TEXT DEFAULT '[]',         -- json [{text, bbox, size}]
    text_source TEXT DEFAULT 'vector', -- vector | ocr | mixed | none
    ocr_confidence REAL,
    width REAL, height REAL,
    stated_scales TEXT DEFAULT '[]', -- json [{text, ft_per_pt, bbox}]
    not_to_scale INTEGER DEFAULT 0,
    nts_regions TEXT DEFAULT '[]',
    is_raster INTEGER DEFAULT 0,
    is_painting INTEGER DEFAULT 0,
    text_hash TEXT DEFAULT '',
    superseded_by INTEGER REFERENCES pages(id) ON DELETE SET NULL,
    duplicate_of INTEGER REFERENCES pages(id) ON DELETE SET NULL,
    manual_fields TEXT DEFAULT '{}'  -- fields the estimator corrected by hand
);

CREATE TABLE IF NOT EXISTS painting_refs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    category TEXT NOT NULL,          -- note | spec | schedule | legend | alternate | addendum | specialty | other_trade
    keyword TEXT,
    snippet TEXT,
    bbox TEXT
);

CREATE TABLE IF NOT EXISTS findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,              -- conflict | missing_document | superseded | duplicate | unresolved | ocr | scale | info
    severity TEXT NOT NULL,          -- blocker | warning | info
    message TEXT NOT NULL,
    refs TEXT DEFAULT '[]',          -- json [{page_id, bbox, snippet}]
    fingerprint TEXT,
    status TEXT DEFAULT 'open',      -- open | resolved | acknowledged
    resolution TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    building TEXT DEFAULT '',
    level TEXT DEFAULT '',
    number TEXT NOT NULL,
    name TEXT DEFAULT '',
    ceiling_height_ft REAL,
    height_source TEXT DEFAULT '',   -- e.g. "A-601 p4 finish schedule row 101" or "estimator allowance"
    height_basis TEXT DEFAULT '',    -- explicit | allowance | ''
    height_ref TEXT DEFAULT '{}',
    schedule_area_sf REAL,
    on_plan_page_id INTEGER,
    plan_tag_bbox TEXT
);

CREATE TABLE IF NOT EXISTS scope_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    building TEXT DEFAULT '', level TEXT DEFAULT '',
    room_number TEXT DEFAULT '', room_name TEXT DEFAULT '', elevation TEXT DEFAULT '',
    surface TEXT DEFAULT '',         -- wall | ceiling | door | frame | trim | exposed_structure | exterior_wall | specialty
    substrate TEXT DEFAULT '', prep TEXT DEFAULT '', primer TEXT DEFAULT '',
    finish_coats INTEGER,
    product TEXT DEFAULT '', system_code TEXT DEFAULT '', manufacturer TEXT DEFAULT '',
    color_name TEXT DEFAULT '', color_code TEXT DEFAULT '', sheen TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    finish_tag TEXT DEFAULT '',
    alternate TEXT DEFAULT '',       -- '' for base bid, e.g. 'ALT-1'
    in_scope INTEGER DEFAULT 1,
    responsibility TEXT DEFAULT 'painting contractor',
    primer_product_code TEXT DEFAULT '',
    finish_product_code TEXT DEFAULT '',
    sources TEXT DEFAULT '[]',       -- json [{page_id, sheet, pdf_page, snippet, bbox}]
    issues TEXT DEFAULT '[]',        -- json [{type, message}]
    origin TEXT DEFAULT 'rules',     -- rules | ai | manual
    review_status TEXT DEFAULT 'needs review', -- needs review | confirmed
    locked_fields TEXT DEFAULT '[]', -- fields the estimator corrected; re-extraction will not overwrite
    extract_key TEXT DEFAULT '',     -- natural key so re-extraction updates instead of duplicating
    alt_replaces TEXT DEFAULT '[]',  -- for alternates: extract_keys of base items replaced ("in lieu of")
    size_note TEXT DEFAULT ''        -- e.g. door size from schedule
);

CREATE TABLE IF NOT EXISTS scope_edits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope_item_id INTEGER NOT NULL REFERENCES scope_items(id) ON DELETE CASCADE,
    field TEXT, old_value TEXT, new_value TEXT, reason TEXT NOT NULL, edited_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    scope_item_id INTEGER,
    finding_id INTEGER,
    question TEXT NOT NULL,
    reference TEXT DEFAULT '',
    status TEXT DEFAULT 'open',
    answer TEXT DEFAULT '',
    auto INTEGER DEFAULT 0,
    fingerprint TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS calibrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    name TEXT DEFAULT 'Sheet',
    region TEXT,                     -- json [x0,y0,x1,y1] viewport, null = whole sheet
    p1 TEXT NOT NULL, p2 TEXT NOT NULL,
    known_length_ft REAL NOT NULL,
    known_source TEXT DEFAULT '',
    ft_per_pt REAL NOT NULL,
    check_p1 TEXT, check_p2 TEXT, check_known_ft REAL, check_measured_ft REAL, check_error_pct REAL,
    stated_scale_ft_per_pt REAL, stated_scale_error_pct REAL,
    warnings TEXT DEFAULT '[]',
    override_reason TEXT DEFAULT '',
    typed_scale TEXT DEFAULT '',     -- e.g. 1/8" = 1'-0" when the scale was typed instead of picked
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS measurements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    page_id INTEGER REFERENCES pages(id) ON DELETE SET NULL,
    calibration_id INTEGER REFERENCES calibrations(id) ON DELETE SET NULL,
    scope_item_id INTEGER REFERENCES scope_items(id) ON DELETE SET NULL,
    tool TEXT NOT NULL,              -- line | polyline | polygon | count | manual
    points TEXT DEFAULT '[]',
    measure_kind TEXT NOT NULL,      -- wall_area | ceiling_area | area | length | count
    label TEXT DEFAULT '',
    length_ft REAL, area_sf REAL, perimeter_ft REAL, count INTEGER,
    height_ft REAL, height_source TEXT DEFAULT '', height_basis TEXT DEFAULT '',
    deductions TEXT DEFAULT '[]',    -- [{label, width_ft, height_ft, qty}]
    faces_per_unit REAL DEFAULT 1,   -- door faces per door, etc.
    sf_per_unit REAL,                -- paintable SF per EA or per LF (material conversion)
    quantity REAL,                   -- net quantity in unit (null = unresolved)
    unit TEXT,                       -- SF | LF | EA
    basis TEXT DEFAULT 'calibrated', -- calibrated | explicit | allowance
    basis_note TEXT DEFAULT '',
    origin TEXT DEFAULT 'manual',    -- manual | suggested
    status TEXT DEFAULT 'draft',     -- suggested | draft | approved
    approved_at TEXT,
    notes TEXT DEFAULT '',
    duplicate_ok_reason TEXT DEFAULT '',
    problems TEXT DEFAULT '[]',
    source_ref TEXT DEFAULT '{}',    -- where an explicit quantity / height came from
    segment_heights TEXT DEFAULT '[]', -- per wall segment overrides [{height_ft, basis, source} | null]
    segments TEXT DEFAULT '[]',      -- computed per segment [{n, length_ft, height_ft, basis, source}]
    color TEXT DEFAULT ''            -- optional display color on the drawing
);

CREATE TABLE IF NOT EXISTS markups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
    kind TEXT NOT NULL DEFAULT 'polygon',   -- polygon | rect | polyline
    points TEXT DEFAULT '[]',
    color TEXT DEFAULT '#ffd400',
    label TEXT DEFAULT '',
    note TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pricebook_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    record_type TEXT NOT NULL,       -- material | sundry | labor_rate | production | equipment
    code TEXT NOT NULL,
    description TEXT DEFAULT '',
    manufacturer TEXT DEFAULT '',
    category TEXT DEFAULT '',        -- primer | finish | specialty | block_filler ...
    unit TEXT DEFAULT '',
    package_size REAL,               -- gallons per package (materials) / units per package (sundries)
    package_price REAL,
    coverage_sf_per_gal REAL,
    compatible_substrates TEXT DEFAULT '',
    usage_basis TEXT DEFAULT '',     -- sundries: sf | lf | ea
    usage_per_package REAL,          -- sundries: basis units served by one package
    activity TEXT DEFAULT '',        -- production: prep | protect | prime | finish | cleanup
    surface TEXT DEFAULT '',
    production_rate REAL,            -- units per hour
    production_unit TEXT DEFAULT '',
    crew_size REAL DEFAULT 1,        -- 1 = rate is per worker-hour; N = rate is per crew-hour of N workers
    rate REAL,                       -- labor $/hr loaded, equipment $/day
    price_source TEXT DEFAULT '',
    effective_date TEXT DEFAULT '',
    is_quote INTEGER DEFAULT 0,
    notes TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS estimate_settings (
    project_id INTEGER PRIMARY KEY REFERENCES projects(id) ON DELETE CASCADE,
    data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    data TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    number INTEGER NOT NULL,
    label TEXT DEFAULT '',
    approved INTEGER DEFAULT 0,
    acknowledgements TEXT DEFAULT '[]',
    inputs TEXT NOT NULL,            -- frozen snapshot of quantities, scope, price book rows, settings
    results TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def db_path() -> Path:
    return DATA_DIR / "xtreme.db"


def connect() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    path = str(db_path())
    if conn is None or getattr(_local, "path", None) != path:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        _local.conn = conn
        _local.path = path
    return conn


def init_db() -> None:
    conn = connect()
    conn.executescript(SCHEMA)
    _migrate(conn)
    conn.commit()


def _migrate(conn: sqlite3.Connection) -> None:
    """Add columns that exist in SCHEMA but not in an older database file (additive upgrades only)."""
    ref = sqlite3.connect(":memory:")
    ref.executescript(SCHEMA)
    for (table,) in ref.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for cid, name, ctype, notnull, default, pk in ref.execute(f"PRAGMA table_info({table})"):
            if name not in have:
                decl = f"ALTER TABLE {table} ADD COLUMN {name} {ctype}"
                if default is not None:
                    decl += f" DEFAULT {default}"
                conn.execute(decl)
    ref.close()


def reset_connection() -> None:
    conn = getattr(_local, "conn", None)
    if conn is not None:
        conn.close()
    _local.conn = None


JSON_COLS = {
    "doc_types", "words", "lines", "stated_scales", "nts_regions", "manual_fields", "bbox", "refs", "height_ref",
    "plan_tag_bbox", "sources", "alt_replaces", "issues", "locked_fields", "region", "p1", "p2", "check_p1", "check_p2",
    "warnings", "points", "problems", "segment_heights", "segments", "source_ref", "deductions", "data", "acknowledgements", "inputs", "results",
}


def _decode(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    for k, v in d.items():
        if k in JSON_COLS and isinstance(v, str):
            try:
                d[k] = json.loads(v)
            except json.JSONDecodeError:
                pass
    return d


def _encode(v: Any) -> Any:
    if isinstance(v, (dict, list)):
        return json.dumps(v)
    if isinstance(v, bool):
        return int(v)
    return v


def q(sql: str, params: Iterable = ()) -> list[dict]:
    return [_decode(r) for r in connect().execute(sql, tuple(params)).fetchall()]


def q1(sql: str, params: Iterable = ()) -> dict | None:
    return _decode(connect().execute(sql, tuple(params)).fetchone())


def insert(table: str, values: dict) -> int:
    cols = list(values.keys())
    sql = f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})"
    cur = connect().execute(sql, [_encode(values[c]) for c in cols])
    connect().commit()
    return int(cur.lastrowid)


def update(table: str, row_id: int, values: dict, key: str = "id") -> None:
    if not values:
        return
    cols = list(values.keys())
    sql = f"UPDATE {table} SET {','.join(c + '=?' for c in cols)} WHERE {key}=?"
    connect().execute(sql, [_encode(values[c]) for c in cols] + [row_id])
    connect().commit()


def execute(sql: str, params: Iterable = ()) -> None:
    connect().execute(sql, tuple(params))
    connect().commit()


def get(table: str, row_id: int) -> dict | None:
    return q1(f"SELECT * FROM {table} WHERE id=?", (row_id,))
