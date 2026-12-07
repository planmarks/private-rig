import time
import zipfile

import pytest
from docx_maker import make, p, r
from test_private import c  # noqa: F401

from private import documents as dc
from private import files, word

SDT = ('<w:sdt><w:sdtPr><w:alias w:val="Project title"/><w:showingPlcHdr/></w:sdtPr><w:sdtContent><w:p><w:r><w:rPr>'
       '<w:rStyle w:val="PlaceholderText"/></w:rPr><w:t>Click here</w:t></w:r></w:p></w:sdtContent></w:sdt>')


@pytest.fixture()
def folder(c):  # noqa: F811
    d = files.ROOT / "documents" / "doc-tests"
    d.mkdir(parents=True, exist_ok=True)
    yield d
    for f in d.iterdir():
        f.unlink()
    d.rmdir()
    dc.STATE.unlink(missing_ok=True)


@pytest.fixture()
def brain(monkeypatch):
    """What the model answers, and what it was shown."""
    seen, answers = [], []

    async def ask(model, guide, text, schema, limit):
        seen.append({"guide": guide, "text": text, "schema": schema})
        return answers.pop(0) if answers else {}

    async def name(tool="ask"):
        assert tool == "docs"
        return "test:4b"
    import private.ask
    monkeypatch.setattr(dc, "_ask", ask)
    monkeypatch.setattr(private.ask, "_model", name)
    return seen, answers


def wait(c):  # noqa: F811
    for _ in range(200):
        j = c.get("/api/docs/job").json()
        if j["done"]:
            return j
        time.sleep(0.05)
    raise AssertionError("the job did not end")


def test_word_fields_are_found_filled_and_checked(tmp_path):
    f = make(tmp_path / "t.docx", p(r("Dear "), r("{{Cli", True), r("ent name}}"), r(", thank you.")) + p(r("{{summary | 2 sentences}}"))
             + SDT + p(r("Again {{client_name}}.")), header=p(r("Date: {{date}}")))
    d = word.Docx(f)
    got = {x["key"]: x for x in d.fields()}
    assert list(got) == ["client_name", "summary", "date", "project_title"]
    assert got["client_name"]["count"] == 2 and got["summary"]["instruction"] == "2 sentences" and got["project_title"]["kind"] == "control"
    assert "[Client name], thank you" in got["client_name"]["context"]
    d.fill({"client_name": "Mets OÜ", "summary": "First line\nSecond line", "project_title": "New roof"})
    assert d.leftovers() == ["{{date}}"]
    out = tmp_path / "o.docx"
    with open(out, "wb") as fh:
        d.save(fh)
    e = word.Docx(out)
    assert [t for _, t in e.outline()] == ["Dear Mets OÜ, thank you.", "First line\nSecond line", "New roof", "Again Mets OÜ."]
    xml = zipfile.ZipFile(out).read("word/document.xml").decode()
    assert "<w:b/></w:rPr><w:t xml:space=\"preserve\">Mets OÜ</w:t>" in xml  # the field's own formatting is kept
    assert "showingPlcHdr" not in xml and "PlaceholderText" not in xml and "<w:br/>" in xml
    assert zipfile.ZipFile(f).read("word/document.xml") != zipfile.ZipFile(out).read("word/document.xml")


def test_comments_go_on_the_quoted_words(tmp_path):
    f = make(tmp_path / "t.docx", p(r("The price is "), r("100 euros", True), r(" per month, paid “late”.")))
    d = word.Docx(f)
    assert d.comment(word.pattern('100 euros per month, paid "late"'), "Say when it is due.\nAdd a date.")
    assert not d.comment(word.pattern("not in the text"), "x")
    out = tmp_path / "o.docx"
    with open(out, "wb") as fh:
        d.save(fh)
    z = zipfile.ZipFile(out)
    xml = z.read("word/document.xml").decode()
    assert xml.index("commentRangeStart") < xml.index("100 euros") < xml.index("late") < xml.index("commentRangeEnd")
    assert xml.index("The price is ") < xml.index("commentRangeStart")
    assert "Add a date." in z.read("word/comments.xml").decode()
    assert "comments.xml" in z.read("word/_rels/document.xml.rels").decode()
    assert "/word/comments.xml" in z.read("[Content_Types].xml").decode()
    assert [t for _, t in word.Docx(out).outline()] == ["The price is 100 euros per month, paid “late”."]


