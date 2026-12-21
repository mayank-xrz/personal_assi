"""Behavioural checks on the same assistant used by both interfaces."""

import asyncio
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from assistant.agents import research
from assistant.memory import Store
from assistant.orchestrator import Assistant
from assistant.registry import LOCAL, TOOLS

DEMO = "Research recursion, plan 3 days of study, then email the plan to priya@example.com"


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = Store(":memory:", now=lambda: datetime(2026, 9, 14, 8))
        self.addCleanup(self.store.close)
        self.bot = Assistant(self.store)

    def sent(self):
        return self.store.conn.execute("SELECT * FROM emails WHERE folder='sent'").fetchall()

    async def test_approval_is_bound_to_one_payload_and_never_replays_actions(self):
        result = await self.bot.ask(DEMO)
        action = result["approval"]
        self.assertEqual(result["status"], "approval")
        self.assertEqual(len(self.bot.state()["events"]), 3)
        self.assertEqual(self.sent(), [])
        action["args"]["to"] = "other@example.com"
        with self.assertRaises(ValueError):
            await self.bot.approve("incorrect", True)
        with self.assertRaises(ValueError):
            await self.bot.approve(action["token"], "false")
        with self.assertRaises(ValueError):
            await self.bot.ask("Show my tasks")
        final = await self.bot.approve(action["token"], True)
        self.assertEqual(final["status"], "completed")
        self.assertEqual(self.sent()[0]["recipient"], "priya@example.com")
        self.assertEqual(self.sent()[0]["body"], final["steps"][1]["text"])
        self.assertIn(final["steps"][0]["text"], self.sent()[0]["body"])
        self.assertEqual(len(self.bot.state()["events"]), 3)
        with self.assertRaises(ValueError):
            await self.bot.approve(action["token"], True)
        self.assertEqual(len(self.sent()), 1)

    async def test_separate_decision_per_send_and_decline(self):
        first = await self.bot.ask(DEMO + " then email the plan to team@example.org")
        second = await self.bot.approve(first["approval"]["token"], True)
        self.assertEqual(second["status"], "approval")
        self.assertNotEqual(first["approval"]["token"], second["approval"]["token"])
        result = await self.bot.approve(second["approval"]["token"], False)
        self.assertEqual(result["status"], "declined")
        self.assertEqual(len(self.sent()), 1)
        self.assertIn("team@example.org declined", result["answer"])

    async def test_memory_survives_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.sqlite3"
            first = Store(path)
            try:
                await Assistant(first).ask("Remember I study at 7 pm then research recursion")
            finally:
                first.close()
            restored = Store(path)
            try:
                result = await Assistant(restored).ask("Study that for 2 days")
                self.assertIn("19:00", result["answer"])
                self.assertIn("recursion", result["answer"])
            finally:
                restored.close()

    async def test_block_ambiguous_actions_before_any_write(self):
        for message in [
            "Add task Review then study arrays for 20 days",
            "Study arrays for 2 weeks",
            "Study arrays for -1 days",
            "Read email 1 then draft email to a@example.org about Cost: $1",
            "Show my tasks" + " then show my tasks" * 8,
        ]:
            with self.subTest(message=message):
                result = await self.bot.ask(message)
                self.assertEqual(result["status"], "clarify")
                self.assertEqual(self.bot.state()["tasks"], [])
                self.assertEqual(self.bot.state()["events"], [])

    async def test_partial_failure_stops_the_sequence(self):
        report = await self.bot.ask("Add task Revise then complete task 15 then study arrays")
        self.assertEqual(report["status"], "partial")
        self.assertEqual([s["status"] for s in report["steps"]], ["completed", "failed", "skipped"])
        self.assertEqual(len(self.bot.state()["tasks"]), 1)
        self.assertEqual(self.bot.state()["events"], [])

    async def test_conflict_feedback_is_a_suggestion(self):
        await self.bot.ask("Schedule a lab tomorrow at 5 pm for 30 minutes")
        clash = await self.bot.ask("Schedule a meeting tomorrow at 5 pm")
        self.assertEqual(clash["status"], "failed")
        self.assertIn("17:30", clash["answer"])
        self.assertEqual(len(self.bot.state()["events"]), 1)

    async def test_clarify_malformed_or_invented_plans(self):
        for bad in [
            {"tool": "unknown", "args": {}},
            {"tool": "add_task", "args": {"title": "A", "approved": True}},
            {"tool": "study_plan", "args": {"topic": "trees", "resource": "$2"}},
            {
                "tool": "send_email",
                "args": {"to": "x@example.com", "subject": "test", "body": "test"},
            },
        ]:
            steps = [{"tool": "add_task", "args": {"title": "Test"}}, bad]
            with patch("assistant.planner.plan", return_value=steps):
                report = await self.bot.ask("Add task Test")
            self.assertEqual(report["status"], "clarify")
            self.assertEqual(self.bot.state()["tasks"], [])

    async def test_only_one_request_may_hold_approval(self):
        replies = await asyncio.gather(
            self.bot.ask(DEMO), self.bot.ask(DEMO), return_exceptions=True
        )
        self.assertEqual(sum(isinstance(item, ValueError) for item in replies), 1)
        self.assertEqual(len(self.bot.state()["events"]), 3)

    def test_registry_and_notes(self):
        self.assertEqual(set(TOOLS), set(LOCAL) | {"research"})
        self.assertIn("NumPy", research.local("the Python package numpy")["text"])
        self.assertIn("middle", research.local("binary search on arrays")["text"])
