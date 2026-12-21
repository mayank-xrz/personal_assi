"""Small, testable checks that improve the plan and the final answer."""

import re
from datetime import datetime, timedelta

from .agents import calendar
from .registry import validate

REFERENCE = re.compile(r"\$(\d+)\Z")


def review(steps, message):
    if not isinstance(steps, list) or not 1 <= len(steps) <= 8:
        raise ValueError("Please ask for between one and eight steps.")
    research = {}
    for index, item in enumerate(steps, 1):
        if not isinstance(item, dict) or set(item) != {"tool", "args"}:
            raise ValueError("Each step needs exactly a tool and its arguments.")
        name, args = item["tool"], item["args"]
        validate(name, args)
        if name == "research":
            if re.search(
                r"@|\b(my|mine|password|secret|token|api key)\b", args["query"], re.IGNORECASE
            ):
                raise ValueError("Choose a public research topic without personal details.")
            if args["query"].casefold() not in message.casefold():
                raise ValueError("Include the exact public search topic in this request.")
            research[args["query"].casefold()] = f"${index}"
        elif name == "study_plan":
            # Repair a missing link to matching evidence, without adding new actions.
            key = args["topic"].casefold()
            if not args.get("resource") and key in research:
                args["resource"] = research[key]
        elif name in {"send_email", "draft_email"}:
            addresses = re.findall(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", message)
            if args["to"] not in addresses:
                raise ValueError("Include the exact recipient address in your request.")
        for field, value in args.items():
            if isinstance(value, str) and (match := REFERENCE.fullmatch(value)):
                if field not in {"body", "resource"} or not 1 <= int(match[1]) < index:
                    raise ValueError("A dependency must point to an earlier step's result.")
                if field == "resource" and steps[int(match[1]) - 1]["tool"] != "research":
                    raise ValueError("Study resources must refer to research.")


def critique(store, step, error):
    """A rejected meeting can be improved, but moving it needs a new request."""
    if step.tool != "schedule_meeting" or not error.startswith("That overlaps"):
        return error
    start = datetime.fromisoformat(step.args["start"])
    length = timedelta(minutes=step.args.get("minutes", 60))
    for offset in range(15, 241, 15):
        try:
            candidate = start + timedelta(minutes=offset)
            end = candidate + length
        except OverflowError:
            break
        if not calendar.conflict(store.conn, candidate, end):
            return f"{error} Try {candidate:%Y-%m-%d at %H:%M} instead. No meeting was booked."
    return error


def summarise(run):
    """Report actual receipts only. Distinguish partial work and declined sends."""
    lines = [run.notice] if run.notice else []
    for step in run.steps:
        text = step.text
        if step.tool == "send_email" and step.status == "completed":
            text = text.splitlines()[0]
        if (
            step.tool == "research"
            and step.status == "completed"
            and any(other.tool == "study_plan" and text in other.text for other in run.steps)
        ):
            continue
        if text:
            lines.append(text)
    if run.status == "partial":
        lines.append("Earlier steps were kept. Later steps did not run.")
    return "\n\n".join(lines)
