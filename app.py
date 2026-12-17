import os
import secrets
import hashlib
import hmac
import ipaddress
import sqlite3
import time
from contextlib import contextmanager
from fastapi import FastAPI, HTTPException, Header, BackgroundTasks, Request
from pydantic import BaseModel, Field
from typing import Literal

from notifier import notify
from ai_support import answer

app = FastAPI(title="DW8 ChatBridge", docs_url=None, redoc_url=None, openapi_url=None)
BRANDS = ("ultraai", "xmodel", "dw8")

@contextmanager
def db():
    conn = sqlite3.connect(os.environ.get("CHATBRIDGE_DB", "chatbridge.db"), timeout=10)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("CREATE TABLE IF NOT EXISTS conversations (id TEXT PRIMARY KEY, brand TEXT NOT NULL, token_hash TEXT NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, conversation TEXT NOT NULL REFERENCES conversations(id), sender TEXT NOT NULL, body TEXT NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS chat_modes (conversation TEXT PRIMARY KEY REFERENCES conversations(id), mode TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0)")
        conn.execute("CREATE TABLE IF NOT EXISTS rate_limits (scope TEXT, bucket INTEGER, count INTEGER NOT NULL, PRIMARY KEY(scope,bucket))")
        conn.execute("CREATE INDEX IF NOT EXISTS messages_conversation_id ON messages(conversation,id)")
        conn.execute("CREATE TABLE IF NOT EXISTS notification_queue (id INTEGER PRIMARY KEY, brand TEXT NOT NULL, conversation TEXT NOT NULL REFERENCES conversations(id), attempts INTEGER NOT NULL DEFAULT 0, due INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'pending', context TEXT NOT NULL DEFAULT '')")
        # Databases created before alerts carried the customer's line.
        try:
            conn.execute("ALTER TABLE notification_queue ADD COLUMN context TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError:
            pass
        conn.execute("CREATE TABLE IF NOT EXISTS operator_audit (id INTEGER PRIMARY KEY, conversation TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL, previous_mode TEXT NOT NULL, new_mode TEXT NOT NULL, created_at INTEGER NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS operator_commands (id TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE IF NOT EXISTS telegram_alerts (message_id INTEGER PRIMARY KEY, conversation TEXT NOT NULL, created INTEGER NOT NULL)")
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

def client_ip(request):
    """The address rate limits are keyed on.

    Behind the Cloudflare tunnel every request arrives from cloudflared on
    loopback, so without this all visitors share one bucket. Cloudflare's edge
    sets CF-Connecting-IP to the visitor's address and cloudflared forwards it.
    The header is honoured only when CHATBRIDGE_TRUST_CF_HEADER=1 and the
    connection itself came from loopback (cloudflared on this host); anyone
    connecting directly cannot choose their own bucket. Malformed values are
    ignored. uvicorn keeps --no-proxy-headers, so X-Forwarded-For is never used.
    """
    peer = request.client.host if request.client else "unknown"
    if os.getenv("CHATBRIDGE_TRUST_CF_HEADER", "") != "1" or peer not in ("127.0.0.1", "::1"):
        return peer
    supplied = request.headers.get("CF-Connecting-IP", "").strip()
    try:
        return str(ipaddress.ip_address(supplied))
    except ValueError:
        return peer

@app.get("/health")
def health():
    return {"ok": True}

@app.post("/v1/conversations", status_code=201)
def start(data: Start, request: Request):
    limit("start:"+digest(client_ip(request)), 10, 60)
    cid, token = secrets.token_hex(16), secrets.token_urlsafe(32)
    with db() as c:
        c.execute("INSERT INTO conversations VALUES (?,?,?)", (cid, data.brand, digest(token)))
    return {"id": cid, "token": token}

@app.post("/v1/conversations/{cid}/messages", status_code=201)
def send(cid: str, data: Message, background_tasks: BackgroundTasks, x_chat_token: str = Header(default="")):
    with db() as c:
        authorize(c, cid, x_chat_token)
    limit("send:"+cid, 12, 60)
    limit("global-send", 120, 60)
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if mode(c, cid)[0] == "closed":
            raise HTTPException(409, "Conversation closed")
        brand = c.execute("SELECT brand FROM conversations WHERE id=?", (cid,)).fetchone()[0]
        message_id = c.execute("INSERT INTO messages(conversation,sender,body) VALUES (?,?,?)", (cid,"customer",data.body)).lastrowid
    background_tasks.add_task(respond, brand, cid, message_id, data.body)
    return {"ok": True}

def mode(c, cid):
    row = c.execute("SELECT mode,revision FROM chat_modes WHERE conversation=?", (cid,)).fetchone()
    if row:
        return row
    human = c.execute("SELECT 1 FROM messages WHERE conversation=? AND sender='operator' LIMIT 1", (cid,)).fetchone()
    return ("human" if human else "ai", 0)

def set_mode(c, cid, value, actor=None, action="mode_change"):
    previous = mode(c,cid)[0]
    if actor:
        c.execute("INSERT INTO operator_audit(conversation,actor,action,previous_mode,new_mode,created_at) VALUES (?,?,?,?,?,?)",(cid,actor,action,previous,value,int(time.time())))
    c.execute("INSERT INTO chat_modes VALUES (?,?,1) ON CONFLICT(conversation) DO UPDATE SET mode=excluded.mode,revision=chat_modes.revision+1", (cid,value))

def apply_mode_command(c, cid, action, update_id, actor):
    """takeover/ai/close for a known conversation."""
    if not c.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
        return False
    if not c.execute("INSERT OR IGNORE INTO operator_commands VALUES (?)", (update_id,)).rowcount:
        return False
    set_mode(c, cid, {"takeover":"human","ai":"ai","close":"closed"}[action], actor, action)
    return True

def apply_reply(c, cid, body, update_id, actor):
    """Post an operator answer to a known conversation."""
    body = (body or "").strip()
    if not 1 <= len(body) <= 4000:
        return False
    if not c.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
        return False
    if mode(c, cid)[0] == "closed":
        return False
    if not c.execute("INSERT OR IGNORE INTO operator_commands VALUES (?)", (update_id,)).rowcount:
        return False
    set_mode(c, cid, "human", actor, "reply")
    c.execute("INSERT INTO messages(conversation,sender,body) VALUES (?,?,?)", (cid, "operator", body))
    return True

def apply_operator_command(c, body, update_id, actor):
    """Apply one operator command, whichever chat channel delivered it.

    Returns True only when a command for a live conversation was applied.
    update_id is the channel's own message/update id, recorded so a redelivered
    webhook cannot post the same operator reply twice.
    """
    if not update_id or not body:
        return False
    body = body.strip()
    command = re.fullmatch(r"(takeover|ai|close)\s+([0-9a-f]{32})", body, re.I)
    if command:
        return apply_mode_command(c, command.group(2).lower(), command.group(1).lower(), update_id, actor)
    match = re.fullmatch(r"reply\s+([0-9a-f]{32})\s+(.+)", body, re.I | re.S)
    if not match:
        return False
    return apply_reply(c, match.group(1).lower(), match.group(2), update_id, actor)

def apply_quoted_telegram(c, cid, body, update_id, actor):
    """Apply a message the operator sent as a reply to an alert.

    Telegram hands back the quoted message, which we stored when the alert went
    out, so the whole text is the answer — no conversation id to type. The four
    command words still work, so a quoted "takeover" takes over.
    """
    body = (body or "").strip()
    command = re.fullmatch(r"(takeover|ai|close)", body, re.I)
    if command:
        return apply_mode_command(c, cid, command.group(1).lower(), update_id, actor)
    return apply_reply(c, cid, body, update_id, actor)

def respond(brand, cid, message_id, question):
    with db() as c:
        initial = mode(c,cid)
    if initial[0] == "closed":
        return
    result = answer(brand, question) if initial[0] == "ai" else None
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        current = mode(c,cid)
        if current != initial or current[0] == "closed":
            return
        latest = c.execute("SELECT id FROM messages WHERE conversation=? ORDER BY id DESC LIMIT 1", (cid,)).fetchone()
        if not latest or latest[0] != message_id:
            return
        if result:
            c.execute("INSERT INTO messages(conversation,sender,body) VALUES (?,?,?)", (cid,"ai",result))
            return
        if current[0] == "ai":
            set_mode(c,cid,"waiting")
            c.execute("INSERT INTO messages(conversation,sender,body) VALUES (?,?,?)", (cid,"system","已请求人工客服。" if brand=="xmodel" else "Human support requested."))
        c.execute("INSERT INTO notification_queue(brand,conversation,due,context) VALUES (?,?,?,?)",(brand,cid,int(time.time()),question[:500]))

class ModeChange(BaseModel):
    mode: Literal["ai","waiting","human","closed"]

@app.post("/v1/operator/{cid}/mode")
def change_mode(cid: str, data: ModeChange, x_operator_token: str = Header(default="")):
    expected = os.environ.get("CHATBRIDGE_OPERATOR_TOKEN","")
    if len(expected)<32 or not hmac.compare_digest(digest(expected),digest(x_operator_token)):
        raise HTTPException(403,"Forbidden")
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        if not c.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
            raise HTTPException(404,"Conversation not found")
        set_mode(c,cid,data.mode,"dashboard")
    return {"mode":data.mode}

@app.get("/v1/conversations/{cid}/mode")
def customer_mode(cid: str, x_chat_token: str = Header(default="")):
    with db() as c:
        authorize(c,cid,x_chat_token)
        return {"mode":mode(c,cid)[0]}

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
        c.execute("BEGIN IMMEDIATE")
        if not c.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
            raise HTTPException(404,"Conversation not found")
        if mode(c,cid)[0] == "closed":
            raise HTTPException(409,"Conversation closed")
        set_mode(c,cid,"human","dashboard","reply")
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
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw)+len(chunk)>1048576:
            raise HTTPException(413, "Payload too large")
        raw.extend(chunk)
    expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, request.headers.get("X-Hub-Signature-256", "")):
        raise HTTPException(403, "Invalid signature")
    try:
        payload = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "Invalid JSON")
    if not isinstance(payload, dict):
        raise HTTPException(400, "Invalid payload")
    if payload.get("object") != "whatsapp_business_account":
        return {"ok": True}
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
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
                    apply_operator_command(c, msg.get("text", {}).get("body", ""), msg.get("id"), "whatsapp")
    return {"ok": True}


