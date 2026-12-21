"""Run the ordered plan. Pause before sensitive steps and stop on a failed dependency."""

import secrets
import sqlite3
from dataclasses import asdict, dataclass, field

from . import reflection
from .agents import research
from .registry import LOCAL, TOOLS, validate


@dataclass
class Step:
    tool: str
    args: dict
    status: str = "pending"
    text: str = ""
    attempts: int = 0


@dataclass
class Run:
    message: str
    mode: str
    steps: list[Step] = field(default_factory=list)
    status: str = "pending"
    answer: str = ""
    notice: str = ""
    approval: dict | None = None
    latency_ms: float = 0
    usage: dict = field(
        default_factory=lambda: {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    )

    def snapshot(self):
        # Return copies so a UI cannot change the saved action while it waits.
        return asdict(self)


def resolve(args, steps):
    resolved = args.copy()
    for key in ("resource", "body"):
        match = reflection.REFERENCE.fullmatch(args.get(key, ""))
        if match:
            # review() already rejected forward references, cycles and index 0.
            resolved[key] = steps[int(match[1]) - 1].text
    return resolved


async def execute(store, run, approved=None):
    for step in run.steps:
        if step.status == "completed":
            continue
        try:
            if step.status == "approval":
                if approved is not True:
                    step.status = run.status = "declined"
                    step.text = f"Send to {step.args['to']} declined. Completed steps were kept."
                    break
            else:
                step.args = resolve(step.args, run.steps)
                validate(step.tool, step.args)
                if TOOLS[step.tool].get("approval"):
                    step.status = run.status = "approval"
                    step.text = "Review this simulated email before sending."
                    run.approval = {
                        "tool": step.tool,
                        "args": step.args,
                        "token": secrets.token_urlsafe(24),
                    }
                    return

            step.attempts = 1
            if step.tool == "research":
                result, step.attempts = await research.research(
                    step.args["query"], run.mode == "online"
                )
            else:
                result = LOCAL[step.tool](store, **step.args)
            step.text = result["text"]
            step.status = "completed"
        except (ValueError, sqlite3.Error) as error:
            if isinstance(error, research.ResearchError):
                step.attempts = error.attempts
            reason = (
                str(error)
                if isinstance(error, ValueError)
                else "Local storage error. Check the database and retry."
            )
            step.text = reflection.critique(store, step, reason)
            step.status = "failed"
            run.status = "partial" if any(s.status == "completed" for s in run.steps) else "failed"
            break
    else:
        run.status = "completed"
    for step in run.steps:
        if step.status == "pending":
            step.status = "skipped"
