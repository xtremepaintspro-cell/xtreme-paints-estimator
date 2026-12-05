"""Run the full demo walkthrough against the API (in-process) and write exports to demo_output/.

    python scripts/run_demo.py

Uses a separate demo database (demo_output/demo_data) so it never touches your real projects.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "demo_output"
os.environ.setdefault("XP_DATA_DIR", str(OUT / "demo_data"))
sys.path.insert(0, str(ROOT / "backend"))

import shutil  # noqa: E402

shutil.rmtree(os.environ["XP_DATA_DIR"], ignore_errors=True)

from fastapi.testclient import TestClient  # noqa: E402

from app.demo_walkthrough import run  # noqa: E402
from app.main import app  # noqa: E402

with TestClient(app) as client:
    run(client, OUT)
print("\nDone. Open demo_output/customer_proposal.pdf")
