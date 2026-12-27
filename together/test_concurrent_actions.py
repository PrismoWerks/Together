"""Competing requests use separate connections, as they do on the HTTP server."""

import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from . import family_records, schedule_requests, together_mailbox, together_plans
from .core import Store


class ConcurrentActionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "home_shared.sqlite"
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)

    def test_one_pairing_code_creates_only_one_session(self):
        store = Store(self.root / "together.sqlite")
        code = store.pair_child_code("child_one")
        ready = threading.Barrier(6, timeout=5)

        def pair():
            ready.wait()
            return store.consume_child_code(code)

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = [job.result() for job in [pool.submit(pair) for _ in range(6)]]
        self.assertEqual([r[0] for r in results if r], ["child_one"])
        with closing(store.db()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM child_sessions").fetchone()[0], 1)

    def check_decision(self, first, second):
        # Hold a writer open until the second connection tries to write. A
        # decision made from a stale read would overwrite the first response.
        waiting = threading.Event()

        def attempt():
            with closing(sqlite3.connect(self.path)) as other:
                def trace(sql):
                    if sql.startswith(("BEGIN IMMEDIATE", "UPDATE ")):
                        waiting.set()

                other.set_trace_callback(trace)
                second(other)

        with ThreadPoolExecutor(max_workers=1) as pool:
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                future = pool.submit(attempt)
                self.assertTrue(waiting.wait(3))
                first(self.db)
            with self.assertRaises(ValueError):
                future.result(timeout=5)

    def test_plan_decision_cannot_be_replaced(self):
        plan = together_plans.create(self.db, "parent_one", "task", "Return library books")
        self.check_decision(
            lambda db: db.execute("UPDATE together_plans SET status='agreed',decided_by='parent_two' WHERE id=?", (plan,)),
            lambda db: together_plans.decide(db, plan, "parent_two", False))
        self.assertEqual(together_plans.parent_feed(self.db)[0]["status"], "agreed")

    def test_withdrawn_schedule_cannot_be_approved(self):
        request, _ = schedule_requests.create(self.db, "parent_one", dict(
            type="vacation", start_day="2027-02-01", proposed_plan="Lake trip"))
        self.check_decision(
            lambda db: db.execute("UPDATE together_schedule_requests SET status='withdrawn' WHERE id=?", (request,)),
            lambda db: schedule_requests.respond(db, "parent_two", request, "agree"))
        self.assertEqual(schedule_requests.feed(self.db, "parent_one")[0]["status"], "withdrawn")

    def test_handoff_cannot_be_answered_twice(self):
        record = family_records.create(self.db, "parent_one", dict(kind="handoff", title="Pickup",
            visibility="shared", day="2027-02-01", place="Library", body="Meet outside"))
        self.check_decision(
            lambda db: db.execute("UPDATE together_family_records SET status='needs_review' WHERE id=?", (record,)),
            lambda db: family_records.act(db, "parent_two", record, "acknowledge"))
        self.assertEqual(family_records.feed(self.db, "parent_one")[0]["status"], "needs_review")

    def test_declined_message_cannot_be_approved(self):
        post = together_mailbox.create_parent(self.db, "parent_one", "child_one", "Library day")
        self.check_decision(
            lambda db: db.execute("UPDATE together_posts SET state='declined' WHERE id=?", (post,)),
            lambda db: together_mailbox.decide(db, post, "parent_two", True))
        self.assertEqual(together_mailbox.child_feed(self.db, "child_one"), [])
