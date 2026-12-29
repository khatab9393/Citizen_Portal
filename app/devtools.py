"""Developer / back-office tools.

The AI is a *planner*: it turns a sentence into a short list of tool calls. Code validates the
parameters and runs them. Anything that changes data first shows a preview and waits for the
developer to confirm. If the model is unavailable, a rule-based parser understands common requests."""
import os
import random
import re
from datetime import date, datetime, timedelta

from . import ai
from .db import ex, q
from .services import (DOC_TYPES, ISSUE_FOR, OPTIONAL_DOCS, RENEW_FOR, SERVICES, VALIDITY_YEARS,
                       build_wallet, new_number)

STATUSES = {"expired", "expiring_soon", "needs_renewal", "missing", "valid", "all"}
SEVERITY = {"expired": 0, "expiring_soon": 1, "missing": 2, "valid": 3}
USE_AI = os.environ.get("DEV_USE_AI", "on").lower() != "off"

READ_TOOLS = {"query_documents", "list_appointments", "find_citizen", "stats", "insights"}
WRITE_TOOLS = {"send_message", "message_citizen", "book_appointment", "cancel_appointment", "complete_service"}
TOOL_TITLES = {
    "query_documents": "Documents", "list_appointments": "Appointments", "find_citizen": "Citizens",
    "stats": "Statistics", "insights": "Recommendations", "send_message": "Send messages",
    "message_citizen": "Send a message", "book_appointment": "Book an appointment",
    "cancel_appointment": "Cancel an appointment", "complete_service": "Process renewal / issuance",
    "unknown": "Not understood"}

DOC_COLS = [("national_no", "Citizen"), ("name", "Name"), ("label", "Document"),
            ("status_text", "Status"), ("days_text", "Time"), ("expiry_date", "Expiry")]
APPT_COLS = [("national_no", "Citizen"), ("name", "Name"), ("service_name", "Service"),
             ("office", "Office"), ("starts_at", "When"), ("in_text", "In")]


# ====================== data access ======================
def wallet_of(cid):
    rows = {r["type"]: r for r in q("SELECT * FROM documents WHERE citizen_id=?", (cid,))}
    return build_wallet(rows)


def all_rows():
    by = {}
    for d in q("SELECT * FROM documents"):
        by.setdefault(d["citizen_id"], {})[d["type"]] = d
    out = []
    for c in q("SELECT * FROM citizens ORDER BY id"):
        for it in build_wallet(by.get(c["id"], {})):
            d = it["days_left"]
            if it["status"] == "expired":
                text = f"expired {-d} days ago"
            elif d is not None:
                text = f"{d} days left"
            else:
                text = "-"
            out.append(dict(citizen_id=c["id"], national_no=c["national_no"], name=c["name"], type=it["type"],
                            label=it["label"], status=it["status"], status_text=it["status_text"],
                            number=it["number"], expiry_date=it["expiry_date"] or "-", days_left=d, days_text=text))
    return out


def query_documents(status="needs_renewal", doc_type=None, within_days=None, text=None):
    rows = all_rows()
    if status == "needs_renewal":
        rows = [r for r in rows if r["status"] in ("expired", "expiring_soon")]
    elif status != "all":
        rows = [r for r in rows if r["status"] == status]
    if doc_type:
        rows = [r for r in rows if r["type"] == doc_type]
    if within_days is not None:
        rows = [r for r in rows if r["days_left"] is not None and r["days_left"] <= within_days and r["status"] != "expired"]
    if text:
        t = text.lower()
        rows = [r for r in rows if t in r["national_no"] or t in r["name"].lower()]
    rows.sort(key=lambda r: (SEVERITY[r["status"]], r["days_left"] if r["days_left"] is not None else 10 ** 6))
    return rows


def appointments_all(sort="soonest", limit=None, service=None, text=None):
    rows = q("""SELECT a.id, c.id AS citizen_id, c.national_no, c.name, a.service, s.starts_at,
                       o.name AS office, o.city AS city
                FROM appointments a JOIN citizens c ON c.id=a.citizen_id
                JOIN slots s ON s.id=a.slot_id JOIN offices o ON o.id=s.office_id
                ORDER BY s.starts_at""")
    if service:
        rows = [r for r in rows if r["service"] == service]
    if text:
        t = text.lower()
        rows = [r for r in rows if t in r["national_no"] or t in r["name"].lower()]
    if sort == "latest":
        rows.reverse()
    today = date.today()
    for r in rows:
        r["service_name"] = SERVICES[r["service"]]["name"]
        r["office"] = f'{r["office"]}, {r["city"]}'
        n = (date.fromisoformat(r["starts_at"][:10]) - today).days
        r["in_text"] = "today" if n == 0 else "tomorrow" if n == 1 else f"in {n} days" if n > 1 else f"{-n} days ago"
    return rows[:limit] if limit else rows


