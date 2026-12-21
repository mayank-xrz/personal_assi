"""Single-user coordinator shared by the command line and web interface."""

import asyncio
import secrets
import sqlite3
from time import perf_counter

from . import planner, reflection
from .agents import calendar, tasks
from .execution import Run, Step, execute


class Assistant:
    def __init__(self, store, online=False):
        self.lock = asyncio.Lock()
        self.store = store
        self.mode = "online" if online else "offline"
        self.pending = None

    def state(self):
        return {
            "mode": self.mode,
            "now": calendar.iso(self.store.now()),
            "prefs": self.store.prefs(),
            "events": calendar.list_events(self.store)["events"],
            "tasks": tasks.list_tasks(self.store)["tasks"],
            "recent": list(self.store.recent),
            "pending": self.pending.snapshot() if self.pending else None,
        }

    async def ask(self, message):
        async with self.lock:
            return await self._ask(message)

    async def _ask(self, message):
        if self.pending:
            raise ValueError("Approve or decline the pending action first.")
        if not isinstance(message, str) or not 1 <= len(message.strip()) <= 2000:
            raise ValueError("Enter a request of 1–2000 characters.")
        started = perf_counter()
        run = Run(message.strip(), self.mode)
        try:
            steps = await planner.plan(run.message, self.store, self.mode == "online", run)
            reflection.review(steps, run.message)
            run.steps = [Step(**item) for item in steps]
        except ValueError as error:
            run.status = "clarify"
            run.answer = "\n".join(filter(None, [run.notice, str(error)]))
        return await self._advance(run, started)

    async def approve(self, token, approved):
        async with self.lock:
            return await self._approve(token, approved)

    async def _approve(self, token, approved):
        run = self.pending
        if (
            not run
            or not isinstance(token, str)
            or not token.isascii()
            or not secrets.compare_digest(token, run.approval["token"])
        ):
            raise ValueError("Invalid or expired approval.")
        if type(approved) is not bool:
            raise ValueError("Please approve or decline explicitly.")
        self.pending = None
        run.approval = None
        return await self._advance(run, perf_counter(), approved)

    async def _advance(self, run, started, approved=None):
        if run.steps:
            await execute(self.store, run, approved)
            run.answer = reflection.summarise(run)
        if run.approval:
            self.pending = run
        else:
            topic = ""
            for step in run.steps:
                if step.status == "completed" and step.tool in {"research", "study_plan"}:
                    topic = step.args.get("topic") or step.args["query"]
            try:
                self.store.record(run.message, run.answer, topic)
            except sqlite3.Error:
                run.answer += "\nConversation could not be saved."
        run.latency_ms = round(run.latency_ms + 1000 * (perf_counter() - started), 3)
        return run.snapshot()
