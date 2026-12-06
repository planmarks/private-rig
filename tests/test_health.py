from datetime import date, timedelta

import pytest
from test_business import model, said  # noqa: F401
from test_private import c  # noqa: F401

from private import files
from private import health as hl

TODAY = date.today().isoformat()


def ago(n):
    return (date.today() - timedelta(days=n)).isoformat()


@pytest.fixture()
def empty(c):  # noqa: F811
    def clear():
        (files.ROOT / "me" / hl.FILE).unlink(missing_ok=True)
    clear()
    yield
    clear()


@pytest.fixture()
def brain(monkeypatch):
    """What the model answers, and what it was shown."""
    seen = []

    async def ask(model, guide, text, schema, image=None, limit=1500):
        seen.append({"text": text, "image": image, "schema": schema})
        return seen_answers.pop(0)

    async def eyes(instead="", tool="food"):
        return "eyes:4b"

    async def name(tool="ask"):
        return "test"
    seen_answers = []
    monkeypatch.setattr(hl, "_ask", ask)
    monkeypatch.setattr(hl, "seeing_model", eyes)
    import private.ask
    monkeypatch.setattr(private.ask, "_model", name)
    return seen, seen_answers


def test_markers_are_found_by_report_names():
    assert hl.marker_by_name("ALAT")["key"] == "alt"
    assert hl.marker_by_name("Alanine Transaminase (ALT)")["key"] == "alt"
    assert hl.marker_by_name("25-OH Vitamin D")["key"] == "vitd"
    assert hl.marker_by_name("Creatinine")["key"] == "creatinine" and hl.marker_by_name("Creatine")["key"] == "creatine"
    assert hl.marker_by_name("HDL-kolesterool")["key"] == "hdl" and hl.marker_by_name("Banana") is None
    assert hl.to_unit(hl.MARKER["vitd"], 20, "ng/mL") == pytest.approx(49.92)
    assert hl.to_unit(hl.MARKER["neut"], 3.1, "10^9/L") is None  # a count is not a percentage
    assert len(hl.MARKER) == 30 and len(hl.METRIC) == 6


def test_food_day_and_goals(c, empty):  # noqa: F811
    c.post("/api/health/meal", json={"meal": "breakfast", "time": "8", "items": [
        {"name": "Eggs", "amount": "2", "kcal": 140, "protein": 12, "fat": "10"}, {"name": "Toast", "kcal": "80,5", "carbs": 15}]})
    c.post("/api/health/meal", json={"meal": "lunch", "date": ago(1), "text": "Soup"})
    c.post("/api/health/goals", json={"kcal": 2200, "protein": "120"})
    d = c.get("/api/health/food").json()
    assert d["totals"]["kcal"] == 220.5 and d["totals"]["protein"] == 12 and d["totals"]["fibre"] == ""
    assert d["meals"][0]["time"] == "08:00" and d["goals"]["kcal"] == 2200 and len(d["days"]) == 14
    assert c.post("/api/health/meal", json={"items": [{"name": "Bad", "kcal": -5}]}).status_code == 400
    note = (files.ROOT / "me" / "Food diary.md").read_text(encoding="utf-8")
    assert "220 kcal" in note and "Eggs (2) 140 kcal" in note


def test_food_estimate_uses_its_own_model(c, empty, brain, monkeypatch):  # noqa: F811
    import private.ask
    seen, answers = brain
    asked = []

    async def name(tool="ask"):
        asked.append(tool)
        return "test"
    monkeypatch.setattr(private.ask, "_model", name)
    answers.append({"items": [{"name": "Rice", "kcal": 260}]})
    assert c.post("/api/health/meal/estimate", json={"text": "rice"}).status_code == 200
    assert asked == ["food"]