def citizens_summary():
    rows = all_rows()
    appts = {}
    for a in q("SELECT citizen_id FROM appointments"):
        appts[a["citizen_id"]] = appts.get(a["citizen_id"], 0) + 1
    out = []
    for c in q("SELECT * FROM citizens ORDER BY id"):
        mine = [r for r in rows if r["citizen_id"] == c["id"]]
        out.append(dict(national_no=c["national_no"], name=c["name"], birth_date=c["birth_date"],
                        expired=sum(r["status"] == "expired" for r in mine),
                        expiring=sum(r["status"] == "expiring_soon" for r in mine),
                        missing=sum(r["status"] == "missing" and r["type"] not in OPTIONAL_DOCS for r in mine),
                        appointments=appts.get(c["id"], 0)))
    return out


def overview():
    rows = all_rows()
    by_type = {t: dict(valid=0, expiring_soon=0, expired=0, missing=0) for t in DOC_TYPES}
    for r in rows:
        by_type[r["type"]][r["status"]] += 1
    n = lambda sql, args=(): len(q(sql, args))
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    return dict(
        totals=dict(citizens=n("SELECT id FROM citizens"),
                    expired=sum(r["status"] == "expired" for r in rows),
                    expiring_soon=sum(r["status"] == "expiring_soon" for r in rows),
                    missing=sum(r["status"] == "missing" and r["type"] not in OPTIONAL_DOCS for r in rows),
                    appointments=n("SELECT id FROM appointments"),
                    free_slots=n("SELECT id FROM slots WHERE booked_by IS NULL AND starts_at > ?", (now,)),
                    messages=n("SELECT id FROM notifications")),
        by_type=[dict(type=t, label=DOC_TYPES[t], **v) for t, v in by_type.items()])


def recent_activity(limit=100):
    return q("SELECT at, actor, action, detail FROM activity ORDER BY id DESC LIMIT ?", (limit,))


def log_activity(action, detail, actor="developer"):
    ex("INSERT INTO activity(at,actor,action,detail) VALUES(?,?,?,?)",
       (datetime.now().isoformat(timespec="seconds"), actor, action, detail[:500]))


# ====================== messaging ======================
DEFAULT_MSG = {
    "expired": "Your {document} expired on {date}. Please book an appointment to renew it from the Home screen.",
    "expiring_soon": "Your {document} expires in {days} days (on {date}). Please book an appointment to renew it from the Home screen.",
    "missing": "You don't have a {document} on file. You can book an appointment to get one from the Home screen.",
    "valid": "Your {document} is valid until {date}.",
}


def render(template, r):
    days = abs(r["days_left"]) if r.get("days_left") is not None else ""
    return (template.replace("{name}", r["name"].split()[0]).replace("{document}", r["label"])
            .replace("{days}", str(days)).replace("{date}", str(r.get("expiry_date") or "")))


def push(cid, text):
    """Store a message in the citizen's inbox (kept until the data is reset). Skips exact repeats sent today."""
    if q("SELECT id FROM notifications WHERE citizen_id=? AND message=? AND created_at>=?",
         (cid, text, date.today().isoformat())):
        return False
    ex("INSERT INTO notifications(citizen_id,message,created_at) VALUES(?,?,?)",
       (cid, text, datetime.now().isoformat(timespec="seconds")))
    return True


def plan_messages(p):
    rows = query_documents(p["status"], p["doc_type"], p["within_days"])
    custom = p.get("message")
    one_per_person = bool(custom) and not any(k in custom for k in ("{document}", "{days}", "{date}"))
    out, seen = [], set()
    for r in rows:
        if one_per_person:
            if r["citizen_id"] in seen:
                continue
            seen.add(r["citizen_id"])
        out.append((r, render(custom or DEFAULT_MSG[r["status"]], r)))
    return out


# ====================== actions that change data (preview first, then run) ======================
def resolve_citizen(ref):
    ref = str(ref or "").strip()
    if not ref:
        raise ValueError("Which citizen? Give a citizen number or a name.")
    rows = q("SELECT * FROM citizens WHERE national_no=?", (ref,))
    if rows:
        return rows[0]
    rows = [c for c in q("SELECT * FROM citizens") if ref.lower() in c["name"].lower()]
    if len(rows) == 1:
        return rows[0]
    if not rows:
        raise ValueError(f'No citizen matches "{ref}".')
    names = ", ".join(f'{c["name"]} ({c["national_no"]})' for c in rows[:4])
    raise ValueError(f'"{ref}" matches {len(rows)} citizens: {names}. Please use the citizen number.')


