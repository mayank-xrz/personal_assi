"""Run one reproducible offline student session. This is a regression suite,
not an estimate of performance on unseen queries or of live API latency.
"""

import asyncio
from datetime import datetime
from math import ceil
from statistics import median
from time import perf_counter

from assistant.memory import Store
from assistant.orchestrator import Assistant

CONTACT = "priya@example.com"


def cases(store):
    """Each case defines the request, exact calls and an independent state check."""

    def rows(sql):
        return [tuple(row) for row in store.conn.execute(sql)]

    def study_plan_delivered():
        # The first preferred slot is occupied by the team meeting.
        slots = rows("SELECT start, end FROM events WHERE kind='study' ORDER BY start")
        sent = rows("SELECT recipient, body FROM emails WHERE folder='sent'")
        return (
            slots
            == [
                ("2026-09-15T16:30", "2026-09-15T17:15"),
                ("2026-09-16T16:00", "2026-09-16T16:45"),
                ("2026-09-17T16:00", "2026-09-17T16:45"),
            ]
            and len(sent) == 1
            and sent[0][0] == CONTACT
            and "recursion" in sent[0][1].lower()
            and all(start.replace("T", " ") in sent[0][1] for start, _ in slots)
        )

    return [
        (
            "Add task Finish lab report due tomorrow",
            [("add_task", {"title": "Finish lab report", "due": "2026-09-15"})],
            lambda: (
                rows("SELECT title, due, done FROM tasks")
                == [("Finish lab report", "2026-09-15", 0)]
            ),
        ),
        (
            "Complete task 1",
            [("complete_task", {"task_id": 1})],
            lambda: rows("SELECT id, done FROM tasks") == [(1, 1)],
        ),
        (
            "Remember I study at 4 pm",
            [("remember", {"key": "study_time", "value": "16:00"})],
            lambda: store.prefs().get("study_time") == "16:00",
        ),
        (
            "Schedule a team meeting tomorrow at 4 pm for 30 minutes",
            [
                (
                    "schedule_meeting",
                    {"title": "team meeting", "start": "2026-09-15T16:00", "minutes": 30},
                )
            ],
            lambda: (
                rows("SELECT title, start, end FROM events WHERE kind='meeting'")
                == [("team meeting", "2026-09-15T16:00", "2026-09-15T16:30")]
            ),
        ),
        (
            "Remind me to pack my laptop tomorrow at 9 am",
            [("set_reminder", {"title": "pack my laptop", "start": "2026-09-15T09:00"})],
            lambda: (
                rows("SELECT title, start, fired FROM events WHERE kind='reminder'")
                == [("pack my laptop", "2026-09-15T09:00", 0)]
            ),
        ),
        (
            f"Draft email to {CONTACT} about Lab: Please share your notes",
            [("draft_email", {"to": CONTACT, "subject": "Lab", "body": "Please share your notes"})],
            lambda: (
                rows("SELECT recipient, subject, body FROM emails WHERE folder='drafts'")
                == [(CONTACT, "Lab", "Please share your notes")]
            ),
        ),
        (
            f"Research recursion, plan 3 days of study, then email the plan to {CONTACT}",
            [
                ("research", {"query": "recursion"}),
                ("study_plan", {"topic": "recursion", "days": 3, "resource": "$1"}),
                (
                    "send_email",
                    {"to": CONTACT, "subject": "Study plan for recursion", "body": "$2"},
                ),
            ],
            study_plan_delivered,
        ),
    ]


def compare(steps, expected):
    """Require the full ordered sequence. $1 means the actual first result, etc."""
    if [step["tool"] for step in steps] != [tool for tool, _ in expected]:
        return False, False
    results = {f"${i}": step["text"] for i, step in enumerate(steps, 1)}
    for step, (_, args) in zip(steps, expected):
        resolved = {key: results.get(value, value) for key, value in args.items()}
        if step["args"] != resolved:
            return True, False
    return True, True


async def evaluate(store):
    bot = Assistant(store)  # Offline only. All emails go to the temporary local mailbox.
    suite = cases(store)
    timings = []
    correct_tools = correct_calls = completed = 0
    tokens_in = tokens_out = 0
    cost = 0.0
    print("Tools  Calls  Done    Request")
    for prompt, expected, check_state in suite:
        start = perf_counter()
        report = await bot.ask(prompt)
        # Simulate consent only for the expected demo send, while Sent is empty.
        needs_consent = expected[-1][0] == "send_email"
        approval = report["approval"]
        gate_ok = not needs_consent
        if approval:
            gate_ok = (
                needs_consent
                and approval["tool"] == "send_email"
                and approval["args"]["to"] == CONTACT
                and not store.conn.execute("SELECT 1 FROM emails WHERE folder='sent'").fetchone()
            )
            report = await bot.approve(approval["token"], gate_ok)
        timings.append(1000 * (perf_counter() - start))

        tools, calls = compare(report["steps"], expected)
        done = gate_ok and report["status"] == "completed" and check_state()
        correct_tools += tools
        correct_calls += calls
        completed += done
        usage = report["usage"]  # Final cumulative usage, counted once per request.
        tokens_in += usage["input_tokens"]
        tokens_out += usage["output_tokens"]
        cost += usage["cost_usd"]
        print("".join("pass   " if ok else "FAIL   " for ok in (tools, calls, done)), prompt)

    n = len(suite)
    print(f"Ordered tool accuracy   {correct_tools}/{n} ({correct_tools / n:.1%})")
    print(f"Exact calls with args   {correct_calls}/{n} ({correct_calls / n:.1%})")
    print(f"Task completion rate    {completed}/{n} ({completed / n:.1%})")
    p95 = sorted(timings)[ceil(0.95 * n) - 1]  # Nearest rank, the maximum for seven cases.
    print(f"Latency per request     median {median(timings):.3f} ms, p95 {p95:.3f} ms")
    print(f"Tokens and API cost     {tokens_in} input, {tokens_out} output, USD {cost:.6f}")
    return correct_calls == completed == n


if __name__ == "__main__":
    memory = Store(":memory:", now=lambda: datetime(2026, 9, 14, 8))
    try:
        if not asyncio.run(evaluate(memory)):
            raise SystemExit(1)
    finally:
        memory.close()
