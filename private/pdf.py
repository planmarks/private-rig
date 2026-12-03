"""Draws an invoice as a PDF."""
import logging
import unicodedata
from datetime import date
from decimal import Decimal
from pathlib import Path

from fpdf import FPDF

from . import files

logging.getLogger("fontTools").setLevel(logging.ERROR)
logging.getLogger("fpdf").setLevel(logging.ERROR)
# Carlito has the same shapes as Calibri. The rest are only for computers without it.
FONTS = [("/usr/share/fonts/truetype/crosextra/Carlito-Regular.ttf", "/usr/share/fonts/truetype/crosextra/Carlito-Bold.ttf"),
         ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
         ("C:/Windows/Fonts/calibri.ttf", "C:/Windows/Fonts/calibrib.ttf")]
WORDS = {
    "et": {"number": "Arve nr.", "email": "Email", "phone": "Tel.", "date": "Kuupäev", "due": "Maksetähtaeg", "seller": "Teenuse osutaja",
           "client": "Klient", "what": "Teenuse kirjeldus", "qty": "Kogus", "unit": "Tükihind", "price": "Hind €", "link": "Viide",
           "subtotal": "VAHESUMMA:", "discount": "ALE(%)", "net": "HIND:", "vat": "KM", "total": "KOKKU:", "to": "Saaja", "iban": "Konto nr.",
           "bank": "Bank", "why": "Selgitus", "sign": "Allkiri", "draft": "MUSTAND - EI OLE ARVE", "page": "Leht", "reg": ""},
    "en": {"number": "Invoice no.", "email": "Email", "phone": "Phone", "date": "Date", "due": "Due date", "seller": "Service provider",
           "client": "Client", "what": "Description", "qty": "Quantity", "unit": "Unit price", "price": "Price €", "link": "Link",
           "subtotal": "SUBTOTAL:", "discount": "DISCOUNT(%)", "net": "PRICE:", "vat": "VAT", "total": "TOTAL:", "to": "Recipient",
           "iban": "Account no.", "bank": "Bank", "why": "Reference", "sign": "Signature", "draft": "DRAFT - NOT AN INVOICE", "page": "Page", "reg": ""},
}
BLUE, GREY, LINE, INK = (207, 226, 243), (243, 243, 243), (183, 183, 183), (50, 50, 50)
LEFT, WIDTH, ROW = 20, 170, 6.6
COLS = [62, 21, 18, 27, 27, 15]
END = 280  # lowest place for content, in mm


def money(v):
    """12255.5 becomes 12 255,50€"""
    return f"{Decimal(v):,.2f}".replace(",", "\u00a0").replace(".", ",") + "€"


def plain(v):
    return str(v).replace(".", ",")


def day(v):
    return date.fromisoformat(v).strftime("%d.%m.%Y") if v else ""


def clean(t):
    return "".join(ch for ch in str(t) if unicodedata.category(ch) not in ("Cc", "Cf"))


def fonts(d):
    pair = next((f for f in FONTS if all(Path(x).is_file() for x in f)), None)
    if not pair:
        raise files.Bad("The font for PDFs is missing. Run the installer again.")
    d.add_font("main", "", pair[0])
    d.add_font("main", "B", pair[1])


class Doc(FPDF):
    words, number, draft = None, "", False

    def footer(self):
        if self.draft:  # drawn last, so nothing covers it
            self.set_font("main", "B", 34)
            self.set_text_color(200, 60, 60)
            with self.local_context(fill_opacity=0.3), self.rotation(40, 105, 170):
                self.text(105 - self.get_string_width(self.words["draft"]) / 2, 170, self.words["draft"])
        if self.pages_count > 1:
            self.set_xy(LEFT, -14)
            self.set_font("main", size=8)
            self.set_text_color(*INK)
            self.cell(WIDTH, 5, f"{self.number}   {self.words['page']} {self.page_no()} / {{nb}}", align="R")