def service_for(c, p):
    if p.get("service") in SERVICES:
        return p["service"]
    items = {i["type"]: i for i in wallet_of(c["id"])}
    if p.get("doc_type"):
        it = items[p["doc_type"]]
        if it["action"]:
            return it["action"]["service"]
        raise ValueError(f'{c["name"]}\'s {it["label"]} is still valid ({it["days_left"]} days left). Nothing to do.')
    for it in sorted(items.values(), key=lambda i: SEVERITY[i["status"]]):
        if it["action"] and it["status"] in ("expired", "expiring_soon") or \
           (it["status"] == "missing" and it["type"] not in OPTIONAL_DOCS):
            return it["action"]["service"]
    raise ValueError(f'{c["name"]} has nothing that needs attention.')


def citizen_appts(c, service=None):
    rows = [a for a in appointments_all(text=c["national_no"]) if a["citizen_id"] == c["id"]]
    return [a for a in rows if not service or a["service"] == service]


def _fmt_when(starts_at):
    return f'{starts_at[:10]} at {starts_at[11:]}'


def do_send_message(p):
    items = plan_messages(p)
    rows = [dict(national_no=r["national_no"], name=r["name"], label=r["label"], message=t) for r, t in items]
    people = len({r["citizen_id"] for r, _ in items})
    if not items:
        raise ValueError("No citizen matches that filter, so there is nobody to message.")

    def run():
        sent = sum(1 for r, t in items if push(r["citizen_id"], t))
        skipped = len(items) - sent
        return (f"Sent {sent} new message(s)." + (f" {skipped} skipped: they already received the same message today." if skipped else ""))
    return (f"{len(items)} message(s) to {people} citizen(s). Review them, then confirm.",
            [("national_no", "Citizen"), ("name", "Name"), ("label", "Document"), ("message", "Message")], rows, run)


def default_message_for(c):
    for it in sorted(wallet_of(c["id"]), key=lambda i: SEVERITY[i["status"]]):
        if it["status"] in ("expired", "expiring_soon") or (it["status"] == "missing" and it["type"] not in OPTIONAL_DOCS):
            return render(DEFAULT_MSG[it["status"]], dict(name=c["name"], label=it["label"],
                          days_left=it["days_left"], expiry_date=it["expiry_date"]))
    return f'Hello {c["name"].split()[0]}, this is a message from the support team.'


def do_message_citizen(p):
    c = resolve_citizen(p.get("citizen"))
    text = p.get("message") or default_message_for(c)

    def run():
        return (f'Message sent to {c["name"]}.' if push(c["id"], text)
                else "That exact message was already sent to this citizen today.")
    return (f'Message to {c["name"]}. Review it, then confirm.',
            [("national_no", "Citizen"), ("name", "Name"), ("message", "Message")],
            [dict(national_no=c["national_no"], name=c["name"], message=text)], run)


def earliest_slot(service):
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    for s in q("""SELECT s.id, s.starts_at, o.name, o.city, o.services FROM slots s
                  JOIN offices o ON o.id=s.office_id WHERE s.booked_by IS NULL AND s.starts_at > ?
                  ORDER BY s.starts_at""", (now,)):
        if service in s["services"].split(","):
            return s
    return None


def do_book(p):
    c = resolve_citizen(p.get("citizen"))
    svc = service_for(c, p)
    have = citizen_appts(c, svc)
    if have:
        raise ValueError(f'{c["name"]} already has a {SERVICES[svc]["name"]} appointment on {_fmt_when(have[0]["starts_at"])}.')
    slot = earliest_slot(svc)
    if not slot:
        raise ValueError(f'No free slots for {SERVICES[svc]["name"]}.')
    office = f'{slot["name"]}, {slot["city"]}'

    def run():
        changed, _ = ex("UPDATE slots SET booked_by=? WHERE id=? AND booked_by IS NULL", (c["id"], slot["id"]))
        if changed != 1:
            raise ValueError("That slot was just taken. Ask again.")
        ex("INSERT INTO appointments(citizen_id,service,slot_id,created_at) VALUES(?,?,?,?)",
           (c["id"], svc, slot["id"], datetime.now().isoformat(timespec="seconds")))
        push(c["id"], f'An appointment was booked for you: {SERVICES[svc]["name"]} on {_fmt_when(slot["starts_at"])} at {office}.')
        return f'Booked {SERVICES[svc]["name"]} for {c["name"]} on {_fmt_when(slot["starts_at"])}.'
    return (f'Earliest free slot for {c["name"]}. Confirm to book it.',
            [("national_no", "Citizen"), ("name", "Name"), ("service_name", "Service"), ("office", "Office"), ("starts_at", "When")],
            [dict(national_no=c["national_no"], name=c["name"], service_name=SERVICES[svc]["name"], office=office,
                  starts_at=slot["starts_at"])], run)


