"""To-do lists and study plans that reserve real time in the local calendar."""

from datetime import date, datetime, time, timedelta

from . import calendar


def init(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY, title TEXT NOT NULL,
            due TEXT NOT NULL, done INTEGER DEFAULT 0
        )
    """)


def add_task(store, title, due=""):
    title = title.strip()
    if not title:
        raise ValueError("Please give the task a title.")
    if due:
        try:
            deadline = date.fromisoformat(due)
            if deadline.isoformat() != due:
                raise ValueError
        except ValueError:
            raise ValueError("Use a valid due date in YYYY-MM-DD format.") from None
        if deadline < store.now().date():
            raise ValueError("Choose a due date of today or later.")
    with store.conn:
        cursor = store.conn.execute("INSERT INTO tasks(title, due) VALUES (?, ?)", (title, due))
    suffix = f" (due {due})" if due else ""
    return {"task_id": cursor.lastrowid, "text": f"Added #{cursor.lastrowid} · {title}{suffix}"}


def list_tasks(store):
    rows = store.conn.execute("SELECT * FROM tasks ORDER BY done, due = '', due, id")
    tasks = [dict(row) for row in rows]
    lines = []
    for task in tasks:
        status = "[x]" if task["done"] else "[ ]"
        suffix = f" (due {task['due']})" if task["due"] else ""
        lines.append(f"{status} #{task['id']} · {task['title']}{suffix}")
    return {"tasks": tasks, "text": "\n".join(lines) or "Your to-do list is empty."}


def complete_task(store, task_id):
    with store.conn:
        cursor = store.conn.execute("UPDATE tasks SET done = 1 WHERE id = ?", (task_id,))
        if not cursor.rowcount:
            raise ValueError(f"Task #{task_id} does not exist. Check your to-do list.")
    return {"task_id": task_id, "text": f"Completed task #{task_id}."}


def _activity(topic, day, days):
    # Choose a concrete exercise when the topic matches a first-year subject.
    practice_day = 2 if days >= 3 else 1
    if day == practice_day:
        exercises = {
            "recursion": "Draw the calls for factorial(4) and identify the base case.",
            "binary search": "Trace the low and high indices for a missing target.",
            "array": "Find the largest array element and test a one-element input.",
            "pointer": "Draw a memory diagram and swap two integers using pointers.",
            "matrices": "Multiply two 2×2 matrices and check the result by hand.",
            "calculus": "Differentiate a polynomial and check its slope at x = 1.",
        }
        for keyword, exercise in exercises.items():
            if keyword in topic.lower():
                return exercise
        return "Try one worked example and repeat it without notes."
    if day == days:
        return "Take a closed-book quiz and correct your mistakes."
    if day == 1:
        return "Read the basics and summarise three key ideas."
    if day % 2 == 0:
        return "Work through two new problems and check each step."
    return "Explain a difficult example aloud and retry it from memory."


def _free_slot(conn, preferred, duration):
    """Try later starts in 15-minute steps, keeping the session on its day."""
    midnight = datetime.combine(preferred.date() + timedelta(days=1), time.min)
    start = preferred
    while start + duration <= midnight:
        if not calendar.conflict(conn, start, start + duration):
            return start
        start += timedelta(minutes=15)
    raise ValueError(
        f"No free slot from {preferred:%H:%M} on {preferred:%Y-%m-%d}. "
        "Try an earlier or shorter session. No study sessions were saved."
    )


def study_plan(store, topic, days=3, resource=""):
    topic = topic.strip()
    if not topic or type(days) is not int or not 1 <= days <= 14:
        raise ValueError("Specify a topic and a study period of 1–14 days.")
    prefs = store.prefs()
    clock = time.fromisoformat(prefs.get("study_time", "18:00"))
    minutes = int(prefs.get("session_minutes", 45))
    if not 10 <= minutes <= 180:
        raise ValueError("Set your session length to 10–180 minutes.")
    duration = timedelta(minutes=minutes)
    today = store.now().date()
    lines = [f"Study plan for {topic} · {minutes} minutes per day"]
    sessions = []

    # A single transaction rolls back earlier days if any day cannot fit.
    with store.conn:
        store.conn.execute("BEGIN IMMEDIATE")
        for day in range(1, days + 1):
            preferred = datetime.combine(today + timedelta(days=day), clock)
            start = _free_slot(store.conn, preferred, duration)
            end = start + duration
            activity = _activity(topic, day, days)
            title = f"{topic} · {activity}"
            event_id = calendar.insert_event(store.conn, "study", title, start, end)
            sessions.append(
                {
                    "id": event_id,
                    "title": title,
                    "start": calendar.iso(start),
                    "end": calendar.iso(end),
                    "adjusted": start != preferred,
                }
            )
            shift = f" (moved from {preferred:%H:%M})" if start != preferred else ""
            lines.append(f"{start:%Y-%m-%d %H:%M}–{end:%H:%M}{shift} · {activity}")
    if resource.strip():
        note = resource.strip()
        lines.append("Resource · " + (note[:399] + "…" if len(note) > 400 else note))
    return {"sessions": sessions, "text": "\n".join(lines)}
