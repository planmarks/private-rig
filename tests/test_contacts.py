import json

import pytest
from test_business import model, said  # noqa: F401
from test_private import asked, c  # noqa: F401

from private import contacts as people
from private import files, store

ROOT = files.ROOT


@pytest.fixture()
def empty(c):  # noqa: F811
    for x in c.get("/api/contacts").json()["contacts"]:
        c.post("/api/contact/remove", json={"id": x["id"]})
    yield
    for x in c.get("/api/contacts").json()["contacts"]:
        c.post("/api/contact/remove", json={"id": x["id"]})


def test_add_change_and_remove(c, empty):  # noqa: F811
    r = c.post("/api/contact", json={"first": "Mari", "last": "Tamm", "relationship": "grandmother", "birthday": "12.03.1950",
                                     "phones": ["+372 5555 1234"], "personal_emails": ["mari@example.ee"], "companies": ["Pood OÜ"]})
    assert r.status_code == 200
    m = r.json()
    assert m["birthday"] == "1950-03-12" and m["phones"] == ["+372 5555 1234"]
    note = (ROOT / "me" / people.NOTE).read_text(encoding="utf-8")
    assert "## Mari Tamm" in note and "Birthday: 12 March 1950" in note and "grandmother" in note
    assert c.post("/api/contact", json={**m, "birthday": "03-12"}).json()["birthday"] == "--03-12"
    assert c.post("/api/contact", json={"first": "Ann", "birthday": "March 3"}).json()["birthday"] == "--03-03"
    assert [x["first"] for x in c.get("/api/contacts").json()["contacts"]] == ["Ann", "Mari"]
    for bad in ({"first": ""}, {"first": "X", "birthday": "31.02"}, {"first": "X", "personal_emails": ["nope"]},
                {"first": "X", "phones": ["call me"]}, {"id": "gone", "first": "X"}):
        assert c.post("/api/contact", json=bad).status_code == 400, bad
    c.post("/api/contact/remove", json={"id": m["id"]})
    assert [x["first"] for x in c.get("/api/contacts").json()["contacts"]] == ["Ann"]
    assert c.get("/api/raw", params={"path": "me/" + people.FILE}).status_code == 400  # the hidden file is not shown


VCF = """BEGIN:VCARD
VERSION:3.0
N:Kask;Jaan;;;
FN:Jaan Kask
ORG:Mets AS;
EMAIL;TYPE=INTERNET;TYPE=WORK:jaan@mets.ee
EMAIL;TYPE=INTERNET;TYPE=HOME:jaan@gmail.com
TEL;TYPE=CELL:+372 5111 2222
TEL;TYPE=CELL:not a number
ADR;TYPE=HOME:;;Pikk 1;Tartu;;50101;Estonia
BDAY:1985-07-04
item1.URL:https://www.linkedin.com/in/jaankask
END:VCARD
BEGIN:VCARD
VERSION:3.0
FN:Liis
TEL:5333
END:VCARD
"""


def test_import(c, empty):  # noqa: F811
    got = c.post("/api/contacts/read?name=contacts.vcf", content=VCF.encode()).json()
    assert [people.name(x) for x in got] == ["Jaan Kask", "Liis"]
    j = got[0]
    assert j["business_emails"] == ["jaan@mets.ee"] and j["personal_emails"] == ["jaan@gmail.com"]
    assert j["phones"] == ["+372 5111 2222"] and j["companies"] == ["Mets AS"] and j["birthday"] == "1985-07-04"
    assert j["address"] == "Pikk 1, Tartu, 50101, Estonia" and j["social"] == ["https://www.linkedin.com/in/jaankask"]
    assert c.post("/api/contacts/add", json={"contacts": got}).json() == {"added": 2}
    assert c.post("/api/contacts/add", json={"contacts": got}).json() == {"added": 0}  # nothing new
    csv = ("First Name,Last Name,Organization Name,Birthday,E-mail 1 - Label,E-mail 1 - Value,Phone 1 - Value\n"
           "Kati,Karu,Karu OÜ,--04-01,* Work,kati@karu.ee,+372 5000 0000 ::: +372 5000 0001\n").encode()
    k = c.post("/api/contacts/read?name=google.csv", content=csv).json()[0]
    assert k["business_emails"] == ["kati@karu.ee"] and len(k["phones"]) == 2 and k["birthday"] == "--04-01"
    assert c.post("/api/contacts/read?name=a.csv", content=b"x;y\n1;2\n").status_code == 400
    assert c.post("/api/contacts/read?name=a.txt", content=b"x").status_code == 400


def test_lists_and_birthdays_are_exact(c, empty, monkeypatch):  # noqa: F811
    from private import ask
    c.post("/api/contacts/add", json={"contacts": [{"first": "A", "last": f"Person {n}", "birthday": f"--0{n % 9 + 1}-15"} for n in range(12)]})
    monkeypatch.setattr(ask, "models", None)  # simple counts need no model
    _, text, end = asked(c, "How many contacts do I have?")
    assert "12 contacts" in text and end["sources"][0]["path"] == "me/" + people.NOTE
    assert asked(c, "List my contacts", "personal")[1].count("\n- ") == 12
    assert "business" not in json.dumps(asked(c, "How many contacts do I have?", "personal")[2]["sources"])
    from private import facts
    found, plain = facts.find("Whose birthday is in March?", "", "both")
    assert found and not plain and "15 March" in facts.sources(found)[0]["text"]