def do_cancel(p):
    c = resolve_citizen(p.get("citizen"))
    svc = p.get("service") if p.get("service") in SERVICES else None
    appts = citizen_appts(c, svc)
    if not appts:
        raise ValueError(f'{c["name"]} has no booked appointment to cancel.')
    a = appts[0]

    def run():
        rows = q("SELECT slot_id FROM appointments WHERE id=?", (a["id"],))
        if rows:
            ex("UPDATE slots SET booked_by=NULL WHERE id=?", (rows[0]["slot_id"],))
            ex("DELETE FROM appointments WHERE id=?", (a["id"],))
        push(c["id"], f'Your {a["service_name"]} appointment on {_fmt_when(a["starts_at"])} was cancelled. You can book a new one from the Home screen.')
        return f'Cancelled {a["service_name"]} for {c["name"]}.'
    return (f'Cancel this appointment for {c["name"]}?', APPT_COLS[:5], [a], run)


def _add_years(d, n):
    try:
        return d.replace(year=d.year + n)
    except ValueError:
        return d.replace(year=d.year + n, day=28)


def do_complete(p):
    c = resolve_citizen(p.get("citizen"))
    svc = p.get("service") if p.get("service") in SERVICES else None
    if not svc and p.get("doc_type"):
        svc = service_for(c, p)
    if not svc:
        mine = citizen_appts(c)
        if not mine:
            raise ValueError(f'{c["name"]} has no booked appointment. Say which document to process, e.g. "renew his passport".')
        svc = mine[0]["service"]
    dtype = SERVICES[svc]["doc"]
    label = DOC_TYPES[dtype]
    renewing = svc in RENEW_FOR.values()
    years = VALIDITY_YEARS[dtype]
    today = date.today()
    expiry = _add_years(today, years).isoformat() if years else None
    existing = q("SELECT number FROM documents WHERE citizen_id=? AND type=?", (c["id"], dtype))

    def run():
        number = existing[0]["number"] if existing else new_number(dtype, c["id"], random)
        ex("""INSERT INTO documents(citizen_id,type,number,issue_date,expiry_date) VALUES(?,?,?,?,?)
              ON CONFLICT(citizen_id,type) DO UPDATE SET number=excluded.number,
              issue_date=excluded.issue_date, expiry_date=excluded.expiry_date""",
           (c["id"], dtype, number, today.isoformat(), expiry))
        for a in citizen_appts(c, svc):
            ex("DELETE FROM appointments WHERE id=?", (a["id"],))  # slot stays used: the visit happened
        verb = "renewed" if renewing else "issued"
        push(c["id"], f'Your {label} has been {verb}.' + (f' New expiry date: {expiry}.' if expiry else ''))
        return f'{label} {verb} for {c["name"]}.'
    return (f'{"Renew" if renewing else "Issue"} the {label} for {c["name"]} and close their appointment.',
            [("national_no", "Citizen"), ("name", "Name"), ("label", "Document"), ("action", "Action"), ("expiry_date", "New expiry")],
            [dict(national_no=c["national_no"], name=c["name"], label=label, action="Renew" if renewing else "Issue",
                  expiry_date=expiry or "no expiry")], run)


ACTIONS = {"send_message": do_send_message, "message_citizen": do_message_citizen, "book_appointment": do_book,
           "cancel_appointment": do_cancel, "complete_service": do_complete}


def execute(name, params):
    if name not in ACTIONS:
        raise ValueError("Unknown action.")
    p = clean_params(name, params)
    _, _, _, run = ACTIONS[name](p)
    result = run()
    log_activity(name, f"{result} {p}")
    return result


# ====================== planning ======================
PRONOUNS = {"him", "her", "his", "hers", "he", "she"}
CTX_WORDS = {"", "this", "that", "him", "her", "them", "same", "last", "context", "<context>", "this person", "that person"}


