import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from test_private import asked, c  # noqa: F401

from private import business as biz
from private import files, main, store

ROOT = files.ROOT


@pytest.fixture()
def co(c):  # noqa: F811
    i = c.post("/api/companies", json={"name": "Test: Firm OÜ", "reg": "123", "email": "a@b.ee"}).json()["id"]
    c.post(f"/api/company/{i}/client", json={"name": "Õun AS", "address": "Pikk 1", "reg": "77"})
    yield i
    c.post("/api/trash", json={"path": biz.folder(i)})


def inv(c, i, **k):  # noqa: F811
    client = next(x for x in c.get("/api/companies").json()["companies"] if x["id"] == i)["clients"][0]["id"]
    return {"key": "k" * 16, "client": client, "date": "2026-09-12", "lines": [
        {"heading": True, "text": "Consulting", "note": "igakuine"},
        {"text": "Work", "qty": "0,5", "unit": "h", "price": "50"}, {"text": "Cables", "qty": "3", "price": "19,99", "link": "https://x.ee/a"}], **k}


def test_login_is_needed(c):  # noqa: F811
    t = TestClient(main.app, base_url="http://localhost:8081")
    for p in ("/api/me", "/api/companies", "/api/company/abcdefabcdef/invoices", "/api/company/abcdefabcdef/logo"):
        assert t.get(p).status_code == 401
    assert t.post("/api/company/abcdefabcdef/clients/read?name=a.csv", content=b"x").status_code == 401


def test_frame_only_for_chat(c):  # noqa: F811
    assert "frame-ancestors 'none'" in c.get("/").headers["content-security-policy"]
    p = c.get("/embed").headers["content-security-policy"]
    assert "frame-ancestors http://localhost:8080 http://127.0.0.1:8080" in p


def test_personal(c):  # noqa: F811
    d = {"name": "Kim", "email": "k@x.ee", "tone": "own", "tone_own": "calm", "interests": [{"name": "Hiking", "keywords": ["maps", ""]}, {"name": ""}]}
    assert c.post("/api/me", json=d).status_code == 200
    m = c.get("/api/me").json()
    assert m["interests"] == [{"name": "Hiking", "keywords": ["maps"]}] and biz.tone() == "calm"
    t = (ROOT / "me/Personal profile.md").read_text(encoding="utf-8")
    assert "Kim" in t and "Hiking: maps" in t
    (ROOT / "me/Personal profile.md").unlink()
    (ROOT / "me/.settings.json").unlink()


def test_cv(c):  # noqa: F811
    long = "\n".join(f"- Point {n} with several words, so that the list is long enough to need a new page" for n in range(40))
    d = {"name": "Kim Õun", "email": "k@x.ee", "address": "Pikk 1", "headline": "Maker", "about": "I make things.", "tone": "formal",
         "interests": [{"name": "Hiking", "keywords": ["maps"]}],
         "education": [{"school": "Old School", "start": "2001", "end": "2005"}, {"school": "Uni", "degree": "BSc Бакалавр", "start": "9.2010", "end": "2013-06"}, {}],
         "experience": [{"kind": "job", "title": "First job", "org": "A", "start": "2014", "end": "2016", "text": long},
                        {"kind": "job", "title": "Now job " + "very " * 25 + "long", "org": "B", "start": "01/2020", "now": True},
                        {"kind": "project", "title": "W" * 140, "link": "https://x.ee/" + "a" * 200}],
         "skills": [{"name": "Python", "detail": "10 years"}, {"name": "Welding"}]}
    assert c.post("/api/me", json=d).status_code == 200
    m = c.get("/api/me").json()
    assert len(m["education"]) == 2 and m["education"][1]["start"] == "09.2010" and m["education"][1]["end"] == "06.2013"
    assert c.post("/api/me", json={"name": "Kim Õun", "phone": "55"}).status_code == 200  # an older page keeps the rest
    assert c.get("/api/me").json()["skills"] == m["skills"]
    note = (ROOT / "me/Personal profile.md").read_text(encoding="utf-8")
    assert "## Skills" in note and "First job" in note
    r = c.post("/api/me/cv", json={"lang": "en", "address": False, "interests": True}).json()
    pdf = PdfReader(ROOT / r["path"])
    t = "\n".join(p.extract_text() for p in pdf.pages)
    assert r["path"].startswith("me/CV/CV Kim Õun") and len(pdf.pages) > 1 and "Kim Õun" in pdf.metadata.title
    spots = [t.index(x) for x in ("Kim Õun", "Profile", "Work experience", "Now job", "01.2020 – present", "First job", "Projects", "Education", "BSc Бакалавр",
                                  "Old School", "Skills", "Python: 10 years", "Welding", "Interests", "Hiking: maps")]
    assert spots == sorted(spots) and "Pikk 1" not in t and "formal" not in t.lower()
    t = PdfReader(ROOT / c.post("/api/me/cv", json={"lang": "et"}).json()["path"]).pages[0].extract_text()
    assert "Töökogemus" in t and "Pikk 1" in t
    for bad in ({"education": [{"degree": "", "start": "2001"}]}, {"experience": [{"title": "x", "start": "13.2001"}]}, {"skills": [{"detail": "x"}]},
                {"experience": [{"title": "x", "start": "2010", "end": "2009"}]}, {"experience": [{"title": "x", "end": "2010", "now": True}]}):
        assert c.post("/api/me", json=bad).status_code == 400
    assert c.get("/api/me").json()["experience"] == m["experience"]
    assert c.post("/api/me/cv", json={"lang": "xx"}).status_code == 422
    assert TestClient(main.app, base_url="http://localhost:8081").post("/api/me/cv", json={}).status_code == 401
    for p in (ROOT / "me/CV").iterdir():
        p.unlink()
    (ROOT / "me/CV").rmdir()
    (ROOT / "me/Personal profile.md").unlink()
    (ROOT / "me/.settings.json").unlink()
    assert c.post("/api/me/cv", json={}).status_code == 400