def test_meal_photo_is_read_by_a_seeing_model(c, empty, brain):  # noqa: F811
    seen, answers = brain
    r = c.post("/api/health/upload?kind=meal&name=lunch.jpg", content=b"\xff\xd8\xff fake jpeg", headers={"content-type": "image/jpeg"}).json()
    assert r["path"].startswith("me/Health/Meals/") and r["path"].endswith("lunch.jpg")
    assert c.post("/api/health/upload?kind=meal&name=x.exe", content=b"x").status_code == 400
    answers.append({"items": [{"name": "Rice", "amount": "200 g", "kcal": 260, "protein": 5, "carbs": 57, "fat": 0.6, "fibre": 0.8,
                               "sugar": 0.1, "salt": -1}]})
    got = c.post("/api/health/meal/estimate", json={"text": "rice", "photo": r["path"]}).json()
    assert got["items"][0]["salt"] == 0 and got["totals"]["kcal"] == 260
    assert seen[0]["image"] and "rice" in seen[0]["text"]
    assert c.post("/api/health/meal/estimate", json={"photo": "me/Contacts.md"}).status_code == 400  # only Health files


def test_labs_with_ranges(c, empty):  # noqa: F811
    c.post("/api/health/lab", json={"date": ago(200), "marker": "vitd", "value": "48", "unit": "nmol/L"})
    c.post("/api/health/lab", json={"date": ago(10), "marker": "Vitamin D", "value": "30", "unit": "ng/mL"})
    c.post("/api/health/lab", json={"date": ago(10), "marker": "ldl", "value": "2.9", "high": "2.6"})  # the report's own range
    assert c.post("/api/health/lab", json={"marker": "banana", "value": 1}).status_code == 400
    view = {m["key"]: m for m in c.get("/api/health/labs").json()}
    vd = view["vitd"]
    assert [r["status"] for r in vd["results"]] == ["low", "low"] and vd["results"][1]["norm"] == pytest.approx(74.88)
    assert vd["latest"]["value"] == 30 and view["ldl"]["latest"]["status"] == "high"
    items, _ = hl.describe("labs")
    assert any(i.startswith("Vitamin D: 30 ng/mL") and "before: 48 nmol/L" in i for i in items), items


def test_lab_report_is_read_and_checked(c, empty, brain):  # noqa: F811
    seen, answers = brain
    r = c.post("/api/health/upload?kind=lab&name=report.png", content=b"\x89PNG fake", headers={"content-type": "image/png"}).json()
    answers.append({"date": "2026-11-02", "lab": "Synlab", "results": [
        {"name": "ALAT", "value": "35", "unit": "U/L", "low": "", "high": "41"},
        {"name": "25-OH Vitamin D", "value": "62,5", "unit": "nmol/L", "low": "75", "high": "250"},
        {"name": "Potassium", "value": "4.1", "unit": "mmol/L", "low": "3.5", "high": "5.1"},
        {"name": "Ferritin", "value": "high", "unit": "", "low": "", "high": ""}]})
    got = c.post("/api/health/labs/read", json={"path": r["path"]}).json()
    assert [(x["marker"], x["value"]) for x in got["results"]] == [("alt", 35), ("vitd", 62.5)] and got["other"] == ["Potassium"]
    assert got["date"] == "2026-11-02" and got["lab"] == "Synlab" and seen[0]["image"]
    rows = [{**x, "date": got["date"], "lab": got["lab"], "source": got["source"]} for x in got["results"]]
    assert c.post("/api/health/labs", json={"results": rows}).json() == {"saved": 2}
    assert c.post("/api/health/labs", json={"results": rows}).json() == {"saved": 2}  # the same report twice is not doubled
    assert len(hl.data()["labs"]) == 2
    vd = next(m for m in c.get("/api/health/labs").json() if m["key"] == "vitd")
    assert vd["latest"]["status"] == "low" and vd["latest"]["source"] == r["path"]


