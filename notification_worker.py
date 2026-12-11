import time
import logging
from app import db, mode
from notifier import notify

log = logging.getLogger(__name__)
DELAYS = (30, 120, 600, 1800)

def process_one(now=None, deliver=notify):
    now = int(time.time()) if now is None else now
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT id,brand,conversation,attempts,context FROM notification_queue WHERE state IN ('pending','sending') AND due<=? ORDER BY due,id LIMIT 1",(now,)).fetchone()
        if not row:
            return False
        job,brand,cid,attempts,context = row
        if mode(c,cid)[0] in ("closed","ai"):
            c.execute("UPDATE notification_queue SET state='cancelled' WHERE id=?",(job,))
            return True
        if attempts>=5:
            c.execute("UPDATE notification_queue SET state='failed' WHERE id=?",(job,))
            return True
        attempts+=1
        c.execute("UPDATE notification_queue SET state='sending',attempts=?,due=? WHERE id=?",(attempts,now+120,job))
    try:
        ok=bool(deliver(brand,cid,context))
    except Exception:
        log.warning("Notification delivery raised an exception for job %s",job)
        ok=False
    state="sent" if ok else ("failed" if attempts>=5 else "pending")
    due=now+DELAYS[min(attempts-1,len(DELAYS)-1)]
    with db() as c:
        c.execute("UPDATE notification_queue SET state=?,due=? WHERE id=? AND attempts=? AND state='sending'",(state,due,job,attempts))
    if state=="failed":
        log.warning("Notification job %s exhausted retries",job)
    return True

if __name__=="__main__":
    logging.basicConfig(level=logging.INFO)
    # httpx logs the full request URL at INFO, and Telegram puts the bot token
    # in the path. Keep our own log lines, drop httpx's.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    while True:
        try:
            if not process_one():
                time.sleep(2)
        except Exception:
            log.exception("Notification worker error")
            time.sleep(5)