def test_ask_adds_a_contact_after_asking_and_the_click(c, empty, model):  # noqa: F811
    model.append({"first": "Mari", "relationship": "grandmother"})
    text, end = said(c, "Add grandma Mari to my contacts")
    assert end["state"] == "asking" and "birthday" in text and "phone number" in text
    model.append({"last": "Tamm", "birthday": "1950-03-12", "phones": ["+372 5555 1234", "call her"]})
    text, end = said(c, "Her last name is Tamm, born 12 March 1950, phone +372 5555 1234", end["draft"])
    assert end["state"] == "asking" and "call her" in text  # the odd one is asked about again
    text, end = said(c, "that's all", end["draft"])
    assert end["state"] == "ready" and end["card"]["title"] == "New contact"
    assert ["Birthday", "12 March 1950"] in end["card"]["rows"] and ["Name", "Mari Tamm"] in end["card"]["rows"]
    assert not c.get("/api/contacts").json()["contacts"]  # nothing saved before the click
    assert said(c, "yes", end["draft"], embed=True)[1]["state"] == "ready"
    assert c.post(f"/api/action/{end['draft']}/do", json={}).status_code == 200
    [m] = c.get("/api/contacts").json()["contacts"]
    assert m["phones"] == ["+372 5555 1234"] and m["relationship"] == "grandmother"
    # the same person again: the new details are added to them
    model.append({"first": "Mari", "last": "Tamm", "personal_emails": ["mari@example.ee"]})
    _, end = said(c, "Add mari@example.ee to contact Mari Tamm")
    assert end["state"] == "ready" and end["card"]["title"].startswith("Update")
    c.post(f"/api/action/{end['draft']}/do", json={})
    [m] = c.get("/api/contacts").json()["contacts"]
    assert m["personal_emails"] == ["mari@example.ee"] and m["phones"] == ["+372 5555 1234"]


def test_contact_requests_go_to_my_space():
    from app import router
    assert router.changes_space("Add Mari Tamm to my contacts, her phone is 5555")
    assert router.changes_space("Lisa kontakt: Jaan Kask")
    assert not router.changes_space("What is Mari's phone number in my contacts?")
    from private import actions
    assert actions.kind_of("Save a new contact: Jaan") == "contact"
    assert actions.kind_of("Who is in my contacts?") is None


def test_note_is_found_by_ask(c, empty):  # noqa: F811
    c.post("/api/contact", json={"first": "Jaan", "last": "Kask", "phones": ["+372 5111 2222"]})
    store.scan()
    from private import ask
    found = ask.find("What is Jaan Kask's phone number?", [], "personal")
    assert any("5111 2222" in f["text"] for f in found)


def test_icloud_export(c, empty):  # noqa: F811
    import base64
    photo = base64.b64encode(b"\xff\xd8" + bytes(range(256)) * 40000).decode()  # about 13 MB, as a big iCloud file
    folded = "\r\n ".join(photo[i:i + 74] for i in range(0, len(photo), 74))
    vcf = ("BEGIN:VCARD\r\nVERSION:3.0\r\nPRODID:-//Apple Inc.//iPhone OS 18.0//EN\r\nN:Tamm;Tristan;;;\r\nFN:Tristan Tamm\r\n"
           "ORG:ACME OÜ;\r\nitem1.EMAIL;type=INTERNET;type=WORK;type=pref:tristan@acme.example\r\n"
           "TEL;type=CELL;type=VOICE;type=pref:+372 5555 0001\r\nBDAY;X-APPLE-OMIT-YEAR=1604:1604-03-12\r\n"
           f"PHOTO;ENCODING=b;TYPE=JPEG:{folded}\r\nEND:VCARD\r\n"
           "BEGIN:VCARD\r\nVERSION:3.0\r\nN:;;;;\r\nFN:ACME OÜ\r\nORG:ACME OÜ;\r\nX-ABShowAs:COMPANY\r\n"
           "TEL;type=WORK;type=VOICE:+372 600 0000\r\nEND:VCARD\r\n"
           "BEGIN:VCARD\r\nVERSION:3.0\r\nN:Kask;Mari;;;\r\nFN:Mari Kask\r\nBDAY:1604-07-04\r\nitem2.PHOTO;VALUE=uri:https://x.example/p.jpg\r\n"
           "END:VCARD\r\n").encode()
    assert len(vcf) > 10_000_000
    r = c.post("/api/contacts/read", params={"name": "iCloud vCards.vcf"}, content=vcf,
               headers={"content-type": "application/octet-stream"})
    assert r.status_code == 200, r.text
    got = {x["first"] + "|" + x["last"]: x for x in r.json()}
    assert set(got) == {"Tristan|Tamm", "ACME OÜ|", "Mari|Kask"}
    assert got["Tristan|Tamm"]["birthday"] == "--03-12" and got["Mari|Kask"]["birthday"] == "--07-04"
    assert got["Tristan|Tamm"]["business_emails"] == ["tristan@acme.example"] and got["ACME OÜ|"]["phones"] == ["+372 600 0000"]
