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
        c.execute("INSERT INTO messages(conversation,sender,body) VALUES (?,?,?)", (cid,"customer",data.body))
    background_tasks.add_task(notify, brand, cid)
    return {"ok": True}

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