@app.post("/webhooks/telegram")
async def telegram_update(request: Request):
    """Operator commands from the Telegram chat.

    Telegram is called with a secret token header on every update; the chat id
    check keeps anyone who finds the bot from issuing commands. Same commands
    as WhatsApp: reply/takeover/ai/close followed by the conversation id.
    """
    secret = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")
    operator = os.getenv("TELEGRAM_OPERATOR_CHAT_ID", "").strip()
    if not all((secret, operator)):
        raise HTTPException(503, "Not configured")
    if not hmac.compare_digest(digest(secret), digest(request.headers.get("X-Telegram-Bot-Api-Secret-Token", ""))):
        raise HTTPException(403, "Invalid secret")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw)+len(chunk) > 1048576:
            raise HTTPException(413, "Payload too large")
        raw.extend(chunk)
    try:
        payload = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "Invalid JSON")
    if not isinstance(payload, dict):
        raise HTTPException(400, "Invalid payload")
    msg = payload.get("message") or {}
    if not isinstance(msg, dict) or str(msg.get("chat", {}).get("id", "")) != operator:
        return {"ok": True}
    text = msg.get("text", "") if isinstance(msg.get("text"), str) else ""
    update_id = str(payload.get("update_id", ""))
    quoted = msg.get("reply_to_message") or {}
    quoted_id = str(quoted.get("message_id", "")) if isinstance(quoted, dict) else ""
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        target = None
        if quoted_id.isdigit():
            row = c.execute("SELECT conversation FROM telegram_alerts WHERE message_id=?", (int(quoted_id),)).fetchone()
            target = row[0] if row else None
        if not target and isinstance(quoted, dict):
            # Recover only from an original alert authored by our own bot.
            bot_id = os.getenv("TELEGRAM_BOT_TOKEN", "").strip().partition(":")[0]
            author = quoted.get("from") or {}
            quoted_chat = quoted.get("chat") or {}
            alert = quoted.get("text")
            if (bot_id.isdigit() and isinstance(author, dict)
                    and author.get("is_bot") is True
                    and str(author.get("id", "")) == bot_id
                    and isinstance(quoted_chat, dict)
                    and str(quoted_chat.get("id", "")) == operator
                    and not any(k in quoted for k in ("forward_origin", "forward_date", "forward_from", "forward_from_chat"))
                    and isinstance(alert, str)):
                match = re.fullmatch(
                    r"Customer support requested - ([a-zA-Z0-9_-]+)\n"
                    r"(?:Customer: [^\n]*\n)?Conversation: ([0-9a-f]{32})\n"
                    r"Reply to this message to answer the customer\.\n"
                    r"Or type: reply \2 <your message>", alert)
                if match:
                    brand, cid = match.groups()
                    if c.execute("SELECT 1 FROM conversations WHERE id=? AND brand=?", (cid, brand)).fetchone():
                        target = cid
        if target:
            applied = apply_quoted_telegram(c, target, text, update_id, "telegram")
        else:
            applied = apply_operator_command(c, text, update_id, "telegram")
    return {"ok": True, "applied": bool(applied)}

