"""A small, deterministic planner for classroom demos without API access."""

import re
from datetime import date, datetime, timedelta

# Keep phrases like "arrays and linked lists" together. Only split "and"
# or commas when a recognisable new instruction follows.
EXPLICIT = r"\s*;\s*|,?\s+(?:and )?then\s+"
BOUNDARY = re.compile(
    EXPLICIT + "|"
    r"(?:,\s*|\s+and )(?=(?:add task|complete task|show|research|plan|"
    r"make a study|study that|email the plan|draft email|schedule|remind me|i prefer)\b)",
    re.IGNORECASE,
)
DAY = r"today|tomorrow|\d{4}-\d{2}-\d{2}"
ADDRESS = r"[^\s,@:]+@[^\s,@:]+\.[a-z]{2,}"


def _day(value: str, now: datetime) -> str:
    if value.lower() in ("today", "tomorrow"):
        offset = 1 if value.lower() == "tomorrow" else 0
        return (now.date() + timedelta(days=offset)).isoformat()
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError("Give a valid date as today, tomorrow or YYYY-MM-DD.") from None


def _clock(value: str) -> str:
    for pattern in ("%I%p", "%I:%M%p", "%H:%M"):
        try:
            return datetime.strptime(value.replace(" ", ""), pattern).strftime("%H:%M")
        except ValueError:
            continue
    raise ValueError("Give a time such as 6 pm or 18:00.")


def _step(tool: str, **args) -> dict:
    return {"tool": tool, "args": args}


def _instruction(text: str, now: datetime, steps: list[dict], recent: list[dict]) -> dict:
    def match(pattern):
        return re.fullmatch(pattern, text, re.IGNORECASE)

    # Preferences and read-only requests
    if match(r"(?:what do you remember|recall|show (?:my )?(?:preferences|history))"):
        return _step("recall")
    if match(r"what is my (?:name|study time|session length)"):
        return _step("recall")
    if match(r"what is my (?:next meeting|next reminder|schedule)"):
        return _step("list_events")
    if m := match(r"(?:remember (?:that )?)?my name is (.+)"):
        return _step("remember", key="name", value=m[1])
    if m := match(r"(?:remember (?:that )?)?i (?:prefer to )?study at (.+)"):
        return _step("remember", key="study_time", value=_clock(m[1]))
    if m := match(r"(?:remember )?i prefer (\d+)[ -](?:min|minute)s? (?:study )?sessions"):
        return _step("remember", key="session_minutes", value=int(m[1]))
    if m := match(r"(?:(?:show|list|check) )?(?:my )?(sent|drafts)(?: emails?)?"):
        return _step("list_emails", folder=m[1].lower())
    for nouns, tool in [
        ("tasks|to-?dos|to-?do list", "list_tasks"),
        ("events|calendar|meetings|reminders|schedule", "list_events"),
        ("inbox|emails|mail", "list_emails"),
    ]:
        if match(rf"(?:(?:show|list|check|what are) (?:me )?)?(?:my )?(?:{nouns})"):
            return _step(tool)

    # Local tasks and calendar
    if m := match(r"add (?:a )?(?:task|to-?do):? (?:to )?(.+?)(?: due (?:on )?(.+))?"):
        return _step("add_task", title=m[1], due=_day(m[2], now) if m[2] else "")
    if m := match(r"(?:complete|finish) task #?(\d+)"):
        return _step("complete_task", task_id=int(m[1]))
    if m := match(r"mark task #?(\d+) (?:as )?(?:done|complete)"):
        return _step("complete_task", task_id=int(m[1]))
    if m := match(r"remind me to (.+?) in (\d+) (minutes?|mins?|hours?)"):
        minutes = int(m[2]) * (60 if m[3].lower().startswith("hour") else 1)
        if not 1 <= minutes <= 525600:
            raise ValueError("Choose an interval from one minute to one year.")
        # Calendar precision is one minute. Round up so reminders never fire early.
        if now.second or now.microsecond:
            minutes += 1
        start = (now + timedelta(minutes=minutes)).isoformat(timespec="minutes")
        return _step("set_reminder", title=m[1], start=start)
    if m := match(rf"remind me to (.+?) (?:on )?({DAY}) (?:at )?(.+)"):
        return _step("set_reminder", title=m[1], start=_day(m[2], now) + "T" + _clock(m[3]))
    if m := match(
        rf"(?:schedule|book|set up) (?:an? )?(.+?) (?:on )?({DAY}) (?:at )?(.+?)"
        r"(?: for (\d+) (minutes?|mins?|hours?))?"
    ):
        minutes = int(m[4] or 60)
        if m[5] and m[5].lower().startswith("hour"):
            minutes *= 60
        start = _day(m[2], now) + "T" + _clock(m[3])
        return _step("schedule_meeting", title=m[1], start=start, minutes=minutes)
    if re.match(r"(schedule|book|set up|remind)\b", text, re.IGNORECASE):
        raise ValueError("Include a title, date and time, e.g. Schedule a lab tomorrow at 4 pm.")

    # Email content must be supplied explicitly or come from this plan.
    if m := match(r"(?:read|open|show) (?:email|mail) #?(\d+)"):
        return _step("read_email", email_id=int(m[1]))
    if m := match(rf"(?:email|send) (?:the |my |this )?(?:study )?plan to ({ADDRESS})"):
        for index in range(len(steps), 0, -1):
            step = steps[index - 1]
            if step["tool"] == "study_plan":
                subject = "Study plan for " + step["args"]["topic"]
                return _step("send_email", to=m[1], subject=subject, body=f"${index}")
        raise ValueError("Create the study plan first in the same request, then email it.")
    if m := match(rf"(?s)(draft|send) (?:an )?email to ({ADDRESS}) about ([^:\n]+):\s+(.+)"):
        if re.fullmatch(r"\$\d+", m[4]):
            raise ValueError(
                "Please spell out this amount, e.g. 5 dollars, to avoid a step reference."
            )
        return _step(m[1].lower() + "_email", to=m[2], subject=m[3], body=m[4])
    if re.match(r"(?:draft|send|email)\b", text, re.IGNORECASE):
        raise ValueError("Try 'Draft email to priya@example.com about Lab: Share your notes.'")

    if m := match(r"(?:research|look up|find information (?:on|about)|what is) (.+)"):
        return _step("research", query=m[1])
    return _study(text, steps, recent)