def test_company_folders_and_rules(c, co):  # noqa: F811
    d = ROOT / biz.folder(co)
    assert d.name == "Test Firm OÜ" and d.parent == ROOT / "business"
    assert {"Documents", "Invoices sent", "Invoices received", "Portfolio"} <= {p.name for p in d.iterdir()}
    assert c.post("/api/companies", json={"name": "test: firm OÜ"}).status_code == 400
    assert c.post("/api/companies", json={"name": " "}).status_code == 400
    me = c.get("/api/companies").json()["companies"][0]
    r = c.post(f"/api/company/{co}", json={"rev": me["rev"], "name": "Test: Firm OÜ", "services": [
        {"name": "Design", "price": "1 200,5", "unit": "h", "description": "Nice"}]})
    assert r.status_code == 200
    t = (d / "Company profile.md").read_text(encoding="utf-8")
    assert "1200.50 EUR per h" in t and "Registration number: 123" in t  # fields left out stay
    assert c.post(f"/api/company/{co}", json={"rev": me["rev"], "name": "X"}).status_code == 400  # old tab
    assert not [x for x in c.get("/api/list", params={"path": biz.folder(co)}).json() if x["name"].startswith(".")]
    for bad in ("../../x", "zzz"):
        assert c.get(f"/api/company/{bad}/invoices").status_code in (400, 404)


def test_companies_stay_apart_in_ask(c, co):  # noqa: F811
    other = c.post("/api/companies", json={"name": "Other Firm"}).json()["id"]
    for i, t in ((co, "The walrus budget is 10."), (other, "The walrus budget is 99.")):
        (ROOT / biz.folder(i) / "Documents/w.md").write_text(t)
    store.scan()
    end = asked(c, "walrus budget", "company:" + co)[2]
    assert end["sources"] and all(s["path"].startswith(biz.folder(co) + "/") for s in end["sources"])
    assert "gone" in asked(c, "walrus", "company:000000000000")[2]["error"]
    c.post("/api/trash", json={"path": biz.folder(other)})


def test_math_and_pdf(c, co):  # noqa: F811
    r = c.post(f"/api/company/{co}/invoice/check", json=inv(c, co, discount="10")).json()
    assert (r["subtotal"], r["net"], r["vat"], r["total"]) == ("84.97", "76.47", "0.00", "76.47")
    r = c.post(f"/api/company/{co}/invoice", json=inv(c, co)).json()
    assert r["number"] == "20260910001" and r["path"].endswith("Invoices sent/2026/Arve 20260910001 Õun AS.pdf")
    t = " ".join(p.extract_text() for p in PdfReader(ROOT / r["path"]).pages).replace("\xa0", " ")
    for want in ("20260910001", "Õun AS", "84,97€", "0,5", "50,00€/h", "12.09.2026", "KOKKU"):
        assert want in t
    assert "MUSTAND" not in t
    assert "20260910001" in (ROOT / biz.folder(co) / "Invoices.md").read_text(encoding="utf-8")


