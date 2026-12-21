"""Single-user SQLite store and a small in-memory conversation window."""

import json
import re
import sqlite3
from collections import deque
from datetime import datetime

from .agents import calendar, email, tasks


class Store:
    def __init__(self, path="study.sqlite3", now=datetime.now):
        self.now = now
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        with self.conn:
            self.conn.execute("CREATE TABLE IF NOT EXISTS prefs(key TEXT PRIMARY KEY, value TEXT)")
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS history(
                    id INTEGER PRIMARY KEY, user TEXT, answer TEXT, topic TEXT
                )
            """)
            calendar.init(self.conn)
            tasks.init(self.conn)
            email.init(self.conn)
        rows = self.conn.execute("SELECT user, answer, topic FROM history ORDER BY id DESC LIMIT 5")
        self.recent = deque(reversed([dict(row) for row in rows]), maxlen=5)

    def prefs(self):
        values = {"study_time": "18:00", "session_minutes": 45}
        for key, raw in self.conn.execute("SELECT key, value FROM prefs"):
            values[key] = json.loads(raw)
        return values

    def set_pref(self, key, value):
        if key == "study_time":
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(value)):
                raise ValueError("Choose a study time like 18:30.")
        elif key == "session_minutes":
            if type(value) is not int or not 10 <= value <= 180:
                raise ValueError("Choose a session length of 10–180 minutes.")
        elif key == "name":
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= 60:
                raise ValueError("Use a name of 1–60 characters.")
        else:
            raise ValueError("I can remember your name, study time or session length.")
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO prefs VALUES (?, ?)", (key, json.dumps(value))
            )
        return {"text": f"Saved {key.replace('_', ' ')} as {value}."}

    def record(self, user, answer, topic):
        with self.conn:
            self.conn.execute(
                "INSERT INTO history(user, answer, topic) VALUES (?, ?, ?)",
                (user, answer, topic),
            )
        self.recent.append({"user": user, "answer": answer, "topic": topic})

    def recall(self):
        preferences = [
            f"{key.replace('_', ' ').title()} · {val}" for key, val in self.prefs().items()
        ]
        prompts = [item["user"] for item in self.recent]
        return {"text": "\n".join(preferences + ["Recent requests"] + (prompts or ["None yet."]))}

    def close(self):
        self.conn.close()
