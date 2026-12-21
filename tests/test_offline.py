"""Check the offline grammar separately from tool execution and storage."""

import unittest
from datetime import datetime

from assistant.offline import plan

NOW = datetime(2028, 2, 28, 23, 58)


class OfflinePlannerTests(unittest.TestCase):
    def test_multi_agent_request(self):
        message = (
            "Research recursion, plan 3 days of study, then email the plan to priya@example.com"
        )
        research, study, email = plan(message, NOW, [])
        self.assertEqual(research, {"tool": "research", "args": {"query": "recursion"}})
        self.assertEqual(study["tool"], "study_plan")
        self.assertEqual(study["args"], {"topic": "recursion", "days": 3, "resource": "$1"})
        self.assertEqual(email["tool"], "send_email")
        self.assertEqual(
            email["args"],
            {"to": "priya@example.com", "subject": "Study plan for recursion", "body": "$2"},
        )

    def test_reference_is_specific_to_the_topic(self):
        message = (
            "Research arrays and linked lists; Research recursion; "
            "Study arrays and linked lists for 2 days"
        )
        steps = plan(message, NOW, [])
        self.assertEqual(steps[2]["args"]["resource"], "$1")
        self.assertEqual(steps[2]["args"]["days"], 2)

    def test_latest_topic_and_new_topic(self):
        recent = [{"topic": "arrays"}, {"topic": "loops"}, {"topic": ""}]
        step = plan("Study that for 2 days", NOW, recent)[0]
        self.assertEqual(step["args"], {"topic": "loops", "days": 2, "resource": ""})
        for message in [
            "Make a study plan for arrays for 4 days",
            "Create a 4-day study plan for arrays",
        ]:
            with self.subTest(message=message):
                step = plan(message, NOW, recent)[0]
                self.assertEqual(step["args"], {"topic": "arrays", "days": 4, "resource": ""})

    def test_preferences(self):
        steps = plan("Remember I study at 18:30 then I prefer 45 minute sessions", NOW, [])
        self.assertEqual(steps[0]["args"], {"key": "study_time", "value": "18:30"})
        self.assertEqual(steps[1]["args"], {"key": "session_minutes", "value": 45})
        self.assertEqual(plan("Remember I study at 6 pm", NOW, [])[0]["args"]["value"], "18:00")
        self.assertEqual(plan("Remember my name is Sam", NOW, [])[0]["args"]["value"], "Sam")

    def test_calendar_dates(self):
        meeting = plan("Schedule a team meeting tomorrow at 4 pm for 30 minutes", NOW, [])[0]
        self.assertEqual(
            meeting["args"], {"title": "team meeting", "start": "2028-02-29T16:00", "minutes": 30}
        )
        alarm = plan("Remind me to pack my laptop tomorrow at 9 am", NOW, [])[0]
        self.assertEqual(alarm["args"], {"title": "pack my laptop", "start": "2028-02-29T09:00"})
        alarm = plan("Remind me to rest in 5 minutes", NOW, [])[0]
        self.assertEqual(alarm["args"]["start"], "2028-02-29T00:03")
        alarm = plan("Remind me to rest in 1 minute", NOW.replace(second=59), [])[0]
        self.assertEqual(alarm["args"]["start"], "2028-02-29T00:00")

    def test_literal_title_and_email(self):
        steps = plan("Add task Read and complete task 1 due tomorrow then show my tasks", NOW, [])
        self.assertEqual(
            steps[0]["args"], {"title": "Read and complete task 1", "due": "2028-02-29"}
        )
        self.assertEqual(steps[1]["tool"], "list_tasks")
        body = "Read and complete task 1; then show my calendar.\nThanks!"
        (draft,) = plan("Draft email to priya@example.com about Lab: " + body, NOW, [])
        self.assertEqual(draft["args"]["body"], body)
        self.assertEqual(draft["tool"], "draft_email")

    def test_mail_folders_and_message(self):
        steps = plan("Show my inbox; Read email 1; Show my drafts; Show sent emails", NOW, [])
        self.assertEqual(steps[0]["tool"], "list_emails")
        self.assertEqual(steps[1], {"tool": "read_email", "args": {"email_id": 1}})
        self.assertEqual(steps[2]["args"], {"folder": "drafts"})
        self.assertEqual(steps[3]["args"], {"folder": "sent"})

    def test_incomplete_request_is_rejected(self):
        for message in [
            "",
            "Study that for 2 days",
            "Schedule a meeting tomorrow",
            "Remember I study at 6",
            "Remind me to revise on 2028-02-31 at 6 pm",
            "Add task Revise then do something",
            "Email the plan to priya@example.com",
            "Send email to priya@example.com",
        ]:
            with self.subTest(message=message), self.assertRaises(ValueError):
                plan(message, NOW, [])