def make(inv, logo: Path, draft=False):
    w = WORDS[inv["lang"]]
    d = Doc(format="A4")
    d.words, d.number, d.draft = w, inv["number"], draft
    fonts(d)
    d.set_auto_page_break(False)
    d.set_margins(0, 0, 0)
    d.c_margin = 0.8
    d.set_title(f"{w['number']} {inv['number']}")
    d.set_author(inv["seller"]["name"])

    def new_page():
        d.add_page()
        d.set_text_color(*INK)

    def put(x, y, width, h, text, style="", size=10, align="L", fill=None, border=False, link=""):
        text = clean(text)
        while size > 6:  # long text shrinks a little, so nothing is cut
            d.set_font("main", style, size)
            if d.get_string_width(text) <= width - 2 * d.c_margin:
                break
            size -= 0.5
        if fill:
            d.set_fill_color(*fill)
        d.set_draw_color(*LINE)
        d.set_xy(x, y)
        d.cell(width, h, text, align=align, fill=bool(fill), border=1 if border else 0, link=link)

    def wrap(width, text, style="", size=10):
        d.set_font("main", style, size)
        return d.multi_cell(width, ROW, clean(text), dry_run=True, output="LINES") or [""]

    new_page()
    # logo and number box
    if logo.is_file() and not logo.is_symlink():
        d.image(str(logo), x=LEFT + 2, y=26, w=66, h=20, keep_aspect_ratio=True)
    else:
        put(LEFT, 30, 78, 10, inv["seller"]["name"], "B", 18)
    y = 24
    head = [(w["number"], inv["number"]), (w["email"], inv["seller"]["email"]), (w["phone"], inv["seller"]["phone"]), (w["date"], day(inv["date"]))]
    if inv["due"]:
        head.append((w["due"], day(inv["due"])))
    for a, b in head:
        put(LEFT + 84, y, 28, ROW, a, "B", align="R", fill=BLUE)
        put(LEFT + 112.4, y, 57.6, ROW, b, fill=GREY)
        y += ROW + 0.3
    y = max(y, 49) + 1
    # seller and client
    put(LEFT, y, 84.8, 7, w["seller"], "B", 11, fill=BLUE)
    put(LEFT + 85.2, y, 84.8, 7, w["client"], "B", 11, "R", BLUE)
    y += 8
    s, c = inv["seller"], inv["client"]
    tax = s["vat_nr"] if s["vat_registered"] else s["vat_text"]
    sides = []
    for who, rows in (("L", [(s["name"], "B"), (s["address"], ""), (s["reg"], ""), (tax, "")]),
                      ("R", [(c["name"], "B"), (c["address"], ""), (c["reg"], ""), (c["vat"], "")])):
        yy = y
        for text, style in rows:
            for part in wrap(84, text, style) if text else []:
                put(LEFT if who == "L" else LEFT + 86, yy, 84, 6, part, style, align=who)
                yy += 6
        sides.append(yy)
    y = max(sides) + 4

    def heads(y):
        x = LEFT
        for width, text, al in zip(COLS, (w["what"], w["date"], w["qty"], w["unit"], w["price"], w["link"]), "LCCRRC"):
            put(x, y, width, ROW + 0.4, text, "B", 10, al, BLUE, True)
            x += width
        return y + ROW + 0.4

    y = heads(y)
    for row in inv["lines"]:
        style = "B" if row["heading"] else ""
        parts = wrap(COLS[0], row["text"], style)
        h = max(ROW, len(parts) * 5 + 1.6)
        if y + h > END:
            new_page()
            y = heads(20)
        if row["heading"]:
            cells = ["", day(row["date"]), row["note"], "", ""]
        else:
            cells = ["", day(row["date"]), plain(row["qty"]), money(row["price"]) + (f"/{row['unit']}" if row["unit"] else ""), money(row["sum"])]
        x = LEFT
        for i, (width, text, al) in enumerate(zip(COLS, cells, "LCCRR")):
            put(x, y, width, h, text, "B" if i == 4 else "", 10, al, GREY, True)
            x += width
        d.set_text_color(17, 85, 204)
        put(x, y, COLS[5], h, "(link)" if row["link"] else "", "", 10, "C", GREY, True, row["link"])
        d.set_text_color(*INK)
        for n, part in enumerate(parts):
            put(LEFT, y + (h - 5 * len(parts)) / 2 + n * 5, COLS[0], 5, part, style)
        y += h

    # totals, bank details and signature always stay together
    totals = []
    if Decimal(inv["discount"]):
        totals.append((w["subtotal"], money(inv["subtotal"]), ""))
    totals += [(w["discount"], plain(inv["discount"]), ""), (w["net"], money(inv["net"]), "")]
    vat = f"{w['vat']} {plain(inv['vat_rate'])}%:" if s["vat_registered"] else w["vat"] + ":"
    totals += [(vat, money(inv["vat"]) if Decimal(inv["vat"]) else "0", ""), (w["total"], money(inv["total"]), "B")]
    bank = [(w["to"], s["bank_name"] or s["name"]), (w["iban"], s["iban"]), (w["bank"], s["bank"]), ("SWIFT", s["swift"]), (w["why"], inv["number"])]
    bank = [(a, b) for a, b in bank if b]
    note = wrap(WIDTH, inv["note"], "", 9.5) if inv["note"] else []
    if y + (len(totals) + len(bank)) * (ROW + 0.3) + len(note) * 5 + 26 > END + 6:
        new_page()
        y = 20
    a = sum(COLS[:3])
    for text, value, style in totals:
        put(LEFT, y, a, ROW, "", fill=GREY, border=True)
        put(LEFT + a, y, COLS[3], ROW, text, "B", 10, "R", GREY, True)
        put(LEFT + a + COLS[3], y, COLS[4], ROW, value, style, 10, "R", GREY, True)
        put(LEFT + a + COLS[3] + COLS[4], y, COLS[5], ROW, "", fill=GREY, border=True)
        y += ROW
    y += 2
    for text, value in bank:
        put(LEFT, y, 24, ROW, text, "B", 10, "L", BLUE)
        put(LEFT + 24.5, y, 100, ROW, value)
        y += ROW + 0.3
    y += 2
    for part in note:
        put(LEFT, y, WIDTH, 5, part, "", 9.5)
        y += 5
    d.set_draw_color(*INK)
    d.line(LEFT + 100, y + 12, LEFT + WIDTH, y + 12)
    put(LEFT + 100, y + 13, 60, 5, w["sign"], "", 8)
    return bytes(d.output())
