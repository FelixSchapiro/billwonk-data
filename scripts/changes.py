"""A rolling log of bill changes for notifications: public/data/changes.json (Virginia) and us-changes.json (Congress).

Each event: ts (UTC), s (session), id, t ("status", "next" or "new"), status, last, lastDate, next, title.
Keeps three days of events. The site's hourly job sends notifications for events newer than the last one it handled.
"""
import datetime as dt
import json
import os

KEEP_HOURS = 72


def _sig(b):
    return (b.get("status"), b.get("lastDate"), b.get("last"))


def record(path, session, old, new, next_label=lambda b: ""):
    """old/new: lists of bill dicts. Writes events for changed and new bills; returns how many."""
    if not old:
        return 0  # a first build has nothing to compare against
    before = {b["id"]: b for b in old}
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    events = []
    for b in new:
        p = before.get(b["id"])
        title = (b.get("title") or "")[:140]
        if p is None:
            events.append({"ts": now, "s": session, "id": b["id"], "t": "new", "title": title, "status": b.get("status", "")})
            continue
        if _sig(p) != _sig(b) and (b.get("lastDate") or "") >= (p.get("lastDate") or ""):
            events.append({"ts": now, "s": session, "id": b["id"], "t": "status", "title": title, "status": b.get("status", ""),
                           "last": (b.get("last") or "")[:160], "lastDate": b.get("lastDate", "")})
        if b.get("next") and b.get("next") != p.get("next"):
            events.append({"ts": now, "s": session, "id": b["id"], "t": "next", "title": title, "next": next_label(b)})
    if len(events) > 3000:  # a wholesale reload, not news
        events = []
    data = {"events": []}
    if os.path.exists(path):
        try:
            data = json.load(open(path))
        except Exception:
            pass
    cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=KEEP_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    keep = [e for e in data.get("events", []) if e.get("ts", "") >= cutoff]
    if not events and len(keep) == len(data.get("events", [])):
        return 0
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"events": keep + events}, f, separators=(",", ":"), ensure_ascii=False)
    return len(events)
