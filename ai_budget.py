import os
import time

def reserve(conn, brand, tokens, now=None):
    day=int(time.time() if now is None else now)//86400
    try:
        requests=int(os.getenv("CHATBRIDGE_AI_DAILY_REQUESTS","100"))
        budget=int(os.getenv("CHATBRIDGE_AI_DAILY_TOKENS","500000"))
    except ValueError:
        return False
    conn.execute("CREATE TABLE IF NOT EXISTS ai_usage (day INTEGER, brand TEXT, requests INTEGER NOT NULL, reserved_tokens INTEGER NOT NULL, PRIMARY KEY(day,brand))")
    conn.execute("BEGIN IMMEDIATE")
    used=conn.execute("SELECT COALESCE(SUM(requests),0),COALESCE(SUM(reserved_tokens),0) FROM ai_usage WHERE day=?",(day,)).fetchone()
    if tokens<=0 or used[0]>=requests or used[1]+tokens>budget:
        return False
    conn.execute("INSERT INTO ai_usage VALUES (?,?,1,?) ON CONFLICT(day,brand) DO UPDATE SET requests=requests+1,reserved_tokens=reserved_tokens+excluded.reserved_tokens",(day,brand,tokens))
    return True
