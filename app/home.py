"""The tiles of the dashboard on the home screen: which ones show, in what order and how wide. The page draws them."""
SIZES = ("small", "medium", "wide")  # a quarter, half or all of the width
DEFAULTS = [{"id": "clock", "on": True, "size": "small"}, {"id": "now", "on": True, "size": "small"},
            {"id": "calendar", "on": True, "size": "medium"}, {"id": "today", "on": True, "size": "medium"},
            {"id": "prices", "on": True, "size": "wide"}, {"id": "news", "on": True, "size": "wide"}]


def clean(given):
    """The list as saved, without anything unknown, and with the tiles it lacks at the end."""
    usual = {t["id"]: t for t in DEFAULTS}
    out = {}
    for t in given if isinstance(given, list) else []:
        if isinstance(t, dict) and isinstance(t.get("id"), str) and t["id"] in usual and t["id"] not in out:
            u = usual[t["id"]]
            out[t["id"]] = {"id": u["id"], "on": t["on"] if isinstance(t.get("on"), bool) else u["on"],
                            "size": t["size"] if t.get("size") in SIZES else u["size"]}
    for i, u in usual.items():
        out.setdefault(i, dict(u))
    return list(out.values())