def _study(text: str, steps: list[dict], recent: list[dict]) -> dict:
    """Reuse a previous topic and link matching research by step number."""

    def match(pattern):
        return re.fullmatch(pattern, text, re.IGNORECASE)

    prefix = r"(?:(?:make|create|build) (?:a )?)?"
    if m := match(r"plan (\d+) days? of study(?: (?:on|for) (.+))?"):
        days, topic = m.groups()
    elif m := match(prefix + r"(\d+)[ -]day study plan(?: for (.+))?"):
        days, topic = m.groups()
    elif m := match(
        prefix + r"study plan(?: (?:for|on) (?!\d+ days?$)(.+?))?(?: for (\d+) days?)?"
    ):
        topic, days = m.groups()
    elif m := match(r"study (.+?)(?: for (\d+) days?)?"):
        topic, days = m.groups()
    else:
        raise ValueError("Try 'Show my tasks', 'Research arrays' or 'Study arrays for 3 days'.")

    if topic and re.search(
        r"\bfor (?:[+-]?\d|.*\b(?:days?|weeks?|months?|hours?|minutes?)\b)", topic, re.IGNORECASE
    ):
        raise ValueError("Use a whole number of days, e.g. Study arrays for 2 days.")
    previous_topic = next((turn["topic"] for turn in reversed(recent) if turn.get("topic")), "")
    resources = {}
    for index, step in enumerate(steps, start=1):
        if step["tool"] == "research":
            previous_topic = step["args"]["query"]
            resources[previous_topic.lower()] = f"${index}"
        elif step["tool"] == "study_plan":
            previous_topic = step["args"]["topic"]
    if not topic or topic.lower() in ("that", "it", "this", "that topic"):
        topic = previous_topic
    if not topic:
        raise ValueError("Name a topic, e.g. Study recursion for 3 days.")
    return _step(
        "study_plan", topic=topic, days=int(days or 3), resource=resources.get(topic.lower(), "")
    )


def plan(message: str, now: datetime, recent: list[dict]) -> list[dict]:
    """Return all steps before execution. An unclear clause rejects the whole plan."""
    steps = []
    remaining = message.strip()
    while remaining:
        remaining = re.sub(
            r"^(?:can you |could you )?(?:please )?", "", remaining, flags=re.IGNORECASE
        )
        # The rest of an explicit email is literal, even if it contains commands.
        if re.match(r"(?:draft|send) (?:an )?email to ", remaining, re.IGNORECASE):
            text, remaining = remaining, ""
        else:
            is_task = re.match(r"add (?:a )?(?:task|to-?do)\b", remaining, re.IGNORECASE)
            boundary = re.compile(EXPLICIT, re.IGNORECASE) if is_task else BOUNDARY
            parts = boundary.split(remaining, maxsplit=1)
            text = parts[0].strip().rstrip("?.!")
            remaining = parts[1].strip() if len(parts) > 1 else ""
        steps.append(_instruction(text, now, steps, recent))
    if not steps:
        raise ValueError("Enter a request, e.g. Show my calendar.")
    return steps
