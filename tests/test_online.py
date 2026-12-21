"""Network-free tests, including the real SDK with a simulated HTTP response."""

import json
import os
import unittest
from importlib.util import find_spec
from types import SimpleNamespace
from unittest.mock import patch

from assistant.memory import Store
from assistant.orchestrator import Assistant


class OnlineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        memory = Store(":memory:")
        self.addCleanup(memory.close)
        self.bot = Assistant(memory, online=True)
        env = patch.dict(os.environ, {"OPENAI_API_KEY": ""})
        env.start()
        self.addCleanup(env.stop)

    async def test_personal_questions_never_reach_public_lookup(self):
        with patch("assistant.agents.research.lookup") as lookup:
            for prompt in ["What is my name?", "What is my next meeting?", "What is my address?"]:
                await self.bot.ask(prompt)
            lookup.assert_not_called()

    async def test_retry_fallback_and_failure(self):
        with (
            patch("assistant.agents.research.lookup", side_effect=TimeoutError),
            patch("asyncio.sleep"),
        ):
            result = await self.bot.ask("Research recursion")
            self.assertIn("Course notes", result["answer"])
            self.assertEqual(result["steps"][0]["attempts"], 2)
            missing = await self.bot.ask("Research pottery then study that for 2 days")
            self.assertEqual(missing["status"], "failed")
            self.assertEqual(missing["steps"][0]["attempts"], 2)
            self.assertEqual(missing["steps"][1]["status"], "skipped")

    async def test_retry_can_recover_without_using_course_notes(self):
        responses = [ConnectionError(), {"text": "Verified lookup result"}]
        with (
            patch("assistant.agents.research.lookup", side_effect=responses),
            patch("asyncio.sleep"),
        ):
            report = await self.bot.ask("Research recursion")
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["steps"][0]["attempts"], 2)
        self.assertIn("Verified lookup result", report["answer"])
        self.assertNotIn("Course notes", report["answer"])

    async def test_malformed_model_plan_does_not_trigger_a_write(self):
        os.environ["OPENAI_API_KEY"] = "test-only"
        bad = SimpleNamespace(type="function_call", name="submit_plan", arguments="{")
        response = SimpleNamespace(usage=None, status="completed", output=[bad])
        with patch("assistant.planner.propose", return_value=response):
            report = await self.bot.ask("Add task Revise")
        self.assertEqual(report["status"], "clarify")
        self.assertEqual(self.bot.state()["tasks"], [])

    async def test_model_unavailable(self):
        os.environ["OPENAI_API_KEY"] = "test-only"
        with patch("assistant.planner.propose", side_effect=ConnectionError("private detail")):
            report = await self.bot.ask("Show my tasks")
        self.assertEqual(report["status"], "completed")
        self.assertIn("local planning", report["answer"])
        self.assertNotIn("private detail", report["answer"])
        self.assertIsNone(report["usage"]["cost_usd"])

    @unittest.skipUnless(find_spec("openai"), "Install requirements.txt to test the model SDK")
    async def test_sdk_request_and_usage(self):
        import httpx
        from openai import AsyncOpenAI

        os.environ.update(
            OPENAI_API_KEY="test-only", INPUT_USD_PER_MILLION="1", OUTPUT_USD_PER_MILLION="2"
        )
        self.bot.store.record("unrelated private message", "old answer", "arrays")
        requests = []

        def respond(request):
            requests.append(json.loads(request.content))
            plan = {
                "steps": [
                    {"tool": "research", "args": {"query": "recursion"}},
                    {"tool": "study_plan", "args": {"topic": "recursion", "days": 2}},
                ]
            }
            return httpx.Response(
                200,
                json={
                    "id": "resp_1",
                    "object": "response",
                    "status": "completed",
                    "output": [
                        {
                            "type": "function_call",
                            "name": "submit_plan",
                            "call_id": "call_1",
                            "arguments": json.dumps(plan),
                        }
                    ],
                    "usage": {"input_tokens": 100, "output_tokens": 40, "total_tokens": 140},
                },
            )

        def client(**options):
            transport = httpx.MockTransport(respond)
            return AsyncOpenAI(http_client=httpx.AsyncClient(transport=transport), **options)

        with (
            patch("openai.AsyncOpenAI", client),
            patch("assistant.agents.research.lookup", return_value={"text": "test evidence"}),
        ):
            report = await self.bot.ask("Look up recursion and make me a two-day timetable")
        self.assertEqual(len(requests), 1)
        self.assertFalse(requests[0]["store"])
        self.assertNotIn("private message", requests[0]["input"])
        self.assertEqual(requests[0]["tools"][0]["name"], "submit_plan")
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["steps"][1]["args"]["resource"], "test evidence")
        self.assertAlmostEqual(report["usage"]["cost_usd"], 0.00018)
