"""Minnesota: the Revisor's bill status search for each body over the two-year Legislature."""
import re, datetime as dt
from common import fetch, clean, day
from html_util import rows, text
NAME = "Minnesota"
URL = ("https://www.revisor.mn.gov/bills/status_result.php?body={b}&session={s}&location={b}&bill={r}&bill_type=bill"
       "&search=basic&submit_bill=GO&keyword_field_long=1&keyword_field_title=1&keyword_type=all&line=1&size=5000")


def one(start):
    leg = 94 + (start - 2025) // 2
    sess = f"0{leg}{start}"
    bills = []
    seen = set()
    for body, r in [(b, r) for b in ("House", "Senate") for r in ("1-2999", "3000-5999", "6000-9999")]:
        try:
            page = fetch(URL.format(b=body, s=sess, r=r), timeout=300).decode("utf-8", "replace")
        except Exception:
            continue
        for c in rows(page, "<tbody"):
            if len(c) < 8:
                continue
            m = re.search(r'href="(/bills/\d+/\d{4}/\d+/[A-Z]+/\d+[^"]*)"[^>]*>\s*([A-Z]+)(\d+)', c[1])
            if not m:
                continue
            bid = f"{m.group(2)}{int(m.group(3))}"
            if bid in seen:
                continue
            seen.add(bid)
            law = text(c[4])
            last = day(text(c[3]))
            if law:
                cat, status = "law", f"Law: {law}"
            else:
                cat, status = "filed", "In progress"
            bills.append({"id": bid, "title": text(c[7]).lstrip("->").strip(), "patron": text(c[6]), "origin": "H" if bid.startswith("H") else "S",
                          "cat": cat, "status": status, "com": "", "last": f"Latest action {last}" if last else "", "lastDate": last, "intro": "",
                          "url": "https://www.revisor.mn.gov" + m.group(1).split("?")[0]})
    if not bills:
        return None
    return {"id": f"mn{start}", "name": f"{leg}th Legislature ({start}–{start + 1})", "ends": f"{start + 1}-05-31", "year": start, "source": URL.format(b="House", s=sess, r="1-2999"), "bills": bills}


def build():
    y = dt.date.today().year + 1
    y -= (y - 1) % 2
    out = []
    while len(out) < 2 and y >= 2023:
        s = one(y)
        if s and len(s["bills"]) > 20:
            out.append(s)
        y -= 2
    if out:
        out[0]["current"] = True
    return out