def clean_params(tool, p, ctx=None):
    p = p if isinstance(p, dict) else {}
    status = p.get("status") if p.get("status") in STATUSES else None
    dtype = p.get("doc_type") if p.get("doc_type") in DOC_TYPES else None
    service = p.get("service") if p.get("service") in SERVICES else None
    try:
        wd = int(p["within_days"]) if p.get("within_days") is not None else None
        wd = wd if wd and 1 <= wd <= 3650 else None
    except (TypeError, ValueError):
        wd = None
    text = p.get("text")
    text = text.strip()[:60] if isinstance(text, str) and text.strip() else None
    msg = p.get("message")
    msg = msg.strip()[:300] if isinstance(msg, str) and msg.strip() else None
    ref = str(p.get("citizen")).strip() if p.get("citizen") is not None else ""
    if ref.lower() in CTX_WORDS:
        ref = ctx or ""
    ref = ref[:60] or None
    if tool == "query_documents":
        return dict(status=status or "needs_renewal", doc_type=dtype, within_days=wd, text=text)
    if tool == "send_message":
        return dict(status=status or ("expiring_soon" if wd else "needs_renewal"), doc_type=dtype, within_days=wd, message=msg)
    if tool == "message_citizen":
        return dict(citizen=ref, message=msg)
    if tool == "book_appointment":
        return dict(citizen=ref, service=service, doc_type=dtype)
    if tool == "cancel_appointment":
        return dict(citizen=ref, service=service)
    if tool == "complete_service":
        return dict(citizen=ref, service=service, doc_type=dtype)
    if tool == "list_appointments":
        try:
            lim = int(p.get("limit")) if p.get("limit") is not None else 20
        except (TypeError, ValueError):
            lim = 20
        return dict(sort="latest" if p.get("sort") == "latest" else "soonest", limit=max(1, min(lim, 50)),
                    service=service, text=text)
    if tool == "find_citizen":
        return dict(text=text)
    return {}


# ---- rule-based parser (English) ----
NUMWORDS = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
SEND = {"send", "message", "messages", "remind", "reminder", "reminders", "notify", "notification", "tell",
        "text", "email", "warn", "alert", "inform", "contact"}
BOOK = {"book", "schedule", "reserve", "arrange"}
CANCEL = {"cancel"}
COMPLETE = {"complete", "finish", "process", "approve", "finalize", "finalise", "handle", "renew", "renewed", "issue"}
AUD = {"everyone", "everybody", "anyone", "whoever", "whose", "citizens", "people", "users"}
NEAREST = {"nearest", "closest", "soonest", "next", "first", "earliest", "upcoming"}
DOC_WORDS = {"passport": {"passport", "passports"}, "national_id": {"id", "ids", "identity", "national"},
             "birth_certificate": {"birth", "certificate", "certificates"},
             "driver_license": {"license", "licenses", "licence", "licences", "driving", "driver", "drivers"}}
STOP = {"the", "and", "for", "with", "who", "whose", "any", "all", "one", "his", "her", "him", "send", "find", "show",
        "list", "book", "cancel", "tell", "text"}


def _toks(t):
    return re.findall(r"[a-z0-9']+", t.lower())


def _any(toks, words):
    return any(w in toks for w in words)


def step(tool, **params):
    return {"tool": tool, "params": params}


def has_write_verb(text, prev=None):
    toks = _toks(text)
    return _any(toks, SEND | BOOK | CANCEL | COMPLETE) or bool(prev and _any(toks, {"same", "again"}))


def parse_days(t):
    m = re.search(r"\b(\d+|a|one|two|three|four|five|six)\s*(day|days|week|weeks|month|months)\b", t)
    if m:
        n = int(m.group(1)) if m.group(1).isdigit() else NUMWORDS[m.group(1)]
        unit = m.group(2)
        return n * (1 if unit.startswith("day") else 7 if unit.startswith("week") else 30)
    if re.search(r"\b(this|next|coming)\s+month\b", t):
        return 30
    if re.search(r"\b(this|next|coming)\s+week\b", t):
        return 7
    return None


def status_of(toks, t, wd):
    if _any(toks, {"expire", "expires", "expiring", "ending", "ends", "end", "soon"}) or wd:
        return "expiring_soon"
    if _any(toks, {"expired", "overdue", "lapsed"}):
        return "expired"
    if _any(toks, {"renew", "renewal", "renewals"}):
        return "needs_renewal"
    if _any(toks, {"missing", "without", "lacking"}) or re.search(r"(don't|do not|doesn't|does not) have", t):
        return "missing"
    if "valid" in toks:
        return "valid"
    return None


