import sqlite3
import os
from pathlib import Path
from datetime import datetime, timezone
os.umask(0o077)
root=Path.home()/".local/share/chatbridge"
source=root/"staging.db"
dest=root/"backups"
dest.mkdir(mode=0o700,exist_ok=True)
target=dest/("staging-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+".db")
with sqlite3.connect(source.as_uri()+"?mode=ro",uri=True) as src, sqlite3.connect(target) as dst:
    src.backup(dst)
    if dst.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
        raise RuntimeError("Backup integrity check failed")
print(target)