def test_body_metrics(c, empty):  # noqa: F811
    for n, v in ((40, 84), (20, 83.2), (0, 82)):
        c.post("/api/health/metric", json={"date": ago(n), "key": "weight", "value": v})
    c.post("/api/health/metric", json={"key": "hrv", "value": "62"})
    assert c.post("/api/health/metric", json={"key": "body_fat", "value": 120}).status_code == 400
    view = {m["key"]: m for m in c.get("/api/health/metrics").json()}
    w = view["weight"]
    assert w["latest"]["value"] == 82 and w["before"]["value"] == 84 and len(w["points"]) == 3
    assert hl.metric_line(w).startswith("Weight: 82 kg") and "-2.0 kg" in hl.metric_line(w)
    assert view["vo2max"]["latest"] is None


def test_records(c, empty):  # noqa: F811
    f = c.post("/api/health/upload?kind=record&name=letter.pdf", content=b"%PDF-1.4 x").json()["path"]
    r = c.post("/api/health/record", json={"title": "Family doctor", "kind": "Visit", "text": "Blood test ordered", "files": [f]}).json()
    assert r["kind"] == "visit" and r["files"] == [f]
    assert c.get("/api/health/records").json()[0]["title"] == "Family doctor"
    assert "Blood test ordered" in (files.ROOT / "me" / "Medical records.md").read_text(encoding="utf-8")
    assert c.post("/api/health/record", json={"title": "x", "files": ["me/Contacts.md"]}).status_code == 400


def test_ask_logs_a_meal_after_the_click(c, empty, model):  # noqa: F811
    model.append({"meal": "breakfast", "items": [{"name": "Boiled eggs", "amount": "2", "kcal": 155, "protein": 12.6, "carbs": 1.1, "fat": 10.6},
                                                 {"name": "Rye bread", "amount": "1 slice", "kcal": 80, "protein": 2.5, "carbs": 15, "fat": 1}]})
    text, end = said(c, "I had two eggs and a slice of rye bread for breakfast")
    assert end["state"] == "ready", text
    assert end["card"]["title"] == "Log breakfast, today" and dict(end["card"]["rows"])["Together"].startswith("235 kcal")
    assert hl.data()["meals"] == []
    c.post(f"/api/action/{end['draft']}/do", json={})
    [m] = hl.data()["meals"]
    assert m["meal"] == "breakfast" and m["estimated"] and len(m["items"]) == 2


def test_ask_saves_measurements_and_lab_results(c, empty, model):  # noqa: F811
    model.append({"entries": [{"metric": "weight", "value": "81.5"}, {"metric": "resting heart rate", "value": "52"}]})
    _, end = said(c, "I weigh 81.5 kg and my resting heart rate is 52")
    assert dict(end["card"]["rows"]) == {"Weight": "81.5 kg", "RHR Baseline": "52 bpm"}
    c.post(f"/api/action/{end['draft']}/do", json={})
    assert sorted(r["key"] for r in hl.data()["metrics"]) == ["rhr", "weight"]
    model.append({"date": ago(3), "results": [{"test": "Ferritin", "value": "45"}, {"test": "Potassium", "value": "4"}]})
    _, end = said(c, "My ferritin was 45 on Monday")
    assert dict(end["card"]["rows"])["Ferritin"] == "45 µg/L" and not end["card"]["note"]
    c.post(f"/api/action/{end['draft']}/do", json={})
    assert [(r["marker"], r["date"]) for r in hl.data()["labs"]] == [("ferritin", ago(3))]
    model.append({"results": [{"test": "Potassium", "value": "4"}]})
    text, end = said(c, "My cholesterol result was 4")
    assert end["state"] != "ready"


def test_ask_answers_from_exact_numbers(c, empty):  # noqa: F811
    hl.save_metric({"key": "weight", "value": 80})
    hl.save_lab({"marker": "vitd", "value": 50})
    text, _ = said(c, "List my body measurements")
    assert "Weight: 80 kg" in text, text
    text, _ = said(c, "Show my lab results")
    assert "Vitamin D: 50 nmol/L" in text and "low" in text, text
