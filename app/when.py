"""Reads days and dates in a weather question, such as 'tomorrow', 'next 3 days', 'next Monday' or 'December 8th'.

Code does this, not a model, so the days are always right. English and Estonian.
"""
import re
import unicodedata
from datetime import date, timedelta

MONTHS = {}
for i, names in enumerate([
        "january jan jaanuar jaan", "february feb veebruar veebr", "march mar märts", "april apr aprill",
        "may mai", "june jun juuni", "july jul juuli", "august aug", "september sep sept",
        "october oct oktoober okt", "november nov", "december dec detsember dets"], 1):
    for n in names.split():
        MONTHS[n] = i
DAYS = {}
for i, names in enumerate(["monday mon esmaspäev esmaspäeval", "tuesday tue tues teisipäev teisipäeval",
                           "wednesday wed kolmapäev kolmapäeval", "thursday thu thurs neljapäev neljapäeval",
                           "friday fri reede reedel", "saturday sat laupäev laupäeval", "sunday sun pühapäev pühapäeval"]):
    for n in names.split():
        DAYS[n] = i
NUMBERS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                                      "fifteen sixteen".split())}
NUMBERS.update({"üks": 1, "kaks": 2, "kolm": 3, "neli": 4, "viis": 5, "kuus": 6, "seitse": 7, "kaheksa": 8, "üheksa": 9,
                "kümme": 10, "a couple of": 2, "couple of": 2, "a few": 3, "few": 3, "several": 4, "paar": 2, "mõned": 3})
REACH = 16  # Open-Meteo forecasts this many days, today included

M = "|".join(sorted(MONTHS, key=len, reverse=True))
D = "|".join(sorted(DAYS, key=len, reverse=True))
N = r"(\d{1,2}|" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + ")"
ORD = r"(\d{1,2})(?:st|nd|rd|th|\.)?"


def fold(t):
    return "".join(c for c in unicodedata.normalize("NFKD", t.lower().strip()) if not unicodedata.combining(c))


def _num(s):
    s = s.lower()
    return int(s) if s.isdigit() else NUMBERS[s]


def _date(day, month, year, today):
    """A date without a year is the next one to come, unless it was only a few days ago."""
    try:
        if year:
            return date(int(year) + (2000 if len(year) == 2 else 0), month, day)
        d = date(today.year, month, day)
    except ValueError:
        return None
    return d.replace(year=d.year + 1) if (today - d).days > 31 else d


def read(text, today=None):
    """Returns (first day, last day, the text with the time words taken out), or None if no day is named."""
    today = today or date.today()
    t = " " + text.lower() + " "
    found, spans = [], []

    def take(m, first, last=None):
        if first is not None:
            found.append((first, last or first))
            spans.append(m.span())

    # ranges counted in days or weeks
    for m in re.finditer(r"\b(?:the )?(?:next|coming|following|järgmised|järgmise|lähima[dt]?|lähema[dt]?)?\s*" + N
                         + r"(?:\s*(?:-|–|to|or|kuni|või)\s*" + N + r")?\s*(days?|päeva?d?|päeva|weeks?|nädala?t?)\b", t):
        n = _num(m[2] or m[1])
        n *= 7 if m[3].startswith(("week", "nädal")) else 1
        take(m, today, today + timedelta(days=max(1, n) - 1))
    for m in re.finditer(r"\b(this week|the week|next week|week ahead|nädal|sel nädalal|järgmine nädal|fortnight)\b", t):
        if m[1] == "fortnight":
            take(m, today, today + timedelta(days=13))
        elif m[1] in ("next week", "järgmine nädal"):
            monday = today + timedelta(days=7 - today.weekday())
            take(m, monday, monday + timedelta(days=6))
        else:
            take(m, today, today + timedelta(days=6))
    for m in re.finditer(r"\b(this |next |the )?(weekend|nädalavahetus\w*)\b", t):
        sat = today + timedelta(days=(5 - today.weekday()) % 7)
        if today.weekday() == 6:
            sat = today - timedelta(days=1)
        if m[1] == "next " and today.weekday() >= 5:
            sat += timedelta(days=7)
        take(m, max(sat, today), sat + timedelta(days=1))
    for m in re.finditer(r"\b(day after tomorrow|ülehomme|today|tonight|this (?:morning|afternoon|evening)|täna\w*|tomorrow|homme\w*)\b", t):
        w = m[1]
        take(m, today + timedelta(days=2 if w in ("day after tomorrow", "ülehomme") else 1 if w.startswith(("tomorrow", "homme")) else 0))
    for m in re.finditer(r"\b(next |this |coming |järgmisel |järgmine )?(" + D + r")\b", t):
        if m[2] in ("mon", "sat", "sun") and not m[1]:  # also ordinary words
            continue
        ahead = (DAYS[m[2]] - today.weekday()) % 7
        if m[1] in ("next ", "järgmisel ", "järgmine ") and ahead == 0:
            ahead = 7
        take(m, today + timedelta(days=ahead))
    # dates: December 8th, 8th of December, 8. detsember, 8.12, 2026-12-08
    for m in re.finditer(r"\b(" + M + r")\.?\s+" + ORD + r"(?:,?\s+(\d{4}))?\b", t):
        take(m, _date(int(m[2]), MONTHS[m[1]], m[3], today))
    for m in re.finditer(r"\b" + ORD + r"\s+(?:of\s+)?(" + M + r")\b\.?(?:\s+(\d{4}))?", t):
        take(m, _date(int(m[1]), MONTHS[m[2]], m[3], today))
    for m in re.finditer(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", t):
        take(m, _date(int(m[3]), int(m[2]), m[1], today))
    for m in re.finditer(r"(?<![\d.:/-])(\d{1,2})[./](\d{1,2})(?:[./](\d{2}|\d{4}))?(?![\d:])", t):
        if 1 <= int(m[2]) <= 12:
            take(m, _date(int(m[1]), int(m[2]), m[3], today))
    # "on the 8th"
    for m in re.finditer(r"\b(?:on |the )+(\d{1,2})(?:st|nd|rd|th)\b", t):
        if not any(a <= m.start() < b for a, b in spans):
            d = _date(int(m[1]), today.month, None, today)
            if d and d < today:
                d = _date(int(m[1]), today.month % 12 + 1, str(today.year + (today.month == 12)), today)
            take(m, d)
    if not found:
        return None
    # parts inside a bigger match, such as 'monday' inside 'next monday', were counted twice; that does no harm
    first, last = min(f for f, _ in found), max(l for _, l in found)
    rest = " " + text + " " if len(text.lower()) == len(text) else t  # keeps capitals in place names
    for a, b in sorted(spans, reverse=True):
        rest = rest[:a] + " " + rest[b:]
    return first, last, rest


def describe(first, last, today=None):
    today = today or date.today()

    def one(d):
        if d == today:
            return "today"
        if d == today + timedelta(days=1):
            return "tomorrow"
        return f"{d:%A} {d.day} {d:%B}"
    return one(first) if first == last else f"{one(first)} to {one(last)}"
