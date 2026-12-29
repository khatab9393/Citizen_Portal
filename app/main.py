import hmac
import os
import re
import secrets
from contextlib import asynccontextmanager
from datetime import date, datetime

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import ai, devtools
from .db import DB_PATH, ex, init_db, q
from .seed import seed
from .services import DOC_TYPES, OPTIONAL_DOCS, SERVICES, build_wallet, wallet_summary

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEV_USER = os.environ.get("DEV_USER", "developer")
DEV_PASSWORD = os.environ.get("DEV_PASSWORD", "dev1234")
SESSIONS = {}  # token -> {"role": "citizen"|"dev", "cid": int, "by_dev": bool}


@asynccontextmanager
async def lifespan(app):
    if not os.path.exists(DB_PATH):
        seed()
    init_db()
    yield


app = FastAPI(title="Citizen Portal", lifespan=lifespan)


# ---------------- sessions & roles ----------------
def session(x_token: str = Header(default="")):
    s = SESSIONS.get(x_token)
    if not s:
        raise HTTPException(401, "Please sign in")
    return s


def current(s=Depends(session)):
    if s["role"] != "citizen":
        raise HTTPException(403, "This page is for citizens only")
    return s["cid"]


def require_dev(s=Depends(session)):
    if s["role"] != "dev":
        raise HTTPException(403, "This page is for developers only")
    return s


def new_session(**data):
    token = secrets.token_hex(16)
    SESSIONS[token] = data
    return token


class Login(BaseModel):
    national_no: str
    pin: str


@app.post("/api/login")
def login(body: Login):
    rows = q("SELECT * FROM citizens WHERE national_no=?", (body.national_no.strip(),))
    if not rows or not hmac.compare_digest(rows[0]["pin"], body.pin):
        raise HTTPException(401, "Wrong citizen number or PIN")
    return {"token": new_session(role="citizen", cid=rows[0]["id"])}


class DevLogin(BaseModel):
    username: str
    password: str


@app.post("/api/dev/login")
def dev_login(body: DevLogin):
    ok = hmac.compare_digest(body.username, DEV_USER) and hmac.compare_digest(body.password, DEV_PASSWORD)
    if not ok:
        raise HTTPException(401, "Wrong developer username or password")
    return {"token": new_session(role="dev")}


@app.get("/api/session")
def whoami(s=Depends(session)):
    if s["role"] == "dev":
        return {"role": "dev", "name": "Developer"}
    c = q("SELECT name FROM citizens WHERE id=?", (s["cid"],))[0]
    return {"role": "citizen", "name": c["name"], "by_dev": bool(s.get("by_dev"))}


# ---------------- citizen side ----------------
def get_wallet(cid):
    return devtools.wallet_of(cid)


def appointments_of(cid):
    rows = q("""SELECT a.id, a.service, s.starts_at, o.name, o.city
                FROM appointments a JOIN slots s ON s.id=a.slot_id JOIN offices o ON o.id=s.office_id
                WHERE a.citizen_id=? ORDER BY s.starts_at""", (cid,))
    for r in rows:
        r["service_name"] = SERVICES[r["service"]]["name"]
        r["needs"] = SERVICES[r["service"]]["needs"]
    return rows


@app.get("/api/home")
def home(cid: int = Depends(current)):
    c = q("SELECT national_no, name FROM citizens WHERE id=?", (cid,))[0]
    docs = get_wallet(cid)
    appts = appointments_of(cid)
    booked = {a["service"]: a for a in appts}
    for d in docs:
        d["appointment"] = booked.get(d["action"]["service"]) if d["action"] else None
    order = {"expired": 0, "expiring_soon": 1, "missing": 2}
    attention = sorted(
        [d for d in docs if d["status"] in ("expired", "expiring_soon")
         or (d["status"] == "missing" and d["type"] not in OPTIONAL_DOCS)],
        key=lambda d: order[d["status"]])
    msgs = q("SELECT id, message, created_at, read FROM notifications WHERE citizen_id=? ORDER BY id DESC LIMIT 60", (cid,))
    return {"citizen": c, "documents": docs, "attention": attention, "appointments": appts,
            "messages": msgs, "unread": sum(1 for m in msgs if not m["read"])}


