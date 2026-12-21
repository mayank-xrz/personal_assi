"""Local calendar. Times are local wall-clock times, stored to the minute."""

from datetime import datetime, timedelta


def init(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL,
            start TEXT NOT NULL, end TEXT NOT NULL, fired INTEGER DEFAULT 0
        )
    """)


def iso(when):
    # A single ISO format keeps text comparisons in chronological order.
    return when.isoformat(timespec="minutes")


def conflict(conn, start, end):
    # Half-open intervals allow a meeting to start when the last one ends.
    # Reminders are notifications and never occupy a block of time.
    return conn.execute(
        """SELECT * FROM events
           WHERE kind != 'reminder' AND start < ? AND end > ?
           ORDER BY start LIMIT 1""",
        (iso(end), iso(start)),
    ).fetchone()


def insert_event(conn, kind, title, start, end):
    cursor = conn.execute(
        "INSERT INTO events(kind, title, start, end) VALUES (?, ?, ?, ?)",
        (kind, title, iso(start), iso(end)),
    )
    return cursor.lastrowid


def _book(store, kind, title, start, minutes):
    title = title.strip()
    if not title:
        raise ValueError("Please give the event a title.")
    try:
        when = datetime.fromisoformat(start)
        if when.tzinfo is not None or iso(when) != start:
            raise ValueError
        end = when + timedelta(minutes=minutes)
    except (ValueError, OverflowError):
        raise ValueError("Use a valid local date and time, e.g. 2030-09-03T17:30.") from None
    if when <= store.now():
        raise ValueError("Please choose a future time.")

    with store.conn:
        # Reserve the write transaction before checking for a competing booking.
        store.conn.execute("BEGIN IMMEDIATE")
        clash = conflict(store.conn, when, end) if minutes else None
        if clash:
            raise ValueError(f"That overlaps {clash['title']} ending at {clash['end']}.")
        event_id = insert_event(store.conn, kind, title, when, end)
    duration = f" ({minutes} min)" if minutes else ""
    return {
        "event_id": event_id,
        "text": f"{kind.title()} saved for {when:%Y-%m-%d %H:%M}{duration} · {title}",
    }


def schedule_meeting(store, title, start, minutes=60):
    if type(minutes) is not int or not 1 <= minutes <= 1440:
        raise ValueError("A meeting needs a duration of 1–1440 minutes.")
    return _book(store, "meeting", title, start, minutes)


def set_reminder(store, title, start):
    return _book(store, "reminder", title, start, 0)


def list_events(store):
    rows = store.conn.execute(
        """SELECT * FROM events WHERE end > ? OR (kind = 'reminder' AND fired = 0)
           ORDER BY start, id""",
        (iso(store.now()),),
    )
    events = [dict(row) for row in rows]
    lines = []
    for event in events:
        when = event["start"].replace("T", " ")
        if event["kind"] != "reminder":
            when += " – " + event["end"].replace("T", " ")
        lines.append(f"{when} · {event['kind']} · {event['title']}")
    return {"events": events, "text": "\n".join(lines) or "No upcoming events."}


def due_reminders(store):
    """Collect pending reminders once, including any missed while offline."""
    with store.conn:
        store.conn.execute("BEGIN IMMEDIATE")
        rows = store.conn.execute(
            """SELECT id, title FROM events
               WHERE kind = 'reminder' AND fired = 0 AND start <= ?
               ORDER BY start, id""",
            (iso(store.now()),),
        ).fetchall()
        store.conn.executemany(
            "UPDATE events SET fired = 1 WHERE id = ?", [(r["id"],) for r in rows]
        )
    return [row["title"] for row in rows]
