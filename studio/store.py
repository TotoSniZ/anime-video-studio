"""The conversation, saved at once so that closing the window loses nothing."""
import json
import sqlite3
import time

COLUMNS = {"project": "TEXT", "context": "TEXT", "image": "TEXT", "choices": "TEXT", "said": "INTEGER DEFAULT 0"}


class Store:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, reply TEXT,
            created_at REAL NOT NULL, delivered_at REAL, answered_at REAL,
            deliveries INTEGER NOT NULL DEFAULT 0)""")
        present = {row["name"] for row in self.db.execute("PRAGMA table_info(messages)")}
        for name, kind in COLUMNS.items():
            if name not in present:
                self.db.execute(f"ALTER TABLE messages ADD COLUMN {name} {kind}")

    def add(self, text, project=None, context=None, image=None):
        return self.db.execute("INSERT INTO messages(text, project, context, image, created_at) VALUES(?,?,?,?,?)",
                               (text, project, json.dumps(context or {}, ensure_ascii=False), image, time.time())).lastrowid

    def next_request(self):
        """Oldest unanswered message. One delivered but never answered is given again."""
        row = self.db.execute("SELECT * FROM messages WHERE answered_at IS NULL ORDER BY id LIMIT 1").fetchone()
        if row is None:
            return None
        self.db.execute("UPDATE messages SET deliveries=deliveries+1, delivered_at=? WHERE id=?",
                        (time.time(), row["id"]))
        return {"id": row["id"], "text": row["text"], "redelivered": row["deliveries"] > 0, "project": row["project"],
                "context": json.loads(row["context"] or "{}"), "image": row["image"]}

    def answer(self, message_id, text, choices=None):
        """Save an answer once. Returns False if it is unknown or already answered."""
        return self.db.execute("UPDATE messages SET reply=?, choices=?, answered_at=? WHERE id=? AND answered_at IS NULL",
                               (text, json.dumps(choices or [], ensure_ascii=False), time.time(), message_id)).rowcount == 1

    def recent(self, project=None, limit=100):
        rows = self.db.execute("SELECT * FROM messages WHERE project IS ? ORDER BY id DESC LIMIT ?", (project, limit)).fetchall()
        return [{**{key: row[key] for key in ("id", "text", "reply", "created_at", "delivered_at", "answered_at", "deliveries")},
                 "choices": json.loads(row["choices"] or "[]"), "image": row["image"]} for row in reversed(rows)]

    def close(self):
        self.db.close()