@app.post("/api/messages/read")
def read_messages(cid: int = Depends(current)):
    ex("UPDATE notifications SET read=1 WHERE citizen_id=?", (cid,))
    return {"ok": True}


@app.get("/api/slots")
def slots(service: str, cid: int = Depends(current)):
    if service not in SERVICES:
        raise HTTPException(400, "Unknown service")
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    rows = q("""SELECT s.id, s.starts_at, o.id AS office_id, o.name, o.city, o.services
                FROM slots s JOIN offices o ON o.id = s.office_id
                WHERE s.booked_by IS NULL AND s.starts_at > ?
                ORDER BY s.starts_at""", (now,))
    out = [{k: r[k] for k in ("id", "starts_at", "office_id", "name", "city")}
           for r in rows if service in r["services"].split(",")]
    return out[:120]


class Book(BaseModel):
    slot_id: int
    service: str


@app.post("/api/appointments")
def book(body: Book, cid: int = Depends(current)):
    if body.service not in SERVICES:
        raise HTTPException(400, "Unknown service")
    if q("SELECT id FROM appointments WHERE citizen_id=? AND service=?", (cid, body.service)):
        raise HTTPException(409, "You already have an appointment for this service")
    slot = q("""SELECT s.id, o.services FROM slots s JOIN offices o ON o.id=s.office_id WHERE s.id=?""", (body.slot_id,))
    if not slot or body.service not in slot[0]["services"].split(","):
        raise HTTPException(400, "This time slot does not fit the service")
    changed, _ = ex("UPDATE slots SET booked_by=? WHERE id=? AND booked_by IS NULL", (cid, body.slot_id))
    if changed != 1:
        raise HTTPException(409, "That time was just taken. Please pick another")
    _, aid = ex("INSERT INTO appointments(citizen_id,service,slot_id,created_at) VALUES(?,?,?,?)",
                (cid, body.service, body.slot_id, datetime.now().isoformat(timespec="seconds")))
    return {"id": aid}


@app.delete("/api/appointments/{aid}")
def cancel(aid: int, cid: int = Depends(current)):
    rows = q("SELECT slot_id FROM appointments WHERE id=? AND citizen_id=?", (aid, cid))
    if not rows:
        raise HTTPException(404, "Appointment not found")
    ex("UPDATE slots SET booked_by=NULL WHERE id=?", (rows[0]["slot_id"],))
    ex("DELETE FROM appointments WHERE id=?", (aid,))
    return {"ok": True}


def _words(s):
    return set(re.findall(r"\w+", (s or "").lower()))


@app.post("/api/scan")
async def scan(file: UploadFile = File(...), cid: int = Depends(current)):
    data = await file.read()
    if not data or len(data) > 10_000_000:
        raise HTTPException(400, "The image is empty or too large (max 10 MB)")
    try:
        result = ai.extract_document(data)
    except ai.AIError as e:
        raise HTTPException(503, str(e))
    c = q("SELECT name FROM citizens WHERE id=?", (cid,))[0]
    ext = _words(result["full_name"])
    result["name_match"] = len(ext & _words(c["name"])) >= 2 if ext else None  # code checks, not the AI
    return result


class DocIn(BaseModel):
    type: str
    number: str
    issue_date: str | None = None
    expiry_date: str | None = None


@app.post("/api/documents")
def save_document(body: DocIn, cid: int = Depends(current)):
    if body.type not in DOC_TYPES:
        raise HTTPException(400, "Unknown document type")
    for d in (body.issue_date, body.expiry_date):
        if d:
            try:
                date.fromisoformat(d)
            except ValueError:
                raise HTTPException(400, "Dates must look like YYYY-MM-DD")
    if not body.number.strip():
        raise HTTPException(400, "The document number is required")
    ex("""INSERT INTO documents(citizen_id,type,number,issue_date,expiry_date) VALUES(?,?,?,?,?)
          ON CONFLICT(citizen_id,type) DO UPDATE SET number=excluded.number,
          issue_date=excluded.issue_date, expiry_date=excluded.expiry_date""",
       (cid, body.type, body.number.strip(), body.issue_date or None, body.expiry_date or None))
    return {"ok": True}