def find_ref(text, ctx):
    toks = _toks(text)
    cits = q("SELECT national_no, name FROM citizens")
    nums = {c["national_no"] for c in cits}
    for tk in toks:
        if tk in nums:
            return tk
    if ctx and (_any(toks, PRONOUNS) or re.search(r"\b(this|that|same)\s+(person|one|citizen|guy)\b", text.lower())):
        return ctx
    for tk in toks:
        if len(tk) >= 3 and tk not in STOP and not tk.isdigit():
            hits = [c for c in cits if tk in {w.lower() for w in c["name"].split()}]
            if len(hits) == 1:
                return hits[0]["national_no"]
    return None


def extract_message(text):
    m = re.search(r'"([^"]{3,300})"|\u201c([^\u201d]{3,300})\u201d', text) or re.search(r"'([^']{8,300})'", text)
    if m:
        return next(g for g in m.groups() if g)
    m = re.search(r"\b(?:saying|says|say)\b[:,]?\s*(.+)$", text, re.I) or re.search(r":\s*(.{5,300})$", text)
    if m:
        return m.group(1).strip()
    m = re.search(r"\b(?:tell|ask)\s+\S+\s+to\s+(.{5,200})$", text, re.I)
    return f"Please {m.group(1).strip().rstrip('.')}." if m else None


def name_after_verb(text):
    m = re.search(r"\b(?:message|tell|text|email|contact|inform|warn|notify|remind|alert|send)\s+(?:a\s+)?(?:message\s+)?(?:to\s+)?([A-Za-z]{3,})",
                  text, re.I)
    if m and m.group(1).lower() not in STOP | {"message", "reminder", "everyone", "them", "something"}:
        return m.group(1)
    return None


def keyword_plan(text, ctx, prev=None):
    toks, t = _toks(text), text.lower()
    if prev and _any(toks, {"same", "again"}) and _any(toks, {"rest", "others", "other", "remaining", "all", "every"}):
        return [step(prev["tool"], **{**prev["params"], "doc_type": None})]  # "do the same for the rest of the documents"
    ref = find_ref(text, ctx)
    aud = _any(toks, AUD)
    dtype = next((k for k, ws in DOC_WORDS.items() if _any(toks, ws)), None)
    if _any(toks, {"rest", "others", "other", "remaining"}) and _any(toks, {"document", "documents", "file", "files", "docs"}):
        dtype = None
    wd = parse_days(t)
    status = status_of(toks, t, wd)
    if ref and not aud:
        if _any(toks, CANCEL):
            return [step("cancel_appointment", citizen=ref)]
        if _any(toks, BOOK):
            return [step("book_appointment", citizen=ref, doc_type=dtype)]
        if _any(toks, SEND):
            return [step("message_citizen", citizen=ref, message=extract_message(text))]
        if _any(toks, COMPLETE):
            return [step("complete_service", citizen=ref, doc_type=dtype)]
    if _any(toks, SEND):
        if aud or status or dtype or wd:
            msg = extract_message(text)
            default = "all" if (aud and msg and not (status or dtype or wd)) else ("expiring_soon" if wd else "needs_renewal")
            return [step("send_message", status=status or default, doc_type=dtype, within_days=wd, message=msg)]
        # No audience was given: aim at one citizen if we can find one. Never broadcast by accident.
        m = re.search(r"\b(\d{3,6})\b", text)
        target = m.group(1) if m else name_after_verb(text)
        if target:
            return [step("message_citizen", citizen=target, message=extract_message(text))]
        return [step("unknown")]
    if _any(toks, {"insight", "insights", "recommend", "recommendation", "recommendations", "advise", "advice",
                   "priority", "priorities", "prioritize", "prioritise"}):
        return [step("insights")]
    if _any(toks, {"stats", "statistics", "summary", "overview", "numbers", "dashboard", "report"}):
        return [step("stats")]
    if _any(toks, {"appointment", "appointments", "booked", "booking", "bookings", "scheduled"}):
        sort = "latest" if _any(toks, {"latest", "last", "furthest"}) else "soonest"
        limit = 20
        m = re.search(r"\b(?:next|first|nearest|closest|soonest)\s+(\d+)\b", t)
        if m:
            limit = int(m.group(1))
        elif _any(toks, NEAREST) and "appointments" not in toks:
            limit = 1
        return [step("list_appointments", sort=sort, limit=limit, text=ref)]
    if _any(toks, NEAREST) and _any(toks, {"booked", "booking"}):
        return [step("list_appointments", sort="soonest", limit=1)]
    if ref and not status and not dtype:
        return [step("find_citizen", text=ref)]
    if _any(toks, {"find", "search", "lookup"}) and not status and not dtype:
        rest = re.sub(r"\b(find|search|look\s?up|for|citizen|person|me|the|a|an)\b", "", t).strip()
        return [step("find_citizen", text=rest or None)]
    if status or dtype or _any(toks, {"document", "documents", "docs", "files", "file"}):
        return [step("query_documents", status=status or "all", doc_type=dtype, within_days=wd)]
    return [step("unknown")]