def test_numbers(c, co):  # noqa: F811
    u = f"/api/company/{co}/invoice"
    a = c.post(u, json=inv(c, co)).json()
    assert c.post(u, json=inv(c, co)).json() == a  # a double click makes one invoice
    (ROOT / a["path"]).unlink()
    assert c.post(u, json=inv(c, co)).json() == a and (ROOT / a["path"]).exists()
    assert c.post(u, json=inv(c, co, key="b" * 16)).json()["number"] == "20260910002"
    assert c.post(u, json=inv(c, co, key="c" * 16, date="2026-10-01")).json()["number"] == "20261010001"
    # an older invoice kept as a file counts too
    (ROOT / biz.folder(co) / "Documents/Koondarve nr. 20260910007 X.pdf").write_bytes(b"x")
    assert c.post(u + "/check", json=inv(c, co)).json()["number"] == "20260910008"
    rev = c.get("/api/companies").json()["companies"][0]["rev"]
    assert c.post(f"/api/company/{co}", json={"rev": rev, "last_number": "20260910020", "name": "Test: Firm OÜ"}).status_code == 200
    assert c.post(u + "/check", json=inv(c, co)).json()["number"] == "20260910021"
    assert c.post(f"/api/company/{co}", json={"rev": rev + 1, "last_number": "20261310020", "name": "T"}).status_code == 400


def test_preview_uses_no_number(c, co):  # noqa: F811
    u = f"/api/company/{co}/invoice"
    r = c.post(u + "/preview", json=inv(c, co))
    assert r.content[:4] == b"%PDF" and "MUSTAND" in PdfReader(io.BytesIO(r.content)).pages[0].extract_text()
    assert c.get(u + "s").json()["invoices"] == []


@pytest.mark.parametrize("change", [
    {"client": "x"}, {"date": "12/10/2026"}, {"date": "1999-01-01"}, {"lines": []}, {"discount": "101"}, {"due": "2026-01-01"}, {"key": ""},
    {"lines": [{"text": "a", "qty": "1,2,3", "price": "1"}]}, {"lines": [{"text": "a", "qty": "-1", "price": "1"}]},
    {"lines": [{"text": "a", "qty": "1", "price": "10,800"}]}, {"lines": [{"text": "", "qty": "1", "price": "1"}]},
    {"lines": [{"text": "a", "qty": "1", "price": "1", "link": "javascript:alert(1)"}]}, {"lines": [{"heading": True, "text": "only"}]}])
def test_bad_invoices(c, co, change):  # noqa: F811
    assert c.post(f"/api/company/{co}/invoice", json=inv(c, co, **change)).status_code == 400
    assert c.get(f"/api/company/{co}/invoices").json()["invoices"] == []


def test_vat_rules(c, co):  # noqa: F811
    u = f"/api/company/{co}/invoice"
    assert c.post(u + "/check", json=inv(c, co, vat="24")).json()["vat"] == "0.00"  # not registered: never any VAT
    big = inv(c, co, lines=[{"text": "a", "qty": "1", "price": "40000,01"}])
    r = c.post(u, json=big)
    assert r.status_code == 409 and "VAT" in r.json()["detail"]
    assert c.post(u, json={**big, "agree": True}).status_code == 200
    assert c.get(u + "s").json()["invoices"][0]["total"] == "40000.01"
    rev = c.get("/api/companies").json()["companies"][0]["rev"]
    c.post(f"/api/company/{co}", json={"rev": rev, "name": "Test: Firm OÜ", "vat_registered": True, "vat_rate": "24", "vat_nr": "EE1"})
    r = c.post(u + "/check", json=inv(c, co)).json()
    assert (r["vat"], r["total"]) == ("20.39", "105.36")


def test_cancelled_do_not_count(c, co):  # noqa: F811
    u = f"/api/company/{co}/invoice"
    from datetime import date
    n = c.post(u, json=inv(c, co, date=date.today().isoformat())).json()["number"]
    assert c.get(u + "s").json()["year_total"] == "84.97"
    c.post(u + "/cancel", json={"number": n, "on": True})
    assert c.get(u + "s").json()["year_total"] == "0.00"
    assert c.post(u + "/check", json=inv(c, co, date=date.today().isoformat())).json()["number"] > n