def require_operator(token):
    expected = os.getenv("CHATBRIDGE_OPERATOR_TOKEN","")
    if len(expected)<32 or not hmac.compare_digest(digest(expected),digest(token)):
        raise HTTPException(403,"Forbidden")

@app.get("/admin")
def admin_page():
    return FileResponse(STATIC / "admin.html", headers={
        "Cache-Control":"no-store", "Referrer-Policy":"no-referrer",
        "Content-Security-Policy":"default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'"})

@app.get("/v1/operator/conversations")
def operator_list(brand: str="", mode: str="", offset: int=0, x_operator_token: str=Header(default="")):
    require_operator(x_operator_token)
    if offset<0 or brand not in ("", *BRANDS) or mode not in ("","ai","waiting","human","closed"):
        raise HTTPException(400,"Invalid filter")
    query = """WITH listing AS (
        SELECT c.id,c.brand,COALESCE(s.mode,CASE WHEN EXISTS
        (SELECT 1 FROM messages m WHERE m.conversation=c.id AND m.sender='operator')
        THEN 'human' ELSE 'ai' END) AS mode,
        COALESCE((SELECT MAX(id) FROM messages WHERE conversation=c.id),0) AS latest
        FROM conversations c LEFT JOIN chat_modes s ON s.conversation=c.id)
        SELECT id,brand,mode FROM listing WHERE (?='' OR brand=?) AND (?='' OR mode=?)
        ORDER BY latest DESC,id LIMIT 51 OFFSET ?"""
    with db() as c:
        rows=c.execute(query,(brand,brand,mode,mode,offset)).fetchall()
        waiting=c.execute("SELECT COUNT(*) FROM chat_modes WHERE mode='waiting'").fetchone()[0]
    return {"items":[{"id":r[0],"brand":r[1],"mode":r[2]} for r in rows[:50]],"more":len(rows)>50,"waiting":waiting}

