"""Messages, saved at once so that closing the window loses nothing."""
import sqlite3
import time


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

    def add(self, text):
        return self.db.execute("INSERT INTO messages(text, created_at) VALUES(?, ?)",
                               (text, time.time())).lastrowid

    def next_request(self):
        """Oldest unanswered message. One delivered but never answered is given again."""
        row = self.db.execute("SELECT * FROM messages WHERE answered_at IS NULL ORDER BY id LIMIT 1").fetchone()
        if row is None:
            return None
        self.db.execute("UPDATE messages SET deliveries=deliveries+1, delivered_at=? WHERE id=?",
                        (time.time(), row["id"]))
        return {"id": row["id"], "text": row["text"], "redelivered": row["deliveries"] > 0}

    def answer(self, message_id, text):
        """Save an answer once. Returns False if it is unknown or already answered."""
        return self.db.execute("UPDATE messages SET reply=?, answered_at=? WHERE id=? AND answered_at IS NULL",
                               (text, time.time(), message_id)).rowcount == 1

    def recent(self, limit=200):
        rows = self.db.execute("SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in reversed(rows)]

    def close(self):
        self.db.close()