def test_broken_list_stops_everything(c, co):  # noqa: F811
    (ROOT / biz.folder(co) / ".invoices.json").write_text("{broken")
    assert c.post(f"/api/company/{co}/invoice", json=inv(c, co)).status_code == 400
    (ROOT / biz.folder(co) / ".invoices.json").unlink()


def test_long_invoice_keeps_the_end_together(c, co):  # noqa: F811
    for n in (19, 20, 21, 22, 23, 24, 60):
        r = c.post(f"/api/company/{co}/invoice/preview", json=inv(c, co, lines=[{"text": f"Line {x}", "qty": "1", "price": "1"} for x in range(n)]))
        pages = [p.extract_text() for p in PdfReader(io.BytesIO(r.content)).pages]
        assert all(("KOKKU" in p) == ("Selgitus" in p) == ("Allkiri" in p) for p in pages) and sum("KOKKU" in p for p in pages) == 1


def test_import_clients(c, co):  # noqa: F811
    def cell(ref, v):
        return f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>'
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    head = "".join(cell(f"{a}1", v) for a, v in zip("ABCDEFG", ("Klient", "Ettevõte", "Aadress", "Reg nr.", "VAT", "EMAIL", "Tel")))
    row = cell("A2", " Uus OÜ") + cell("B2", " Uus OÜ") + cell("C2", "Tee 1") + '<c r="D2"><v>1.0113432E7</v></c>' + cell("E2", "EE1,") + '<c r="G2"><v>3.725544111E9</v></c>'
    old = cell("A3", "õun as") + cell("B3", "õun as") + cell("C3", "x")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData><row>{cell('A1', 'Teenus')}</row></sheetData></worksheet>")
        z.writestr("xl/worksheets/sheet2.xml", f"<worksheet {ns}><sheetData><row>{head}</row><row>{row}</row><row>{old}</row></sheetData></worksheet>")
    u = f"/api/company/{co}/clients/"
    got = c.post(u + "read?name=a.xlsx", content=b.getvalue()).json()
    assert got[0] == {"name": "Uus OÜ", "contact": "", "address": "Tee 1", "reg": "10113432", "vat": "EE1", "email": "", "phone": "3725544111"}
    assert c.post(u + "add", json={"clients": got}).json() == {"added": 1}
    assert c.post(u + "add", json={"clients": got}).json() == {"added": 0}
    assert c.post(u + "read?name=a.csv", content="Client;Address\nCsv Ltd;Road 2\n".encode()).json()[0]["name"] == "Csv Ltd"
    assert c.post(u + "read?name=a.xlsx", content=b"junk").status_code == 400


def test_logo(c, co):  # noqa: F811
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (3000, 400), "blue").save(b, "PNG")
    u = f"/api/company/{co}/logo"
    assert c.post(u, content=b.getvalue()).status_code == 200 and c.get(u).content[:4] == b"\x89PNG"
    assert c.post(u, content=b"<svg/>").status_code == 400
    assert c.post(u, content=b"\x89PNG\r\n\x1a\nbroken").status_code == 400
    assert c.post(f"/api/company/{co}/invoice/preview", json=inv(c, co)).content[:4] == b"%PDF"


def test_portfolio(c, co):  # noqa: F811
    d = {"title": "Cafe: site", "client": "Luna", "did": "Built it", "public": True, "pictures": [{"name": "a.png", "about": "front"}]}
    r = c.post("/api/portfolio", json=d).json()
    t = (ROOT / r["path"]).read_text(encoding="utf-8")
    assert r["dir"] == "portfolio/Cafe site" and "# Cafe: site" in t and "## What I did\n\nBuilt it" in t and "[[a.png]]: front" in t
    assert c.post("/api/portfolio", json=d).json()["dir"] == "portfolio/Cafe site (2)"
    assert c.post("/api/portfolio", json={**d, "company": co}).json()["dir"].startswith(biz.folder(co) + "/Portfolio/")
    assert c.post("/api/portfolio", json={"title": "x", "pictures": [{"name": "../x"}]}).status_code == 400
    for n in ("", " (2)"):
        c.post("/api/trash", json={"path": "portfolio/Cafe site" + n})


