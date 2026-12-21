"""A local mailbox for the demo. There is deliberately no network transport."""

import re


def init(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS emails (
            id INTEGER PRIMARY KEY, folder TEXT NOT NULL,
            sender TEXT, recipient TEXT, subject TEXT, body TEXT,
            is_read INTEGER DEFAULT 0
        )
    """)
    if not conn.execute("SELECT 1 FROM emails LIMIT 1").fetchone():
        conn.executemany(
            """INSERT INTO emails(folder, sender, recipient, subject, body)
               VALUES ('inbox', ?, 'student@example.com', ?, ?)""",
            [
                (
                    "lab@example.com",
                    "Programming lab",
                    "Bring your notebook and prepare a dry run of binary search.",
                ),
                (
                    "priya@example.com",
                    "Study group",
                    "Can you share your recursion study plan with me?",
                ),
            ],
        )


def list_emails(store, folder="inbox"):
    messages = store.conn.execute("SELECT * FROM emails WHERE folder=? ORDER BY id DESC", (folder,))
    lines = []
    for msg in messages:
        contact = msg["sender"] if folder == "inbox" else msg["recipient"]
        flag = " · unread" if not msg["is_read"] else ""
        lines.append(f"#{msg['id']} · {contact} · {msg['subject']}{flag}")
    return {"text": f"Demo {folder}\n" + ("\n".join(lines) or "Empty.")}


def read_email(store, email_id):
    with store.conn:
        msg = store.conn.execute("SELECT * FROM emails WHERE id=?", (email_id,)).fetchone()
        if not msg:
            raise ValueError(f"Email #{email_id} does not exist. Check the folder first.")
        store.conn.execute("UPDATE emails SET is_read=1 WHERE id=?", (email_id,))
    header = f"From {msg['sender']} to {msg['recipient']}\n{msg['subject']}"
    return {"text": header + "\n" + msg["body"]}


def _save(store, folder, to, subject, body):
    if not re.fullmatch(r"[^\s@,<>;]+@[^\s@,<>;]+\.[^\s@,<>;]+", to):
        raise ValueError("Please provide one valid recipient address.")
    if not subject.strip() or not body.strip() or "\n" in subject or "\r" in subject:
        raise ValueError("Supply a one-line subject and a non-empty message.")
    with store.conn:
        saved = store.conn.execute(
            """INSERT INTO emails(folder, sender, recipient, subject, body, is_read)
               VALUES (?, 'student@example.com', ?, ?, ?, 1)""",
            (folder, to, subject, body),
        )
    label = "Simulated send" if folder == "sent" else "Draft saved"
    return {
        "email_id": saved.lastrowid,
        "text": f"{label} #{saved.lastrowid} · {to}\n{subject}\n{body}",
    }


def draft_email(store, to, subject, body):
    return _save(store, "drafts", to, subject, body)


def send_email(store, to, subject, body):
    return _save(store, "sent", to, subject, body)
