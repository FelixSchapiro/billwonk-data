"""One-off: sample the budget API, fiscal impact PDFs and Town Hall robots for BillWonk's new sources. Writes to argv[1]."""
import json, os, subprocess, sys, time, urllib.request, urllib.error

UA = "BillWonk/1.0 (bill tracker; https://billwonk.com)"
out = sys.argv[1]
os.makedirs(out, exist_ok=True)
log = []


def get(url, accept="*/*"):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), e.read() or b""
    except Exception as e:
        return 0, repr(e)[:150], b""


for name, url in [("blob_robots", "https://lis.blob.core.windows.net/robots.txt"),
                  ("townhall_robots", "https://townhall.virginia.gov/robots.txt"),
                  ("budget_robots", "https://budget.lis.virginia.gov/robots.txt")]:
    s, t, b = get(url)
    log.append([name, s, t, len(b)])
    open(f"{out}/{name}.txt", "wb").write(b[:20000])
B = "https://budget.lis.virginia.gov/BudgetPortalWebService/"
for name, path in [("amd_list", "Budget.Amendments.1.ListOfYearSessionAmendment/"),
                   ("bill_list", "Budget.Bills.1.ListOfYearSessionBill/"),
                   ("hb30_mr", "Budget.Amendments.2.ListOfAllItems/2026/1/HB30/Introduced/MR/"),
                   ("hb30_ca", "Budget.Amendments.2.ListOfAllItems/2026/1/HB30/Introduced/CA/")]:
    s, t, b = get(B + path, "application/json")
    log.append([name, s, t, len(b)])
    open(f"{out}/{name}.json", "wb").write(b)
    time.sleep(2)
for fid in ["1199247", "1218668", "1092342", "1170586", "1205103", "1097201"]:
    s, t, b = get(f"https://lis.blob.core.windows.net/files/{fid}.PDF")
    log.append(["fis_" + fid, s, t, len(b)])
    if s == 200:
        open(f"{out}/{fid}.pdf", "wb").write(b)
        subprocess.run(["pdftotext", "-layout", f"{out}/{fid}.pdf", f"{out}/{fid}.txt"])
        os.remove(f"{out}/{fid}.pdf")
    time.sleep(2)
for name, url in [("th_action", "https://townhall.virginia.gov/L/viewaction.cfm?actionid=6962"),
                  ("th_underway", "https://townhall.virginia.gov/L/NowInProgress.cfm")]:
    s, t, b = get(url)
    log.append([name, s, t, len(b)])
    open(f"{out}/{name}.html", "wb").write(b[:900000])
    time.sleep(2)
open(f"{out}/summary.json", "w").write(json.dumps(log, indent=1))
print(json.dumps(log, indent=1))
