"""Regular overnight rotation, agreement, and child projection checks."""

import os
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from . import archive, home_bridge, parenting_schedule, schedule_requests


WEEK_ONE = ["parent_one"] * 7
WEEK_TWO = ["parent_two"] * 7


class RotationTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_requires_complete_monday_pattern_and_other_parent_agreement(self):
        with self.assertRaises(ValueError):
            parenting_schedule.propose(self.db, "parent_one", dict(
                effective_day="2027-01-12", weeks=1, overnights=WEEK_ONE))
        with self.assertRaises(ValueError):
            parenting_schedule.propose(self.db, "parent_one", dict(
                effective_day="2027-01-11", weeks=2, overnights=WEEK_ONE))
        with self.assertRaises(ValueError):
            parenting_schedule.propose(self.db, "parent_one", dict(
                effective_day="2027-01-11", weeks=1, overnights=["parent_one"] * 6 + ["child_one"]))
        rotation_id = parenting_schedule.propose(self.db, "parent_one", dict(
            effective_day="2027-01-11", weeks=2, overnights=WEEK_ONE + WEEK_TWO))
        self.assertEqual(parenting_schedule.overnights_between(self.db, "2027-01-11", "2027-01-18"), [])
        with self.assertRaises(ValueError):
            parenting_schedule.respond(self.db, "parent_one", rotation_id, "agree")
        with self.assertRaises(ValueError):
            parenting_schedule.propose(self.db, "parent_two", dict(
                effective_day="2027-02-01", weeks=1, overnights=WEEK_TWO))
        parenting_schedule.respond(self.db, "parent_two", rotation_id, "agree")
        rows = parenting_schedule.overnights_between(self.db, "2027-01-17", "2027-01-25")
        self.assertEqual([row["owner"] for row in rows],
                         ["parent_one"] + ["parent_two"] * 7 + ["parent_one"])
        self.assertEqual(parenting_schedule.feed(self.db, "parent_one")[0]["events"][-1]["actor"],
                         "parent_two")
        with self.assertRaises(ValueError):
            parenting_schedule.respond(self.db, "parent_two", rotation_id, "decline", "Too late")

    def test_decline_preserves_old_pattern_and_future_change_keeps_history(self):
        first = parenting_schedule.propose(self.db, "parent_one", dict(
            effective_day="2027-01-11", weeks=1, overnights=WEEK_ONE))
        parenting_schedule.respond(self.db, "parent_two", first, "agree")
        declined = parenting_schedule.propose(self.db, "parent_two", dict(
            effective_day="2027-01-18", weeks=1, overnights=WEEK_TWO))
        parenting_schedule.respond(self.db, "parent_one", declined, "decline", "Review exchange details")
        self.assertEqual(parenting_schedule.overnights_between(self.db, "2027-01-18", "2027-01-18")[0]["owner"],
                         "parent_one")
        second = parenting_schedule.propose(self.db, "parent_two", dict(
            effective_day="2027-01-25", weeks=1, overnights=WEEK_TWO))
        parenting_schedule.respond(self.db, "parent_one", second, "agree")
        rows = parenting_schedule.overnights_between(self.db, "2027-01-24", "2027-01-26")
        self.assertEqual([row["owner"] for row in rows],
                         ["parent_one", "parent_two", "parent_two"])
        self.assertEqual(parenting_schedule.feed(self.db, "parent_one")[-1]["status"], "superseded")
        with self.assertRaises(ValueError):
            parenting_schedule.propose(self.db, "parent_one", dict(
                effective_day="2027-01-18", weeks=1, overnights=WEEK_ONE))

    def test_change_request_can_capture_agreed_baseline_without_changing_it(self):
        rotation_id = parenting_schedule.propose(self.db, "parent_one", dict(
            effective_day="2027-01-11", weeks=2, overnights=WEEK_ONE + WEEK_TWO))
        parenting_schedule.respond(self.db, "parent_two", rotation_id, "agree")
        request_id, _ = schedule_requests.create(self.db, "parent_two", dict(
            type="change", start_day="2027-01-12", end_day="2027-01-13",
            proposed_plan="Swap two overnights"))
        request = schedule_requests.feed(self.db, "parent_one")[0]
        self.assertEqual(request["id"], request_id)
        self.assertIn("Regular overnights", request["current_plan"])
        self.assertEqual(len(request["normal_overnights"]), 2)
        with self.assertRaises(ValueError):
            schedule_requests.create(self.db, "parent_two", dict(
                type="change", start_day="2027-01-10", end_day="2027-01-11",
                proposed_plan="Earlier change without a full baseline"))
        schedule_requests.respond(self.db, "parent_one", request_id, "decline", "Try next week")
        self.assertEqual(parenting_schedule.overnights_between(self.db, "2027-01-12", "2027-01-12")[0]["owner"],
                         "parent_one")
        agreed_id, _ = schedule_requests.create(self.db, "parent_two", dict(
            type="change", start_day="2027-01-14", proposed_plan="Agreed one-off exchange"))
        schedule_requests.respond(self.db, "parent_one", agreed_id, "agree")
        self.assertEqual(parenting_schedule.overnights_between(self.db, "2027-01-14", "2027-01-14")[0]["owner"],
                         "parent_one")
        self.assertEqual(len(archive.build(self.db, "parent_one")["rotations"]), 1)
        with self.assertRaises(ValueError):
            parenting_schedule.feed(self.db, "child_one")

    def test_child_only_sees_agreed_rotation_without_parent_proposal(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, TOGETHER_DATA_DIR=temp):
            with patch.object(home_bridge, "_source", return_value={}):
                today = date.today()
                monday = today - timedelta(days=today.weekday())
                with home_bridge.home_data.database() as db:
                    rotation_id = parenting_schedule.propose(db, "parent_one", dict(
                        effective_day=monday.isoformat(), weeks=1, overnights=WEEK_ONE))
                self.assertEqual(home_bridge.child_snapshot("child_one")["calendar"], [])
                with home_bridge.home_data.database() as db:
                    parenting_schedule.respond(db, "parent_two", rotation_id, "agree")
                child = home_bridge.child_snapshot("child_one")
                self.assertTrue(any(row["source"] == "Together rotation" for row in child["calendar"]))
                self.assertNotIn("events", str(child))


if __name__ == "__main__":
    unittest.main()
