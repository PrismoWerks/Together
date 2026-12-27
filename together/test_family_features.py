"""Privacy and decision checks for Together family and scheduling records."""

from __future__ import annotations

import sqlite3
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from together import archive, family_records, home_bridge, schedule_requests
from together.core import Store
from together.server import TogetherServer


class FamilyRecordsTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_private_info_stays_out_of_other_parent_feed_and_export(self):
        private = family_records.create(self.db, "parent_one", dict(kind="info", title="Private note",
            category="medical", body="Only in my account", visibility="private"))
        shared = family_records.create(self.db, "parent_two", dict(kind="info", title="School office",
            category="school", body="Call for pickup changes", visibility="shared"))
        self.assertEqual({r["id"] for r in family_records.feed(self.db, "parent_one")},
                         {private, shared})
        self.assertEqual({r["id"] for r in family_records.feed(self.db, "parent_two")}, {shared})
        with self.assertRaises(ValueError):
            family_records.revise_info(self.db, "parent_two", private,
                dict(title="Changed", category="medical", body="Wrong parent"))

    def test_expense_requires_two_person_payment_confirmation(self):
        id_ = family_records.create(self.db, "parent_one", dict(kind="expense", title="School supplies",
            day="2027-01-12", amount="24.50", share_percent=50, visibility="shared"))
        with self.assertRaises(ValueError):
            family_records.act(self.db, "parent_one", id_, "acknowledge")
        family_records.act(self.db, "parent_two", id_, "acknowledge")
        family_records.act(self.db, "parent_two", id_, "report_paid")
        self.assertEqual(family_records.feed(self.db, "parent_one")[0]["status"], "payment_reported")
        with self.assertRaises(ValueError):
            family_records.act(self.db, "parent_two", id_, "confirm_paid")
        family_records.act(self.db, "parent_one", id_, "confirm_paid")
        row = family_records.feed(self.db, "parent_two")[0]
        self.assertEqual(row["status"], "settled")
        self.assertEqual([event["action"] for event in row["events"]],
                         ["created", "acknowledge", "report_paid", "confirm_paid"])

    def test_info_revisions_keep_both_versions_and_drive_urls_are_restricted(self):
        with self.assertRaises(ValueError):
            family_records.create(self.db, "parent_one", dict(kind="info", title="Unsafe",
                category="school", link="https://example.com/private", visibility="shared"))
        id_ = family_records.create(self.db, "parent_one", dict(kind="info", title="School contact",
            category="school", body="Old number", visibility="shared"))
        family_records.revise_info(self.db, "parent_one", id_,
            dict(title="School contact", category="school", body="New number",
                 link="https://docs.google.com/document/d/example/edit"))
        events = family_records.feed(self.db, "parent_two")[0]["events"]
        self.assertEqual(events[0]["snapshot"]["body"], "Old number")
        self.assertEqual(events[1]["snapshot"]["body"], "New number")

    def test_handoff_other_parent_must_acknowledge(self):
        id_ = family_records.create(self.db, "parent_one", dict(kind="handoff", title="Friday pickup",
            day="2027-01-15", at_time="17:30", place="School", body="Parent Two picks up",
            bring="Coat and medication", visibility="shared"))
        with self.assertRaises(ValueError):
            family_records.act(self.db, "parent_one", id_, "acknowledge")
        family_records.act(self.db, "parent_two", id_, "acknowledge")
        self.assertEqual(family_records.feed(self.db, "parent_one")[0]["status"], "acknowledged")
        family_records.revise_handoff(self.db, "parent_one", id_, dict(title="Friday pickup",
            day="2027-01-15", at_time="18:00", place="School", body="New pickup time",
            bring="Coat and medication"))
        self.assertEqual(family_records.feed(self.db, "parent_two")[0]["status"], "proposed")
        family_records.act(self.db, "parent_two", id_, "comment", "I can do six")
        self.assertEqual([e["action"] for e in family_records.feed(self.db, "parent_one")[0]["events"]],
                         ["created", "acknowledge", "revised", "comment"])


class SchedulingTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_busy_details_stay_private_while_shared_window_flags_conflict(self):
        id_, _ = schedule_requests.create(self.db, "parent_one", dict(type="busy",
            start_day="2027-01-15", start_time="08:00", end_time="17:00",
            share_busy=True, private_note="Employer and shift", reason="work"))
        other = schedule_requests.feed(self.db, "parent_two")[0]
        self.assertEqual(other["id"], id_)
        self.assertEqual(other["private_note"], "")
        self.assertEqual(other["reason"], "")
        self.assertEqual(other["events"], [])
        self.assertNotIn("Employer and shift", str(archive.build(self.db, "parent_two")))
        self.assertIn("Employer and shift", str(archive.build(self.db, "parent_one")))
        _, overlap = schedule_requests.create(self.db, "parent_two", dict(type="change",
            start_day="2027-01-15", child="both", reason="work",
            current_plan="Friday pickup", proposed_plan="Pickup at 5:30"))
        self.assertTrue(any(item["type"] == "busy" for item in overlap))
        hidden, _ = schedule_requests.create(self.db, "parent_one", dict(type="busy",
            start_day="2027-01-16", share_busy=False, private_note="Private"))
        self.assertNotIn(hidden, {r["id"] for r in schedule_requests.feed(self.db, "parent_two")})

    def test_calendar_reuses_viewer_history_and_includes_last_supported_day(self):
        for day in ("2027-02-01", "9999-12-31"):
            schedule_requests.create(self.db, "parent_one", dict(
                type="vacation", start_day=day, proposed_plan="Visit the library"))
        requests = schedule_requests.feed(self.db, "parent_two")
        rows = schedule_requests.calendar_from_feed(requests)
        self.assertEqual([row["date"] for row in rows], ["9999-12-31", "2027-02-01"])
        for request in requests:
            self.assertEqual([e["snapshot"]["id"] for e in request["events"]], [request["id"]])

    def test_decline_never_changes_original_plan_and_silence_is_pending(self):
        id_, _ = schedule_requests.create(self.db, "parent_one", dict(type="vacation",
            start_day="2027-02-01", end_day="2027-02-05", reason="vacation",
            proposed_plan="Trip; normal rotation resumes Friday"))
        self.assertEqual(schedule_requests.feed(self.db, "parent_two")[0]["status"], "proposed")
        with self.assertRaises(ValueError):
            schedule_requests.respond(self.db, "parent_one", id_, "agree")
        schedule_requests.respond(self.db, "parent_two", id_, "decline", "Need a different return time")
        self.assertEqual(schedule_requests.feed(self.db, "parent_one")[0]["status"], "declined")
        self.assertEqual(schedule_requests.calendar_rows(self.db, "parent_one"), [])

    def test_emergency_ack_is_separate_from_agreement(self):
        id_, _ = schedule_requests.create(self.db, "parent_one", dict(type="emergency",
            start_day="2027-02-01", reason="illness", proposed_plan="Please cover pickup"))
        schedule_requests.respond(self.db, "parent_two", id_, "acknowledge")
        row = schedule_requests.feed(self.db, "parent_one")[0]
        self.assertEqual(row["status"], "proposed")
        self.assertEqual(row["acknowledged_by"], "parent_two")
        schedule_requests.respond(self.db, "parent_two", id_, "agree")
        self.assertEqual(schedule_requests.feed(self.db, "parent_one")[0]["status"], "agreed")
        schedule_requests.respond(self.db, "parent_one", id_, "comment", "Thank you")
        self.assertEqual(schedule_requests.feed(self.db, "parent_two")[0]["events"][-1]["note"], "Thank you")

    def test_printable_report_escapes_content(self):
        data = {"exported_for":"parent_one", "exported_at":"now", "plans":[], "posts":[],
                "family_records":[{"title":"<script>alert(1)</script>", "kind":"info"}],
                "schedule_requests":[]}
        html = archive.printable(data).decode()
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)


class FamilyHttpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.store = Store(root / "auth" / "together.sqlite")
        self.store.add_user("parent_one", "Parent One", "a long test password 1")
        self.store.add_user("parent_two", "Parent Two", "a long test password 2")
        self.source_patch = patch.object(home_bridge, "_source", return_value={})
        self.source_patch.start()
        self.addCleanup(self.source_patch.stop)
        self.server = TogetherServer(("127.0.0.1", 0), self.store)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        headers = dict(headers or {})
        if body is not None:
            body = json.dumps(body)
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=body, headers=headers)
        response = conn.getresponse()
        raw = response.read()
        status = response.status
        headers = dict(response.getheaders())
        conn.close()
        return status, headers, raw

    def login(self, username):
        status, headers, _ = self.call("POST", "/api/login",
            {"username": username, "password": f"a long test password {1 if username == 'parent_one' else 2}"})
        self.assertEqual(status, 200)
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        status, _, raw = self.call("GET", "/api/home/state", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        return {"Cookie": cookie, "X-Together-CSRF": json.loads(raw)["csrf"]}

    def test_parent_only_csrf_and_private_projection(self):
        status, _, _ = self.call("GET", "/api/home/report")
        self.assertEqual(status, 401)
        parent_one = self.login("parent_one")
        parent_two = self.login("parent_two")
        status, _, _ = self.call("POST", "/api/home/family-record",
            {"kind": "info", "title": "Private", "category": "other", "body": "Secret"},
            {"Cookie": parent_one["Cookie"]})
        self.assertEqual(status, 403)
        status, _, _ = self.call("POST", "/api/home/family-record",
            {"kind": "info", "title": "Private", "category": "other", "body": "Secret"},
            parent_one)
        self.assertEqual(status, 201)
        status, _, _ = self.call("POST", "/api/home/family-record",
            {"kind": "info", "title": "Parent Two private", "category": "other", "body": "Secret"},
            parent_two)
        self.assertEqual(status, 403)
        status, _, raw = self.call("GET", "/api/home/state", headers=parent_two)
        self.assertEqual(status, 200)
        self.assertNotIn("Private", raw.decode())
        status, _, raw = self.call("GET", "/api/home/export", headers=parent_two)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["family_records"], [])
        status, _, raw = self.call("GET", "/api/home/report", headers=parent_two)
        self.assertEqual(status, 200)
        self.assertNotIn("Secret", raw.decode())

    def test_schedule_request_is_visible_but_private_busy_note_is_not(self):
        parent_one = self.login("parent_one")
        parent_two = self.login("parent_two")
        status, _, _ = self.call("POST", "/api/home/schedule", {"type": "busy",
            "start_day": "2027-01-15", "start_time": "08:00", "end_time": "17:00",
            "private_note": "Employer secret", "share_busy": True}, parent_one)
        self.assertEqual(status, 201)
        status, _, raw = self.call("GET", "/api/home/state", headers=parent_two)
        self.assertEqual(status, 200)
        self.assertIn("2027-01-15", raw.decode())
        self.assertNotIn("Employer secret", raw.decode())

    def test_regular_rotation_needs_other_parent_and_csrf(self):
        parent_one = self.login("parent_one")
        parent_two = self.login("parent_two")
        payload = {"effective_day": "2027-01-11", "weeks": 1,
                   "overnights": ["parent_one"] * 7}
        status, _, _ = self.call("POST", "/api/home/rotation", payload)
        self.assertEqual(status, 401)
        status, _, _ = self.call("POST", "/api/home/rotation", payload,
                                 {"Cookie": parent_one["Cookie"]})
        self.assertEqual(status, 403)
        status, _, raw = self.call("POST", "/api/home/rotation", payload, parent_one)
        self.assertEqual(status, 201)
        rotation_id = json.loads(raw)["id"]
        status, _, raw = self.call("GET", "/api/home/state", headers=parent_two)
        self.assertEqual(status, 200)
        state = json.loads(raw)
        self.assertEqual(state["rotations"][0]["status"], "proposed")
        self.assertFalse(any(row["source"] == "Together rotation" for row in state["calendar"]))
        status, _, _ = self.call("POST", "/api/home/rotation-response",
                                  {"id": rotation_id, "action": "agree"}, parent_one)
        self.assertEqual(status, 400)
        status, _, _ = self.call("POST", "/api/home/rotation-response",
                                  {"id": rotation_id, "action": "agree"}, parent_two)
        self.assertEqual(status, 200)
        status, _, raw = self.call("GET", "/api/home/state", headers=parent_one)
        self.assertEqual(status, 200)
        self.assertTrue(any(row["source"] == "Together rotation" for row in json.loads(raw)["calendar"]))


if __name__ == "__main__":
    unittest.main()
