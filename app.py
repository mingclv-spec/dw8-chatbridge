import os
import secrets
import hashlib
import hmac
import sqlite3
from contextlib import contextmanager
from fastapi import FastAPI, HTTPException, Header, BackgroundTasks
from pydantic import BaseModel, Field
from typing import Literal

from whatsapp import notify
from ai_support import answer

app = FastAPI(title="DW8 ChatBridge")
BRANDS = ("ultraai", "xmodel", "dw8")

@contextmanager
def db():
    conn = sqlite3.connect(os.environ.get("CHATBRIDGE_DB", "chatbridge.db"), timeout=10)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, brand TEXT NOT NULL, token_hash TEXT NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, conversation TEXT NOT NULL REFERENCES conversations(id), sender TEXT NOT NULL, body TEXT NOT NULL)")
        yield conn
        conn.commit()
    finally:
        conn.close()

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

class Start(BaseModel):
    brand: Literal["ultraai", "xmodel", "dw8"]

class Message(BaseModel):
    body: str = Field(min_length=1, max_length=4000)

def authorize(conn, cid, token):
    row = conn.execute("SELECT token_hash FROM conversations WHERE id=?", (cid,)).fetchone()
    if not row or not hmac.compare_digest(row[0], digest(token or "")):
        raise HTTPException(404, "Conversation not found")

@app.get("/health")
def health():
    return {"ok": True}

@app.post("/v1/conversations", status_code=201)
def start(data: Start):
    cid, token = secrets.token_hex(16), secrets.token_urlsafe(32)
    with db() as c:
        c.execute("INSERT INTO conversations VALUES (?,?,?)", (cid, data.brand, digest(token)))
    return {"id": cid, "token": token}

@app.post("/v1/conversations/{cid}/messages", status_code=201)
def send(cid: str, data: Message, background_tasks: BackgroundTasks, x_chat_token: str = Header(default="")):
    with db() as c:
        authorize(c, cid, x_chat_token)
        brand = c.execute("SELECT brand FROM conversations WHERE id=?", (cid,)).fetchone()[0]
        message_id = c.execute("INSERT INTO messages(conversation,sender,body) VALUES (?,?,?)", (cid,"customer",data.body)).lastrowid
    background_tasks.add_task(respond, brand, cid, message_id, data.body)
    return {"ok": True}

def respond(brand, cid, message_id, question):
    with db() as c:
        human = c.execute("SELECT 1 FROM messages WHERE conversation=? AND sender='operator' LIMIT 1", (cid,)).fetchone()
    result = None if human else answer(brand, question)
    if result:
        with db() as c:
            c.execute("BEGIN IMMEDIATE")
            latest = c.execute("SELECT id FROM messages WHERE conversation=? ORDER BY id DESC LIMIT 1", (cid,)).fetchone()
            human = c.execute("SELECT 1 FROM messages WHERE conversation=? AND sender='operator' LIMIT 1", (cid,)).fetchone()
            if not human and latest and latest[0] == message_id:
                c.execute("INSERT INTO messages(conversation,sender,body) VALUES (?,?,?)", (cid,"ai",result))
                return
    notify(brand, cid)

@app.get("/v1/conversations/{cid}/messages")
def messages(cid: str, after: int = 0, x_chat_token: str = Header(default="")):
    with db() as c:
        authorize(c, cid, x_chat_token)
        rows = c.execute("SELECT id,sender,body FROM messages WHERE conversation=? AND id>? ORDER BY id LIMIT 100", (cid,after)).fetchall()
    return [{"id":r[0],"sender":r[1],"body":r[2]} for r in rows]

@app.post("/v1/operator/{cid}/reply", status_code=201)
def reply(cid: str, data: Message, x_operator_token: str = Header(default="")):
    expected = os.environ.get("CHATBRIDGE_OPERATOR_TOKEN","")
    if len(expected)<32 or not hmac.compare_digest(digest(expected),digest(x_operator_token)):
        raise HTTPException(403,"Forbidden")
    with db() as c:
        if not c.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
            raise HTTPException(404,"Conversation not found")
        c.execute("INSERT INTO messages(conversation,sender,body) VALUES (?,?,?)", (cid,"operator",data.body))
    return {"ok":True}

from pathlib import Path
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

STATIC = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")

@app.get("/chat")
def chat():
    origins = os.environ.get("CHATBRIDGE_FRAME_ORIGINS",
        "https://ultraai.dw8solutions.com.au https://xmodel.cc https://dw8solutions.com.au")
    return FileResponse(STATIC / "chat.html", headers={
        "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'self' " + origins,
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer"})


# WhatsApp operator replies: reply <conversation-id> <message>
import json
import re
from fastapi import Request
from fastapi.responses import PlainTextResponse

@app.get("/webhooks/whatsapp")
def verify_whatsapp(request: Request):
    q = request.query_params
    expected = os.getenv("WA_VERIFY_TOKEN", "")
    if not expected or q.get("hub.mode") != "subscribe" or not hmac.compare_digest(digest(expected), digest(q.get("hub.verify_token", ""))):
        raise HTTPException(403, "Forbidden")
    return PlainTextResponse(q.get("hub.challenge", ""))

@app.post("/webhooks/whatsapp")
async def whatsapp_reply(request: Request):
    secret = os.getenv("WA_APP_SECRET", "")
    operator = os.getenv("WA_OPERATOR_NUMBER", "")
    phone_id = os.getenv("WA_PHONE_NUMBER_ID", "")
    if not all((secret, operator, phone_id)):
        raise HTTPException(503, "Not configured")
    raw = await request.body()
    if len(raw) > 1048576:
        raise HTTPException(413, "Payload too large")
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, request.headers.get("X-Hub-Signature-256", "")):
        raise HTTPException(403, "Invalid signature")
    try:
        payload = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "Invalid JSON")
    if payload.get("object") != "whatsapp_business_account":
        return {"ok": True}
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS wa_received (id TEXT PRIMARY KEY)")
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                if change.get("field") != "messages":
                    continue
                value = change.get("value", {})
                if value.get("metadata", {}).get("phone_number_id") != phone_id:
                    continue
                for msg in value.get("messages", []):
                    if msg.get("from") != operator or msg.get("type") != "text":
                        continue
                    mid = msg.get("id")
                    body = msg.get("text", {}).get("body", "")
                    match = re.fullmatch(r"reply\s+([0-9a-f]{32})\s+(.+)", body.strip(), re.I | re.S)
                    if not mid or not match:
                        continue
                    cid, reply_body = match.group(1).lower(), match.group(2).strip()
                    if not 1 <= len(reply_body) <= 4000:
                        continue
                    if not c.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
                        continue
                    inserted = c.execute("INSERT OR IGNORE INTO wa_received VALUES (?)", (mid,))
                    if inserted.rowcount:
                        c.execute("INSERT INTO messages(conversation,sender,body) VALUES (?,?,?)", (cid, "operator", reply_body))
    return {"ok": True}
