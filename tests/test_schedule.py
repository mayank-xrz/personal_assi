import unittest
from datetime import datetime

from assistant.agents import calendar, tasks
from assistant.memory import Store


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2030, 4, 1, 9)
        self.store = Store(":memory:", now=lambda: self.now)
        self.addCleanup(self.store.close)

    def test_tasks_sort_by_deadline_then_completion(self):
        tasks.add_task(self.store, "Borrow a textbook")
        report = tasks.add_task(self.store, "Submit report", due="2030-04-02")
        task_id = report["task_id"]
        self.assertEqual(tasks.list_tasks(self.store)["tasks"][0]["id"], task_id)
        tasks.complete_task(self.store, task_id)
        last = tasks.list_tasks(self.store)["tasks"][-1]
        self.assertEqual((last["id"], last["done"]), (task_id, 1))
        with self.assertRaises(ValueError):
            tasks.complete_task(self.store, 999)

    def test_invalid_dates_are_rejected(self):
        for due in ["2030-04-31", "2030-03-31"]:
            with self.subTest(due=due), self.assertRaises(ValueError):
                tasks.add_task(self.store, "Submit report", due)
        for start in ["2030-04-01", "2030-04-01T08:00", "2030-04-01T18:00Z"]:
            with self.subTest(start=start), self.assertRaises(ValueError):
                calendar.schedule_meeting(self.store, "Lab", start)
        self.assertEqual(tasks.list_tasks(self.store)["tasks"], [])
        self.assertEqual(calendar.list_events(self.store)["events"], [])

    def test_meetings_can_touch_but_cannot_overlap(self):
        calendar.schedule_meeting(self.store, "Lab", "2030-04-02T10:00")
        calendar.schedule_meeting(self.store, "Viva", "2030-04-02T11:00")
        with self.assertRaisesRegex(ValueError, "overlap"):
            calendar.schedule_meeting(self.store, "Club", "2030-04-02T09:30", 120)
        self.assertEqual(len(calendar.list_events(self.store)["events"]), 2)

    def test_reminder_during_meeting_is_delivered_once(self):
        calendar.schedule_meeting(self.store, "Lab", "2030-04-01T10:00")
        calendar.set_reminder(self.store, "Take notes", "2030-04-01T10:15")
        self.assertEqual(calendar.due_reminders(self.store), [])
        self.now = datetime(2030, 4, 1, 10, 15)
        self.assertEqual(calendar.due_reminders(self.store), ["Take notes"])
        self.assertEqual(calendar.due_reminders(self.store), [])

    def test_study_plan_adapts_to_conflict_and_uses_preferences(self):
        self.store.set_pref("study_time", "16:00")
        self.store.set_pref("session_minutes", 30)
        calendar.schedule_meeting(self.store, "Club", "2030-04-02T16:00", 40)
        plan = tasks.study_plan(self.store, "Arrays", 2, resource="Use the lab handout.")
        first, second = plan["sessions"]
        self.assertEqual(first["start"], "2030-04-02T16:45")
        self.assertTrue(first["adjusted"])
        self.assertEqual(second["end"], "2030-04-03T16:30")
        self.assertNotEqual(first["title"], second["title"])
        self.assertIn("largest array element", first["title"])
        self.assertIn("lab handout", plan["text"])
        self.assertIn("moved from 16:00", plan["text"])
        self.assertEqual(len(calendar.list_events(self.store)["events"]), 3)

    def test_study_can_end_exactly_at_midnight(self):
        self.store.set_pref("study_time", "23:15")
        result = tasks.study_plan(self.store, "Pointers", 1)
        self.assertEqual(result["sessions"][0]["end"], "2030-04-03T00:00")

    def test_unavailable_second_day_rolls_back_first_day(self):
        calendar.schedule_meeting(self.store, "Workshop", "2030-04-03T18:00", 360)
        with self.assertRaisesRegex(ValueError, "No free slot"):
            tasks.study_plan(self.store, "Matrices", 3)
        kinds = [row["kind"] for row in calendar.list_events(self.store)["events"]]
        self.assertEqual(kinds, ["meeting"])