def test_hidden_details_are_not_reachable(c, co):  # noqa: F811
    p = biz.folder(co) + "/.company.json"
    assert c.get("/api/raw", params={"path": p}).status_code == 400
    assert json.loads((ROOT / p).read_text(encoding="utf-8"))["id"] == co
    assert not [x for x, _ in files.walk() if "/." in x]


def test_counts_are_exact(c, co, monkeypatch):  # noqa: F811
    from private import ask
    c.post(f"/api/company/{co}/clients/add", json={"clients": [{"name": f"Klient {n}", "address": "Pikk tee 5, Tartu " * 5} for n in range(31)]})
    store.scan()
    monkeypatch.setattr(ask, "models", None)  # simple counts need no model
    for q in ("How many clients do we have?", "how many clients does Test: Firm O\u00dc have", "What is the total number of my customers?", "Count all clients"):
        _, text, end = asked(c, q)
        assert "32 clients" in text and end["sources"][0]["path"].endswith("Clients.md"), q
    for q in ("List all our clients", "Who are my clients?"):
        assert asked(c, q, "business")[1].count("\n- ") == 32, q
    _, text, _ = asked(c, "List them all", "business", [{"q": "How many clients do we have?", "a": "32"}])
    assert text.count("\n- ") == 32
    assert "32 clients" in asked(c, "How many clients do we have?", f"company:{co}")[1]
    assert "1 company" in asked(c, "How many companies do I have?", "business")[1]
    monkeypatch.undo()
    from private import facts
    found, plain = facts.find("Which clients are in Tartu?", "", "both")
    assert found and not plain  # something else is asked, so the model answers, with the exact list
    assert "has 32 clients" in facts.sources(found)[0]["text"]
    assert facts.find("How many clients do we have?", "", "personal") == ([], False)
    assert facts.find("When does the rent end?", "How many clients do we have?", "both") == ([], False)


def test_kept_answers(c):  # noqa: F811
    k = "a" * 32
    d = {"key": k, "q": "q", "scope": "both", "text": "secret", "sources": [{"n": 1, "path": "me/a.md", "time": 1, "old": False, "used": True, "text": "x"}]}
    t = TestClient(main.app, base_url="http://localhost:8081")
    assert t.post("/api/kept", json=d).status_code == 401 and t.get("/api/kept/" + k).status_code == 401
    assert t.post("/api/kept/forget", json={"keys": [k]}).status_code == 401
    assert c.post("/api/kept", json={**d, "key": "../x"}).status_code == 422
    assert c.post("/api/kept", json=d).status_code == 200 and c.get("/api/kept/" + k).json()["text"] == "secret"
    assert c.post("/api/kept/forget", json={"keys": ["../" + k]}).status_code == 422
    assert c.post("/api/kept/forget", json={"keys": [k]}).status_code == 200 and c.get("/api/kept/" + k).status_code == 404


# ---------- changes asked for in Ask (actions.py)

def said(c, question, draft="", embed=False):
    r = c.post("/api/ask", json={"question": question, "scope": "both", "draft": draft, "embed": embed})
    assert r.status_code == 200
    rows = [json.loads(x) for x in r.text.splitlines()]
    assert "error" not in rows[-1], rows
    return "".join(x.get("text", "") for x in rows), rows[-1]


@pytest.fixture()
def model(monkeypatch):
    """The model's part is only to fill in fields, so the tests give the fields."""
    from private import actions, ask
    fills = []

    async def fill(m, d, q):
        return fills.pop(0) if fills else {}

    async def name(tool="ask"):
        return "test"
    monkeypatch.setattr(actions, "_fill", fill)
    monkeypatch.setattr(ask, "_model", name)
    return fills


def test_ask_adds_a_client_only_after_the_click(c, co, model):
    model.append({"company": "test firm", "name": "Mets OÜ", "email": "m@mets.ee"})
    text, end = said(c, "Add client Mets OÜ to Test Firm, email m@mets.ee")
    assert end["state"] == "ready" and "Firm" in end["card"]["title"] and ["Email", "m@mets.ee"] in end["card"]["rows"]
    names = lambda: [x["name"] for x in next(f for f in c.get("/api/companies").json()["companies"] if f["id"] == co)["clients"]]  # noqa: E731
    assert "Mets OÜ" not in names()
    _, again = said(c, "yes", end["draft"], embed=True)  # a typed yes from the chat page's frame saves nothing
    assert again["state"] == "ready" and "Mets OÜ" not in names()
    assert again["draft"] == end["draft"]  # nothing changed, so the card stays good
    r = c.post(f"/api/action/{again['draft']}/do", json={})
    assert r.status_code == 200 and "Mets OÜ" in names()
    assert c.post(f"/api/action/{again['draft']}/do", json={}).status_code == 400  # never twice


