"""Auto quote: a priced range from everything known so far, without touching the real estimate."""
import pytest


def test_auto_quote_prices_everything_and_leaves_estimate_alone(client, walkthrough):
    pid = walkthrough["project_id"]
    before = client.get(f"/api/projects/{pid}/estimate").json()["totals"]["final_price"]
    settings_before = client.get(f"/api/projects/{pid}/estimate-settings").json()
    r = client.post(f"/api/projects/{pid}/auto-quote", json={"read_plans": True})
    assert r.status_code == 200, r.text
    q = r.json()
    assert q["low"] <= q["likely"] <= q["high"] and q["likely"] > 0
    assert q["by_surface"] and q["by_room"] and q["lines"]
    assert sum(s["amount"] for s in q["by_surface"]) == pytest.approx(q["raw"], abs=0.05)
    assert q["likely"] == pytest.approx(q["raw"] + q["allowances"] + q["learned"]["adjustment"], abs=0.05)
    assert {r["source"] for r in q["rates"]} <= {"project", "company", "starter"}
    assert any(n.startswith("Plan reader added") for n in q["notes"])
    # the real estimate and its settings are unchanged
    assert client.get(f"/api/projects/{pid}/estimate").json()["totals"]["final_price"] == pytest.approx(before)
    assert client.get(f"/api/projects/{pid}/estimate-settings").json() == settings_before
    assert client.get(f"/api/projects/{pid}/auto-quote").json()["quote"]["likely"] == q["likely"]


def test_room_schedule_estimate_for_unmeasured_rooms(client, walkthrough):
    from app import db
    pid = walkthrough["project_id"]
    rid = db.insert("rooms", {"project_id": pid, "number": "888", "name": "Training", "schedule_area_sf": 400.0})
    si = client.post(f"/api/projects/{pid}/scope", json={"surface": "wall", "room_number": "888", "finish_coats": 2}).json()
    q = client.post(f"/api/projects/{pid}/auto-quote", json={}).json()
    ln = next(l for l in q["lines"] if l["room"] == "888")
    assert ln["status"] == "estimated" and ln["measurement_id"] is None
    per = 4 * 20 * 1.15
    assert ln["quantity"] == pytest.approx(per * 9 - 21, abs=0.2)
    assert any("assumed 9 ft" in u for u in q["uncertain"])
    client.delete(f"/api/scope/{si['id']}")
    db.execute("DELETE FROM rooms WHERE id=?", (rid,))


def test_won_bids_teach_the_starter_prices(client, walkthrough):
    from app import autoquote
    pid = walkthrough["project_id"]
    q = client.post(f"/api/projects/{pid}/auto-quote", json={}).json()
    assert client.post(f"/api/projects/{pid}/bid-result", json={"outcome": "maybe"}).status_code == 400
    autoquote._put("autoquote_history", [
        {"project_id": 9001, "outcome": "won", "final_price": 120.0, "auto_raw": 100.0, "starter_share": 1.0},
        {"project_id": 9002, "outcome": "won", "final_price": 110.0, "auto_raw": 100.0, "starter_share": 0.9},
        {"project_id": 9003, "outcome": "lost", "final_price": 50.0, "auto_raw": 100.0, "starter_share": 1.0}])
    assert autoquote.learned_factor() == {"factor": 1.15, "bids": 2}
    r = client.post(f"/api/projects/{pid}/bid-result", json={"outcome": "won", "final_price": 1000}).json()
    assert len(r["history"]) == 4
    q2 = client.post(f"/api/projects/{pid}/auto-quote", json={}).json()
    if q2["starter_share"]:
        assert q2["likely"] > q["likely"] and q2["learned"]["adjustment"] > 0
    autoquote._put("autoquote_history", [])


def test_typical_size_and_printed_scale(client, walkthrough):
    from app import db
    pid = walkthrough["project_id"]
    si = client.post(f"/api/projects/{pid}/scope", json={"surface": "ceiling", "room_number": "889", "room_name": "OFFICE"}).json()
    q = client.post(f"/api/projects/{pid}/auto-quote", json={"read_plans": True}).json()
    ln = next(l for l in q["lines"] if l["room"] == "889")
    assert ln["status"] == "typical" and ln["quantity"] == pytest.approx(130) and "typical office" in ln["note"]
    assert any("typical room size" in u for u in q["uncertain"])
    # a sheet with two different printed scales is never scaled automatically
    assert not db.q("SELECT 1 FROM calibrations c JOIN pages p ON p.id=c.page_id WHERE p.project_id=? AND c.name='Auto (printed scale)' "
                    "AND p.stated_scales LIKE '%1/4%'", (pid,))
    client.delete(f"/api/scope/{si['id']}")