@app.get("/v1/operator/{cid}/history")
def operator_history(cid: str, before: int=0, x_operator_token: str=Header(default="")):
    require_operator(x_operator_token)
    with db() as c:
        row=c.execute("SELECT brand FROM conversations WHERE id=?",(cid,)).fetchone()
        if not row:
            raise HTTPException(404,"Conversation not found")
        state=mode(c,cid)[0]
        rows=c.execute("SELECT id,sender,body FROM messages WHERE conversation=? AND (?=0 OR id<?) ORDER BY id DESC LIMIT 101",(cid,before,before)).fetchall()
    return {"brand":row[0],"mode":state,"more":len(rows)>100,
            "messages":[{"id":r[0],"sender":r[1],"body":r[2]} for r in reversed(rows[:100])]}


def limit(scope, maximum, seconds):
    bucket = int(time.time()) // seconds
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("DELETE FROM rate_limits WHERE bucket<?",(bucket-2,))
        c.execute("INSERT INTO rate_limits VALUES (?,?,1) ON CONFLICT(scope,bucket) DO UPDATE SET count=count+1",(scope,bucket))
        count=c.execute("SELECT count FROM rate_limits WHERE scope=? AND bucket=?",(scope,bucket)).fetchone()[0]
    if count>maximum:
        raise HTTPException(429,"Too many requests",headers={"Retry-After":str(seconds)})

