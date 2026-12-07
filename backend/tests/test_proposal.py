import io

import pymupdf
from PIL import Image


def _text(pdf: bytes) -> str:
    return "".join(p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf"))


def test_company_template_and_project_overrides(client, walkthrough):
    pid = walkthrough["project_id"]
    c = client.put("/api/company", json={"name": "Xtreme Paints LLC", "phone": "(555) 010-0100", "license": "PC-1",
                                         "signer_name": "Alex Rivera", "signer_title": "President", "logo": "evil.png"}).json()
    assert c["phone"] == "(555) 010-0100" and c["logo"] != "evil.png"          # logo only via upload
    t = client.get("/api/proposal-template").json()["template"]
    terms = t["terms"] + [{"title": "Custom term", "text": "Work governed by {state}."}]
    client.put("/api/proposal-template", json={"terms": terms, "governing_state": "Texas",
                                               "tm_rates": [{"description": "Painter", "unit": "hour", "rate": "85"}]})
    r = client.put(f"/api/projects/{pid}/proposal", json={"attention": "Jordan Smith", "duration": "6 weeks",
                                                         "overrides": {"warranty": "Two (2) year warranty for {project}."}}).json()
    assert r["resolved"]["overridden"] == ["warranty"]
    assert r["resolved"]["sections"]["terms"][-1]["title"] == "Custom term"
    pdf = client.get(f"/api/projects/{pid}/proposal-preview.pdf").content
    text = _text(pdf)
    for needle in ("Attn: Jordan Smith", "Two (2) year warranty for", "the State of Texas", "Custom term", "$85.00",
                   "PREVIEW", "6 weeks", "Alex Rivera"):
        assert needle in text, needle
    assert "{project}" not in text and "{state}" not in text


def test_saved_revision_keeps_its_wording(client, walkthrough):
    pid = walkthrough["project_id"]
    client.put("/api/proposal-template", json={"warranty": "Original warranty wording."})
    client.put(f"/api/projects/{pid}/proposal", json={"overrides": {}})
    rev = client.post(f"/api/projects/{pid}/revisions", json={"approve": False, "label": "t"}).json()
    client.put("/api/proposal-template", json={"warranty": "Changed later."})
    text = _text(client.get(f"/api/revisions/{rev['id']}/proposal.pdf").content)
    assert "Original warranty wording." in text and "Changed later." not in text and "PREVIEW" not in text


def test_logo_upload(client):
    bad = client.post("/api/company/logo", files={"file": ("x.png", b"not an image", "image/png")})
    assert bad.status_code == 400
    b = io.BytesIO()
    Image.new("RGB", (300, 100), "red").save(b, "PNG")
    c = client.post("/api/company/logo", files={"file": ("l.png", b.getvalue(), "image/png")}).json()
    assert c["logo"].endswith(".png")
    assert client.get(f"/api/company/logo/{c['logo']}").status_code == 200
    assert client.get("/api/company/logo/..%2Fxtreme.db").status_code == 404
    for evil in ("/%2E%2E/%2E%2E/backend/app/main.py", "/..%2F..%2Fbackend%2Fapp%2Fmain.py"):
        r = client.get(evil)
        assert b"FastAPI" not in r.content


def test_contract_articles_and_old_default_upgrade(client, walkthrough):
    import json
    from app import db, proposal
    old = json.loads(proposal._OLD_DEFAULTS.read_text())
    # a company that saved the template before the contract was expanded, with one section changed by hand
    db.execute("DELETE FROM app_settings WHERE key='proposal_template'")
    proposal._put("proposal_template", {**old, "warranty": "Our own warranty."})
    t = client.get("/api/proposal-template").json()["template"]
    assert t["warranty"] == "Our own warranty."                       # edited by the company: kept
    assert t["terms"] == proposal.DEFAULT_TEMPLATE["terms"]           # untouched: follows the new contract
    assert t["governing_state"] == "Florida"
    pid = walkthrough["project_id"]
    client.put(f"/api/projects/{pid}/proposal", json={"overrides": {}})
    text = _text(client.get(f"/api/projects/{pid}/proposal-preview.pdf").content)
    for needle in ("PART A", "PART B", "PART C", "Article 1. Parties and contract documents", "Article 16. Indemnification",
                   "PCA Industry Standard P4", "Section 725.06", "Chapter 713", "the State of Florida", "SUBCONTRACTOR"):
        assert needle in text, needle
    client.post("/api/proposal-template/reset")