PLANNER_PROMPT = """You turn a back-office developer's request into a JSON plan for a citizen documents system.
Reply with JSON only: {"steps":[{"tool":"...","params":{...}}]} with 1 to 5 steps.
Read-only tools:
- query_documents {status: expired|expiring_soon|needs_renewal|missing|valid|all, doc_type: national_id|passport|birth_certificate|driver_license|null, within_days: integer|null, text: string|null}
- list_appointments {sort: soonest|latest, limit: integer, service: null}
- find_citizen {text: name or citizen number}
- stats {}
- insights {}
Tools that change data (the developer confirms before they run):
- send_message {status, doc_type, within_days, message}: message every citizen matching the filter. "message" is optional custom text with placeholders {name} {document} {days} {date}. Omit it for the standard reminder.
- message_citizen {citizen: number or name, message}
- book_appointment {citizen, service: passport_renew|passport_issue|id_renew|id_issue|birth_cert_issue|license_renew|license_issue|null, doc_type}
- cancel_appointment {citizen, service}
- complete_service {citizen, service, doc_type}: finish a renewal or issuance after the appointment
- unknown {}
Rules: "needs renewal" means expired or expiring soon. For "all documents" or "the rest of the documents" use doc_type null. "ending in one month" means status expiring_soon and within_days 30. If the request says him, her or this person, use the citizen from Context.
Examples:
"remind everyone whose passport ends within a month to book an appointment to renew it" -> {"steps":[{"tool":"send_message","params":{"status":"expiring_soon","doc_type":"passport","within_days":30}}]}
"send everyone with an expired license a reminder" -> {"steps":[{"tool":"send_message","params":{"status":"expired","doc_type":"driver_license"}}]}
"who has the nearest appointment?" -> {"steps":[{"tool":"list_appointments","params":{"sort":"soonest","limit":1}}]}
"renew his passport" -> {"steps":[{"tool":"complete_service","params":{"citizen":"Context","doc_type":"passport"}}]}
"tell 1004 to bring two photos" -> {"steps":[{"tool":"message_citizen","params":{"citizen":"1004","message":"Please bring two photos."}}]}"""


def ai_plan(text, ctx, prev=None):
    user = text[:400] + (f"\nContext: the last citizen discussed is {ctx}." if ctx else "\nContext: none.")
    if prev:
        user += f'\nPrevious plan: {{"tool":"{prev["tool"]}","params":{prev["params"]}}} (if the request says "the same" or "the rest", reuse it and change only what is asked).'
    out = ai._chat(ai.TEXT_MODEL, [{"role": "system", "content": PLANNER_PROMPT},
                                   {"role": "user", "content": user}], fmt="json", timeout=120)
    data = ai._parse_json(out)
    raw = data.get("steps") if isinstance(data.get("steps"), list) else [data]
    steps = []
    for s in raw[:5]:
        if isinstance(s, dict) and s.get("tool") in (READ_TOOLS | WRITE_TOOLS):
            steps.append(step(s["tool"], **(s.get("params") if isinstance(s.get("params"), dict) else {})))
    if not has_write_verb(text, prev):  # the model may not change data unless the request clearly asks to
        steps = [s for s in steps if s["tool"] in READ_TOOLS]
    if not steps:
        raise ai.AIError("no usable plan")
    return steps


def make_plan(text, ctx, prev=None):
    source, steps = "rules", None
    if USE_AI:
        try:
            steps, source = ai_plan(text, ctx, prev), "ai"
        except ai.AIError:
            steps = None
    if not steps:
        steps, source = keyword_plan(text, ctx, prev), "rules"
    return [dict(tool=s["tool"], params=clean_params(s["tool"], s["params"], ctx)) for s in steps], source


# ====================== running ======================
def describe(p):
    phrase = {"expired": "that are expired", "expiring_soon": "expiring soon", "needs_renewal": "that need renewal",
              "missing": "that are missing", "valid": "that are valid", "all": ""}.get(p.get("status"), "")
    bits = [phrase]
    if p.get("doc_type"):
        bits.append(f'({DOC_TYPES[p["doc_type"]]})')
    if p.get("within_days"):
        bits.append(f'within {p["within_days"]} days')
    return " ".join(b for b in bits if b)


