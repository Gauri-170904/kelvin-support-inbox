import json
from pathlib import Path
import unittest

from triage import build_queue


class ReviewQueueTests(unittest.TestCase):
    def setUp(self):
        sample = Path(__file__).with_name("client-inbox.json")
        self.payload = json.loads(sample.read_text(encoding="utf-8"))

    def test_each_sample_message_gets_one_decision_and_sensitive_cases_never_get_drafts(self):
        queue = build_queue(self.payload)
        messages = {message["message_id"]: message for message in queue["messages"]}
        self.assertEqual(len(queue["messages"]), 24)
        self.assertEqual(set(messages), {mail["id"] for mail in self.payload["inbox"]})
        self.assertEqual(
            {key for key, message in messages.items() if message["draft"]},
            {"m04", "m05", "m09", "m10", "m12", "m17", "m19", "m24"},
        )
        self.assertEqual(messages["m11"]["priority"], "urgent")
        self.assertEqual(messages["m08"]["route"], "Privacy & Warranty")
        self.assertEqual(messages["m03"]["route"], "Customer Escalations")
        self.assertEqual(messages["m20"]["route"], "Service Quality")
        self.assertEqual(messages["m15"]["related_message"], "m01")
        self.assertEqual(messages["m22"]["related_message"], "m12")
        self.assertEqual(messages["m05"]["evidence"]["slot"], "14:00-17:00")
        self.assertIn("14:00 and 17:00", messages["m05"]["draft"])

    def test_unsafe_ticket_matches_and_a_stale_snapshot_get_no_draft(self):
        for body, received in [
            ("SR-4008 status please", "2026-12-11T11:00:00+05:30"),
            ("SR-40160 status please", "2026-12-11T11:00:00+05:30"),
            ("SR-40087 or SR-40102 status please", "2026-12-11T11:00:00+05:30"),
            ("SR-40087 status please", "2026-12-10T11:00:00+05:30"),
            ("SR-40087 status please", "2026-12-12T08:00:00+05:30"),
            ("SR-40087 status please", "2026-12-12T06:00:00+05:30"),
            ("SR-40155 is it tomorrow?", "2026-12-11T11:00:00+05:30"),
        ]:
            with self.subTest(body=body, received=received):
                self.payload["inbox"] = [{"id": "probe", "subject": "Status", "body": body, "received": received}]
                result, = build_queue(self.payload)["messages"]
                self.assertEqual(result["action"], "review")
                self.assertIsNone(result["draft"])
                self.assertIsNone(result["evidence"])


if __name__ == "__main__":
    unittest.main()