def test_broken_and_old_files_are_refused(folder, tmp_path):
    bad = tmp_path / "bad.docx"
    bad.write_bytes(b"not a zip")
    with pytest.raises(files.Bad, match="not a Word file"):
        word.Docx(bad)
    (folder / "old.doc").write_bytes(b"x")
    with pytest.raises(files.Bad, match="save it as .docx"):
        dc.fields("documents/doc-tests/old.doc")


def test_review_finds_problems_and_drops_made_up_quotes(c, folder, brain):  # noqa: F811
    seen, answers = brain
    f = make(folder / "Offer.docx", p(r("Offer"), style="Heading1") + p(r("We will start on 31.02.2026 and finish the the work.")) +
             p(r("The price is 100 euros and payment is due eventually.")))
    before = f.read_bytes()
    answers.append({"findings": [
        {"quote": "payment is due eventually", "problem": "No due date.", "suggestion": "Give a date.", "importance": "high"},
        {"quote": "something the document never says", "problem": "Made up.", "suggestion": "x", "importance": "high"},
        "junk"]})
    answers.append({"summary": "A short offer.", "structure": [{"problem": "No signature part.", "suggestion": "Add one."}]})
    assert c.post("/api/docs/review", json={"path": "documents/doc-tests/Offer.docx", "checklist": "Nope"}).status_code == 200
    assert "checklist is gone" in wait(c)["error"]
    c.post("/api/docs/review", json={"path": "documents/doc-tests/Offer.docx", "checklist": "Contract"})
    j = wait(c)
    assert j["error"] == "", j
    res = j["result"]
    probs = [(x["quote"], x["by"]) for x in res["findings"]]
    assert probs[0] == ("payment is due eventually", "model") and ("31.02.2026", "check") in probs and ("the the", "check") in probs
    assert res["dropped"] == 1 and res["summary"] == "A short offer." and res["placed"] == 3
    assert "deadlines" in seen[0]["guide"] and seen[0]["text"].startswith("THE TEXT\nOffer")
    report = (files.ROOT / res["report"]).read_text(encoding="utf-8")
    assert report.startswith("# Review of Offer.docx") and "No due date." in report and "No signature part." in report
    assert "1 more suggestion from the model were left out" in report
    assert res["copy"].endswith("Offer – reviewed.docx")
    assert "No due date." in zipfile.ZipFile(files.ROOT / res["copy"]).read("word/comments.xml").decode()
    assert f.read_bytes() == before  # the original is never changed


def test_plain_text_is_reviewed_in_parts(c, folder, brain, monkeypatch):  # noqa: F811
    seen, answers = brain
    monkeypatch.setattr(dc, "PIECE", 400)
    (folder / "notes.txt").write_text("\n\n".join(f"Paragraph {i} " + "words " * 30 for i in range(8)), encoding="utf-8")
    c.post("/api/docs/review", json={"path": "documents/doc-tests/notes.txt", "checklist": "General", "comments": True})
    j = wait(c)
    assert j["error"] == "" and "copy" not in j["result"]
    assert len(seen) > 3 and all(len(s["text"]) < 600 for s in seen[:-1])  # one part at a time, then the whole


def test_one_job_at_a_time_and_stop(c, folder, brain, monkeypatch):  # noqa: F811
    import asyncio
    seen, _ = brain

    async def slow(model, guide, text, schema, limit):
        await asyncio.sleep(0.3)
        return {}
    monkeypatch.setattr(dc, "_ask", slow)
    make(folder / "a.docx", p(r("Hello there, this is a letter.")))
    c.post("/api/docs/review", json={"path": "documents/doc-tests/a.docx", "checklist": "General"})
    assert "still running" in c.post("/api/docs/review", json={"path": "documents/doc-tests/a.docx", "checklist": "General"}).json()["detail"]
    c.post("/api/docs/stop", json={})
    j = wait(c)
    assert j["error"] == "Stopped. Nothing was saved."
    assert sorted(x.name for x in folder.iterdir()) == ["a.docx"]