def insights_text():
    o = overview()["totals"]
    facts = (f"expired documents: {o['expired']}, expiring soon: {o['expiring_soon']}, missing essential documents: "
             f"{o['missing']}, booked appointments: {o['appointments']}, free slots: {o['free_slots']}, citizens: {o['citizens']}")
    try:
        return ai._chat(ai.TEXT_MODEL, [
            {"role": "system", "content": "You analyse a government documents system. Write 3 short recommendations in English, "
                                          "in priority order, using only the numbers given. Do not invent numbers."},
            {"role": "user", "content": facts}], timeout=120).strip()
    except ai.AIError:
        return (f"1) Handle the expired documents first ({o['expired']}). 2) Send reminders to people whose documents expire "
                f"soon ({o['expiring_soon']}). 3) Check that the free slots ({o['free_slots']}) cover the booked appointments ({o['appointments']}).")


def confirm_label(tool, rows, p):
    if tool == "send_message":
        return f"Confirm: send {len(rows)} message(s)"
    if tool == "message_citizen":
        return "Confirm: send message"
    if tool == "book_appointment":
        return "Confirm: book appointment"
    if tool == "cancel_appointment":
        return "Confirm: cancel appointment"
    return f'Confirm: {rows[0]["action"].lower()} document' if rows else "Confirm"


def run_step(tool, p):
    res = dict(tool=tool, params=p, title=TOOL_TITLES.get(tool, tool), summary="", columns=[], rows=[], pending=None, error=False)
    try:
        if tool == "query_documents":
            rows = query_documents(**p)
            n = len(rows)
            res.update(columns=DOC_COLS, rows=rows,
                       summary=(f"Found {n} document{'s' if n != 1 else ''} {describe(p)}".strip() if n
                                else f"No documents {describe(p)}".strip()))
        elif tool == "list_appointments":
            rows = appointments_all(p["sort"], p["limit"], p["service"], p.get("text"))
            what = "Soonest" if p["sort"] == "soonest" else "Latest"
            res.update(columns=APPT_COLS, rows=rows,
                       summary=(f"{what} {len(rows)} appointment{'s' if len(rows) != 1 else ''}." if rows else "No booked appointments."))
        elif tool == "find_citizen":
            t = (p.get("text") or "").lower()
            rows = [c for c in citizens_summary() if t and (t in c["national_no"] or t in c["name"].lower())]
            res.update(columns=[("national_no", "Citizen"), ("name", "Name"), ("expired", "Expired"), ("expiring", "Expiring"),
                                ("missing", "Missing"), ("appointments", "Appointments")], rows=rows,
                       summary=f"Found {len(rows)} citizen(s)." if rows else "No citizen matches that name or number.")
        elif tool == "stats":
            o = overview()
            t = o["totals"]
            res.update(summary=(f"{t['citizens']} citizens · {t['expired']} expired · {t['expiring_soon']} expiring soon · "
                                f"{t['missing']} essential documents missing · {t['appointments']} appointments · {t['free_slots']} free slots."),
                       columns=[("label", "Document"), ("valid", "Valid"), ("expiring_soon", "Expiring"),
                                ("expired", "Expired"), ("missing", "Missing")], rows=o["by_type"])
        elif tool == "insights":
            res.update(summary=insights_text(), columns=DOC_COLS, rows=query_documents("needs_renewal")[:8])
        elif tool in ACTIONS:
            summary, cols, rows, _ = ACTIONS[tool](p)
            res.update(summary=summary, columns=cols, rows=rows,
                       pending=dict(name=tool, params=p, label=confirm_label(tool, rows, p)))
        else:
            res["summary"] = ('I could not understand that, or it did not say who to act on. Try: "show expired passports", "who has the nearest appointment?", '
                              '"remind everyone whose passport expires within a month to renew it".')
    except ValueError as e:
        res.update(summary=str(e), error=True)
    return res


def ask(text, ctx=None, prev=None):
    steps, source = make_plan(text, ctx, prev if isinstance(prev, dict) and prev.get("tool") in WRITE_TOOLS else None)
    results, new_ctx = [], ctx
    new_prev = prev
    for s in steps:
        r = run_step(s["tool"], s["params"])
        results.append(r)
        people = {x["national_no"] for x in r["rows"] if isinstance(x, dict) and "national_no" in x}
        if len(people) == 1:
            new_ctx = next(iter(people))
        if s["tool"] in WRITE_TOOLS and not r["error"]:
            new_prev = dict(tool=s["tool"], params=s["params"])
    return dict(source=source, steps=results, context_citizen=new_ctx, context_plan=new_prev)