def test_ask_makes_an_invoice_and_asks_for_what_is_missing(c, co, model):
    model.append({"client": "Õun", "lines": [{"text": "Design", "qty": "3", "unit": "h"}]})
    text, end = said(c, "Make an invoice for Õun AS: 3 hours of design")
    assert end["state"] == "asking" and "price of 'Design'" in text
    model.append({"client": "Õun", "lines": [{"text": "Design", "qty": "3", "unit": "h", "price": "40 EUR"}]})
    first = end["draft"]
    text, end = said(c, "40 euros an hour", first)
    assert c.post(f"/api/action/{first}/do", json={}).status_code == 400  # an older card cannot save the newer version
    assert end["state"] == "ready" and end["card"]["preview"] and ["Total", "120.00 €"] in end["card"]["rows"]
    pdf = c.post(f"/api/action/{end['draft']}/preview", json={})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert c.get(f"/api/company/{co}/invoices").json()["invoices"] == []
    r = c.post(f"/api/action/{end['draft']}/do", json={}).json()
    assert (ROOT / r["path"]).is_file()
    assert c.get(f"/api/company/{co}/invoices").json()["invoices"][0]["total"] == "120.00"


def test_ask_needs_a_known_client(c, co, model):
    model.append({"client": "Nobody Ltd", "lines": [{"text": "Design", "qty": "1", "price": "10"}]})
    text, end = said(c, "Make an invoice for Nobody Ltd, design 10 €")
    assert end["state"] == "asking" and "not a client" in text


def test_ask_changes_an_invoice_and_keeps_its_number(c, co, model):
    made = c.post(f"/api/company/{co}/invoice", json=inv(c, co)).json()
    old = c.get(f"/api/company/{co}/invoices").json()["invoices"][0]
    lines = [{**x, "price": "99"} if not x.get("heading") else x for x in old["lines"]]
    model.append({"lines": lines})
    text, end = said(c, "Change the last invoice: every price is 99")
    assert end["state"] == "ready" and made["number"] in end["card"]["title"]
    r = c.post(f"/api/action/{end['draft']}/do", json={}).json()
    now = c.get(f"/api/company/{co}/invoices").json()["invoices"]
    assert len(now) == 1 and now[0]["number"] == made["number"] and now[0]["total"] != old["total"]
    assert (ROOT / r["path"]).is_file() and list((ROOT / r["path"]).parent.glob("Replaced/*.pdf"))


def test_ask_adds_a_portfolio_entry_with_blanks(c, model):
    model.append({"title": "Bakery website", "role": "Designer"})
    text, end = said(c, "Add a portfolio entry: Bakery website, I was the designer")
    assert end["state"] == "asking" and "tell me: client" in text.lower()
    model.append({"skip": True})
    text, end = said(c, "I don't have the rest", end["draft"])
    assert end["state"] == "ready" and ["Client", "not provided"] in end["card"]["rows"]
    r = c.post(f"/api/action/{end['draft']}/do", json={}).json()
    note = (ROOT / r["path"]).read_text(encoding="utf-8")
    assert "Bakery website" in note and "My role: Designer" in note and "Client: not provided" in note
    __import__("shutil").rmtree((ROOT / r["path"]).parent)
    store.scan()


def test_ask_cancel_and_plain_questions(c, co, model):
    model.append({"title": "X"})
    _, end = said(c, "add a portfolio entry")
    text, end = said(c, "cancel", end["draft"])
    assert end["state"] == "done" and "Nothing was saved" in text
    from private import actions
    assert actions.kind_of("How many invoices did I make in May?") is None
    assert actions.kind_of("Muuda arvet 20261210001") == "change"


def test_auto_sends_changes_to_my_space():
    from app.router import changes_space
    assert changes_space("Make an invoice for Õun AS") and changes_space("Lisa klient Mets OÜ") and changes_space("add a portfolio entry")
    assert not changes_space("What did I invoice Õun AS?") and not changes_space("weather tomorrow")
