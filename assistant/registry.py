"""The only functions that can be selected by either planner."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator

from .agents import calendar, email, tasks
from .memory import Store

TOOLS = json.loads(Path(__file__).with_name("tools.json").read_text(encoding="utf-8"))
LOCAL = {
    "add_task": tasks.add_task,
    "list_tasks": tasks.list_tasks,
    "complete_task": tasks.complete_task,
    "study_plan": tasks.study_plan,
    "list_events": calendar.list_events,
    "schedule_meeting": calendar.schedule_meeting,
    "set_reminder": calendar.set_reminder,
    "list_emails": email.list_emails,
    "read_email": email.read_email,
    "draft_email": email.draft_email,
    "send_email": email.send_email,
    "remember": Store.set_pref,
    "recall": Store.recall,
}


def validate(tool, args):
    if not isinstance(tool, str) or tool not in TOOLS:
        raise ValueError("The plan selected an unknown tool. Please rephrase.")
    schema = TOOLS[tool]["parameters"]
    error = next(Draft202012Validator(schema).iter_errors(args), None)
    if error:
        field = ".".join(map(str, error.path)) or "arguments"
        raise ValueError(f"Check {field} for {tool}. {error.message[:150]}")
    # JSON Schema considers 2.0 an integer. Python's range() requires an int.
    for key, value in args.items():
        if isinstance(value, float):
            raise ValueError(f"Use a whole number for {key}.")