def test_checklists_can_be_changed(c, folder):  # noqa: F811
    assert "Contract" in c.get("/api/docs").json()["checklists"]
    got = c.post("/api/docs/checklists", json={"checklists": {"Grant": ["Is the budget clear?", " "], "Empty": []}}).json()
    assert got["checklists"] == {"Grant": ["Is the budget clear?"]}
    assert c.post("/api/docs/checklists", json={"checklists": {}}).status_code == 400
    assert c.get("/api/docs").json()["checklists"] == {"Grant": ["Is the budget clear?"]}


def test_sources_are_guessed_from_field_names():
    g = lambda key, ins="": dc.guess({"key": key, "instruction": ins})  # noqa: E731
    assert g("client_name") == g("klient") == "client.name" and g("client_vat") == "client.vat"
    assert g("company_reg") == g("registrikood") == "company.reg" and g("company_vat") == "company.vat_nr"
    assert g("date") == g("kuupäev") == "today" and g("my_email") == g("email") == "me.email"
    assert g("contact_phone") == "contact.phone" and g("whatever") == "typed" and g("whatever", "write it") == "ai"


def test_template_is_filled_after_a_preview(c, folder, brain, monkeypatch):  # noqa: F811
    seen, answers = brain
    monkeypatch.setattr(dc, "_known", lambda co, cl, ct: {"me.email": "me@example.com", "client.name": "Mets OÜ"})
    f = make(folder / "Letter.dotx", p(r("To {{client_name}}, {{date}}")) + p(r("{{summary | 2 sentences about the job}}")) +
             p(r("Ref: {{reference}}. Mail {{my_email}}. {{extra | anything else}}")), template=True)
    before = f.read_bytes()
    d = c.post("/api/docs/fields", json={"path": "documents/doc-tests/Letter.dotx"}).json()
    src = {x["key"]: x["source"] for x in d["fields"]}
    assert src == {"client_name": "client.name", "date": "today", "summary": "ai", "reference": "typed", "my_email": "me.email", "extra": "ai"}
    answers.append({"summary": "We fixed the roof. It took two days.", "extra": ""})
    got = c.post("/api/docs/preview", json={"path": "documents/doc-tests/Letter.dotx", "notes": "Roof repair, 2 days",
                                             "chosen": {"date": {"source": "today_slash"}}, "typed": {"reference": "A-17"}}).json()
    v = {k: (x["value"], x["source"]) for k, x in got["values"].items()}
    assert v["client_name"] == ("Mets OÜ", "client.name") and v["reference"] == ("A-17", "typed") and v["summary"][1] == "ai"
    assert v["date"][1] == "today_slash" and v["date"][0].count("/") == 2 and got["empty"] == ["extra"]
    assert "Roof repair" in seen[0]["text"] and "Mets OÜ" in seen[0]["text"] and set(seen[0]["schema"]["required"]) == {"summary", "extra"}
    # the choices are remembered for next time
    again = {x["key"]: (x["source"], x["saved"]) for x in c.post("/api/docs/fields", json={"path": "documents/doc-tests/Letter.dotx"}).json()["fields"]}
    assert again["date"] == ("today_slash", True)
    made = c.post("/api/docs/make", json={"path": "documents/doc-tests/Letter.dotx", "name": "Letter to Mets",
                                          "values": {k: x[0] for k, x in v.items()}}).json()
    assert made["path"] == "documents/doc-tests/Letter to Mets.docx" and made["left"] == ["{{extra | anything else}}"]
    out = word.Docx(files.ROOT / made["path"])
    assert [t for _, t in out.outline()][0].startswith("To Mets OÜ, ")
    assert "template.main" not in zipfile.ZipFile(files.ROOT / made["path"]).read("[Content_Types].xml").decode()
    assert f.read_bytes() == before
    assert c.post("/api/docs/make", json={"path": "documents/doc-tests/Letter.dotx", "values": {}}).json()["path"].endswith("Letter – filled.docx")


def test_template_without_fields_explains_how(c, folder):  # noqa: F811
    make(folder / "plain.docx", p(r("Nothing to fill.")))
    assert "{{client_name}}" in c.post("/api/docs/fields", json={"path": "documents/doc-tests/plain.docx"}).json()["detail"]