@app.middleware("http")
async def security_headers(request, call_next):
    if request.url.path.startswith("/v1/operator/"):
        expected = os.getenv("CHATBRIDGE_OPERATOR_TOKEN","")
        supplied = request.headers.get("X-Operator-Token","")
        if len(expected)<32 or not hmac.compare_digest(digest(expected),digest(supplied)):
            from fastapi.responses import JSONResponse
            try:
                limit("operator-fail:"+digest(client_ip(request)), 10, 60)
            except HTTPException as exc:
                return JSONResponse({"detail":exc.detail},status_code=exc.status_code,headers={"Retry-After":"60","Cache-Control":"no-store"})
            return JSONResponse({"detail":"Forbidden"},status_code=403,headers={"Cache-Control":"no-store"})
    response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    if request.url.path in ("/static/admin.html","/static/chat.html"):
        response.headers["Content-Security-Policy"]="default-src 'self'; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'"
        response.headers["Cache-Control"]="no-store"
    if request.url.path.startswith("/v1/") or request.url.path=="/health":
        # /health must reflect the live process, never an edge copy.
        response.headers["Cache-Control"]="no-store"
    elif request.url.path.startswith("/static/") and "Cache-Control" not in response.headers:
        # Without this Cloudflare caches .js for 4 hours, so a fix to the
        # chat or admin script stays invisible for up to 4 hours. no-cache
        # still allows reuse after an ETag revalidation (a cheap 304).
        response.headers["Cache-Control"]="no-cache"
    return response


@app.get("/v1/operator/{cid}/audit")
def operator_audit(cid: str, before: int=0, x_operator_token: str=Header(default="")):
    require_operator(x_operator_token)
    with db() as c:
        if not c.execute("SELECT 1 FROM conversations WHERE id=?",(cid,)).fetchone():
            raise HTTPException(404,"Conversation not found")
        rows=c.execute("SELECT id,actor,action,previous_mode,new_mode,created_at FROM operator_audit WHERE conversation=? AND (?=0 OR id<?) ORDER BY id DESC LIMIT 101",(cid,before,before)).fetchall()
    return {"items":[dict(zip(("id","actor","action","previous_mode","new_mode","created_at"),r)) for r in rows[:100]],"more":len(rows)>100}


@app.get("/v1/operator/ai-usage")
def ai_usage(x_operator_token: str=Header(default="")):
    require_operator(x_operator_token)
    day=int(time.time())//86400
    with db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS ai_usage (day INTEGER, brand TEXT, requests INTEGER NOT NULL, reserved_tokens INTEGER NOT NULL, PRIMARY KEY(day,brand))")
        rows=c.execute("SELECT brand,requests,reserved_tokens FROM ai_usage WHERE day=?",(day,)).fetchall()
    return {"utc_day":day,"items":[dict(zip(("brand","requests","reserved_tokens"),r)) for r in rows],"request_limit":os.getenv("CHATBRIDGE_AI_DAILY_REQUESTS","100"),"token_limit":os.getenv("CHATBRIDGE_AI_DAILY_TOKENS","500000")}
