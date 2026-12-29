"""Utah: agency reports to the Legislature, from the Legislature's reporting system (le.utah.gov/AgencyRP)."""
import re
from common import get, get_json, report, clean, OutOfTime

NAME = "Utah"
BASE = "https://le.utah.gov/AgencyRP"
SOURCES = [("Utah Legislature: Agency Reports to the Legislature", f"{BASE}/index.jsp")]


def field(page, label):
    m = re.search(label + r"\s*:?\s*</[^>]+>(.*?)(?=<(?:span|strong|b|label|h\d)[^>]*>\s*[A-Z][A-Za-z ]+:|</div>\s*</div>)", page, re.S)
    return clean(m.group(1)) if m else ""


def detail(rid, old_by_report):
    if rid in old_by_report:
        return old_by_report[rid]
    page = get(f"{BASE}/reportingDetail.jsp?rid={rid}")
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " | ", page))
    def grab(label, stop):
        m = re.search(label + r":\s*\|?(.*?)\|\s*(?:" + stop + ")", text)
        return clean(m.group(1).replace("|", ";")).strip("; ") if m else ""
    info = {"agency": re.sub(r"(;\s*)+", "; ", grab("Reporting Agencies", "Citation:")),
            "citation": grab("Citation", "Due Dates:"),
            "recipients": re.sub(r"(;\s*)+", "; ", grab("Recipients", "Reporting Agencies:")),
            "desc": grab("Description", "List of submission")}
    return {k: re.sub(r"\s+;", ";", v) for k, v in info.items()}


def read(old, log):
    data = get_json(f"{BASE}/getReports.jsp?action=submitted&filter_agency=&filter_subject=&filter_recipient=", timeout=180)
    subs = data.get("reports", [])
    old_by_report = {}
    for r in old.values():
        if r.get("_rid") and r.get("_info"):          # only details that were read; missing ones are tried again
            old_by_report[r["_rid"]] = r["_info"]
    rows, infos = [], {}
    for s in subs:
        if s.get("submissionStatus") not in (2, 3):     # 2 met the requirement, 3 submitted but did not
            continue
        rid = s.get("reportId")
        if rid not in infos:
            try:
                infos[rid] = detail(rid, old_by_report)
            except Exception as e:
                if not isinstance(e, OutOfTime):
                    log(f"ut: report {rid}: {e}")
                infos[rid] = {}
        info = infos[rid]
        recips = f"Sent to {info['recipients']}." if info.get("recipients") else ""
        r = report(f"ut/{s['submissionId']}", s.get("title"), (s.get("submittedDate") or "")[:10], info.get("agency", ""),
                   url=f"{BASE}/reportingDetail.jsp?rid={rid}", file=f"{BASE}/downloadFile.jsp?submissionId={s['submissionId']}",
                   authority=f"Utah Code {info['citation']}" if info.get("citation") and re.match(r"\d", info["citation"]) else info.get("citation", ""),
                   summary=" ".join(x for x in [info.get("desc", ""), recips] if x), due=s.get("dueDate") or "")
        r["_rid"], r["_info"] = rid, info
        rows.append(r)
    log(f"ut: {len(rows)} submitted reports for {len(infos)} requirements ({sum(1 for i in infos.values() if not i)} details left for the next run)")
    return rows