class ChatIn(BaseModel):
    message: str
    history: list[dict] = []


@app.post("/api/chat")
def chat(body: ChatIn, cid: int = Depends(current)):
    if not body.message.strip():
        raise HTTPException(400, "Type your question")
    try:
        reply = ai.chat(body.message, body.history, wallet_summary(get_wallet(cid)))
    except ai.AIError as e:
        raise HTTPException(503, str(e))
    return {"reply": reply}


# ---------------- developer side ----------------
@app.get("/api/dev/overview")
def dev_overview(s=Depends(require_dev)):
    return devtools.overview()


@app.get("/api/dev/documents")
def dev_documents(status: str = "needs_renewal", doc_type: str = "", text: str = "", s=Depends(require_dev)):
    p = devtools.clean_params("query_documents", dict(status=status, doc_type=doc_type or None, text=text or None))
    return {"columns": devtools.DOC_COLS, "rows": devtools.query_documents(**p)}


@app.get("/api/dev/citizens")
def dev_citizens(s=Depends(require_dev)):
    return devtools.citizens_summary()


@app.get("/api/dev/citizens/{national_no}")
def dev_citizen(national_no: str, s=Depends(require_dev)):
    rows = q("SELECT * FROM citizens WHERE national_no=?", (national_no,))
    if not rows:
        raise HTTPException(404, "Citizen not found")
    c = rows[0]
    return {"citizen": {k: c[k] for k in ("national_no", "name", "birth_date")},
            "documents": get_wallet(c["id"]), "appointments": appointments_of(c["id"]),
            "messages": q("SELECT message, created_at, read FROM notifications WHERE citizen_id=? ORDER BY id DESC LIMIT 10", (c["id"],))}


@app.get("/api/dev/appointments")
def dev_appointments(s=Depends(require_dev)):
    return devtools.appointments_all()


@app.get("/api/dev/activity")
def dev_activity(s=Depends(require_dev)):
    return devtools.recent_activity()


class Ask(BaseModel):
    message: str
    context_citizen: str | None = None
    context_plan: dict | None = None


@app.post("/api/dev/ask")
def dev_ask(body: Ask, s=Depends(require_dev)):
    if not body.message.strip():
        raise HTTPException(400, "Type your request")
    return devtools.ask(body.message, body.context_citizen, body.context_plan)


class Action(BaseModel):
    name: str
    params: dict = {}


@app.post("/api/dev/action")
def dev_action(body: Action, s=Depends(require_dev)):
    if body.name == "reset_data":
        seed()
        init_db()
        return {"ok": True, "message": "Data was reset to the starting set of 30 citizens"}
    try:
        return {"ok": True, "message": devtools.execute(body.name, body.params)}
    except ValueError as e:
        raise HTTPException(400, str(e))


class Impersonate(BaseModel):
    national_no: str


@app.post("/api/dev/impersonate")
def dev_impersonate(body: Impersonate, s=Depends(require_dev)):
    rows = q("SELECT id, name FROM citizens WHERE national_no=?", (body.national_no,))
    if not rows:
        raise HTTPException(404, "Citizen not found")
    return {"token": new_session(role="citizen", cid=rows[0]["id"], by_dev=True), "name": rows[0]["name"]}


@app.get("/api/ai-status")
def ai_status():
    return {"vl_model": ai.VL_MODEL, "text_model": ai.TEXT_MODEL, "dev_ai": devtools.USE_AI}


@app.get("/")
def index():
    return FileResponse(os.path.join(BASE, "static", "index.html"))


app.mount("/static", StaticFiles(directory=os.path.join(BASE, "static")), name="static")
