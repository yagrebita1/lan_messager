"""SQLite local history. Each message ID is unique for idempotent retries."""
import sqlite3
import threading
import time
import json

class History:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.db:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL, members TEXT NOT NULL, is_group INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY, conversation TEXT NOT NULL, sender TEXT NOT NULL,
                    body TEXT NOT NULL, kind TEXT NOT NULL, state TEXT NOT NULL,
                    ts REAL NOT NULL, path TEXT NOT NULL DEFAULT '');
                CREATE INDEX IF NOT EXISTS by_conversation ON messages(conversation, ts);
            """)

    def conversation(self, cid, title, members, group=False):
        with self.lock, self.db:
            self.db.execute("INSERT INTO conversations VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,members=excluded.members",
                            (cid,title,json.dumps(members,ensure_ascii=False),int(group)))

    def conversations(self):
        with self.lock:
            return [{**dict(r),"members":json.loads(r["members"])} for r in self.db.execute("SELECT * FROM conversations ORDER BY title")]

    def add(self, mid, cid, sender, body, kind="text", state="received", path=""):
        with self.lock,self.db:
            cursor=self.db.execute("INSERT OR IGNORE INTO messages VALUES (?,?,?,?,?,?,?,?)",
                                   (mid,cid,sender,body,kind,state,time.time(),path))
            return cursor.rowcount==1

    def status(self, mid, state):
        with self.lock,self.db:
            self.db.execute("UPDATE messages SET state=? WHERE id=?",(state,mid))

    def messages(self,cid):
        with self.lock:
            return [dict(x) for x in self.db.execute("SELECT * FROM (SELECT * FROM messages WHERE conversation=? ORDER BY ts DESC LIMIT 500) ORDER BY ts",(cid,))]

    def close(self):
        with self.lock: self.db.close()
