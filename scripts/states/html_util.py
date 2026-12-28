"""Small helpers for reading legislature web pages."""
import html, re


def text(s):
    s = re.sub(r"<br\s*/?>", " ", s or "", flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def rows(page, start=None):
    """Each <tr> as a list of raw cell HTML."""
    if start:
        i = page.find(start)
        page = page[i:] if i >= 0 else page
    out = []
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", page, re.S | re.I):
        cells = re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", tr, re.S | re.I)
        if cells:
            out.append(cells)
    return out
