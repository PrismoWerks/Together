import http.client
import json
import os
import stat
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from together import home_bridge, local_home_data
from together.core import Store, TogetherError
from together.server import TogetherServer


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "private" / "together.sqlite")
        self.parent_one = self.store.add_user("parent_one", "Parent One", "a long test password 1")
        self.parent_two = self.store.add_user("parent_two", "Parent Two", "a long test password 2")

    def make_item(self, author, scope="shared", section="kids", kind="proposal"):
        return self.store.create(author, dict(scope=scope, section=section, kind=kind,
                                              title="School pickup", body="Can you cover this?",
                                              due_date="2027-01-12"))

    def test_private_isolation_and_explicit_shared_visibility(self):
        private = self.make_item(self.parent_one, scope="private", kind="task")
        shared = self.make_item(self.parent_one)
        self.assertEqual({row["id"] for row in self.store.view(self.parent_one)["items"]},
                         {private, shared})
        self.assertEqual({row["id"] for row in self.store.view(self.parent_two)["items"]}, {shared})
        with self.assertRaises(TogetherError):
            self.store.reply(self.parent_two, private, "Can I see it?")
        with self.assertRaises(TogetherError):
            self.store.complete_task(self.parent_two, private)

    def test_proposal_requires_the_other_person(self):
        item = self.make_item(self.parent_one)
        with self.assertRaises(TogetherError):
            self.store.respond(self.parent_one, item, "agree")
        self.store.respond(self.parent_two, item, "agree")
        self.assertEqual(self.store.view(self.parent_one)["items"][0]["status"], "agreed")
        with self.assertRaises(TogetherError):
            self.store.respond(self.parent_two, item, "agree")

    def test_suggested_change_requires_a_new_acceptance(self):
        item = self.make_item(self.parent_one)
        with self.assertRaises(TogetherError):
            self.store.respond(self.parent_two, item, "suggest_change", "")
        self.store.respond(self.parent_two, item, "suggest_change", "Could we do 4 pm?")
        self.assertEqual(self.store.view(self.parent_one)["items"][0]["status"],
                         "change_suggested")
        with self.assertRaises(TogetherError):
            self.store.respond(self.parent_two, item, "agree")
        self.store.respond(self.parent_one, item, "agree")
        row = self.store.view(self.parent_two)["items"][0]
        self.assertEqual(row["status"], "agreed")
        self.assertEqual([e["action"] for e in row["events"]],
                         ["created", "suggest_change", "agree"])

    def test_reply_and_task_completion_have_attribution(self):
        question = self.make_item(self.parent_one, kind="question")
        task = self.make_item(self.parent_one, kind="task")
        self.store.reply(self.parent_two, question, "Yes, I can check.")
        self.store.complete_task(self.parent_two, task)
        rows = {r["id"]: r for r in self.store.view(self.parent_one)["items"]}
        self.assertEqual(rows[task]["status"], "done")
        self.assertEqual(rows[task]["events"][-1]["actor_name"], "Parent Two")
        self.assertEqual(rows[question]["events"][-1]["note"], "Yes, I can check.")

    def test_two_account_limit_and_passwords(self):
        self.assertIsNotNone(self.store.authenticate("parent_two", "a long test password 2"))
        self.assertIsNotNone(self.store.authenticate("parent two", "a long test password 2"))
        self.assertIsNone(self.store.authenticate("parent_two", "wrong password"))
        with self.assertRaises(TogetherError):
            self.store.add_user("third", "Third", "a long test password 3")

    def test_eight_character_minimum_across_account_and_reset_paths(self):
        fresh = Store(Path(self.temp.name) / "another" / "together.sqlite")
        with self.assertRaises(TogetherError):
            fresh.create_first_parent("Alex", "abcdefg")
        parent = fresh.create_first_parent("Alex", "abcdefgh")
        self.assertIsNotNone(fresh.authenticate("Alex", "abcdefgh"))
        with self.assertRaises(TogetherError):
            fresh.add_user("parent_two", "Morgan", "abcdefg")
        fresh.add_user("parent_two", "Morgan", "abcdefgh")
        with self.assertRaises(TogetherError):
            fresh.reset_password("parent_one", "abcdefg")
        fresh.reset_password("parent_one", "ijklmnop")
        code = fresh.configure_recovery(parent, "ijklmnop", "A fictional hint")
        with self.assertRaises(TogetherError):
            fresh.recover_password("Alex", code, "abcdefg")
        fresh.recover_password("Alex", code, "qrstuvwx")
        self.assertIsNotNone(fresh.authenticate("Alex", "qrstuvwx"))

    def test_sign_in_name_can_change_without_changing_parent_role(self):
        with self.assertRaises(TogetherError):
            self.store.change_sign_in_name(self.parent_one, "wrong password", "Alex")
        with self.assertRaises(TogetherError):
            self.store.change_sign_in_name(self.parent_one, "a long test password 1", "Parent Two")
        self.store.change_sign_in_name(self.parent_one, "a long test password 1", "Alex")
        user = self.store.authenticate("aLeX", "a long test password 1")
        self.assertEqual(user["username"], "parent_one")
        self.assertIsNone(self.store.authenticate("Parent One", "a long test password 1"))
        code = self.store.configure_recovery(self.parent_one, "a long test password 1", "A safe hint")
        self.assertEqual(self.store.recovery_hint("Alex"), "A safe hint")
        self.store.recover_password("alex", code, "a replacement test password")
        self.assertIsNotNone(self.store.authenticate("Alex", "a replacement test password"))

    def test_repeated_password_guesses_are_limited(self):
        for _ in range(10):
            self.assertIsNone(self.store.authenticate('parent_one', 'incorrect password'))
        self.assertIsNone(self.store.authenticate('parent_one', 'a long test password 1'))
        self.assertIsNone(self.store.authenticate('Parent One', 'a long test password 1'))

    def test_reset_clears_only_the_recovered_accounts_sign_in_limit(self):
        code = self.store.configure_recovery(self.parent_one, "a long test password 1", "")
        for name in ("parent_one", "parent_two"):
            for _ in range(10):
                self.assertIsNone(self.store.authenticate(name, "incorrect password"))
        self.store.recover_password("Parent One", code, "new fictional password")
        self.assertIsNotNone(self.store.authenticate("parent_one", "new fictional password"))
        self.assertIsNone(self.store.authenticate("parent_two", "a long test password 2"))
        self.store.reset_password("parent_two", "other fictional password")
        self.assertIsNotNone(self.store.authenticate("Parent Two", "other fictional password"))

    def test_password_reset_keeps_records_and_ends_existing_session(self):
        item = self.make_item(self.parent_one)
        token, _ = self.store.new_session(self.parent_one)
        old_code = self.store.configure_recovery(self.parent_one,
            "a long test password 1", "Old hint")
        self.store.reset_password("parent_one", "a replacement test password")
        self.assertIsNone(self.store.authenticate("parent_one", "a long test password 1"))
        self.assertIsNotNone(self.store.authenticate("parent_one", "a replacement test password"))
        self.assertIsNone(self.store.session(token))
        self.assertEqual(self.store.view(self.parent_one)["items"][0]["id"], item)
        self.assertEqual(self.store.recovery_hint("parent_one"), "")
        with self.assertRaises(TogetherError):
            self.store.recover_password("parent_one", old_code, "another long password")

    def test_hint_and_one_use_backup_code(self):
        token, _ = self.store.new_session(self.parent_one)
        with self.assertRaises(TogetherError):
            self.store.configure_recovery(self.parent_one, "wrong password", "A safe reminder")
        with self.assertRaises(TogetherError):
            self.store.configure_recovery(self.parent_one, "a long test password 1",
                                          "a long test password 1")
        code = self.store.configure_recovery(self.parent_one, "a long test password 1",
                                             "My own reminder")
        self.assertEqual(self.store.recovery_hint("parent_one"), "My own reminder")
        self.assertEqual(self.store.recovery_hint("unknown"), "")
        with self.assertRaises(TogetherError):
            self.store.recover_password("parent_one", "x" * 32, "a newer long password")
        self.store.recover_password("parent_one", code, "a newer long password")
        self.assertIsNone(self.store.session(token))
        self.assertIsNone(self.store.authenticate("parent_one", "a long test password 1"))
        self.assertIsNotNone(self.store.authenticate("parent_one", "a newer long password"))
        self.assertEqual(self.store.recovery_hint("parent_one"), "My own reminder")
        with self.assertRaises(TogetherError):
            self.store.recover_password("parent_one", code, "yet another long password")

    def test_private_file_permissions_and_bad_types(self):
        self.assertEqual(stat.S_IMODE(self.store.path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.store.path.parent.stat().st_mode), 0o700)
        with self.assertRaises(TogetherError):
            self.store.create(self.parent_one, {"scope": [], "section": "kids", "kind": "task",
                                              "title": "Bad"})
        item = self.make_item(self.parent_one)
        with self.assertRaises(TogetherError):
            self.store.respond(self.parent_two, item, [])


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "private" / "together.sqlite")
        self.store.add_user("parent_one", "Parent One", "a long test password 1")
        self.server = TogetherServer(("127.0.0.1", 0), self.store,
                                     private_meal_owner="parent_two")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, method, route, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        headers = dict(headers or {})
        if body is not None:
            body = json.dumps(body)
            headers["Content-Type"] = "application/json"
        connection.request(method, route, body=body, headers=headers)
        response = connection.getresponse()
        data = response.read()
        result = (response.status, dict(response.getheaders()), json.loads(data))
        connection.close()
        return result

    def test_login_csrf_and_origin_gate(self):
        status, _, _ = self.call("GET", "/api/state")
        self.assertEqual(status, 401)
        status, _, _ = self.call("POST", "/api/login", {"username": "parent_one",
            "password": "a long test password 1"}, {"Origin": "https://other.example"})
        self.assertEqual(status, 403)
        status, headers, _ = self.call("POST", "/api/login", {"username": "parent_one",
            "password": "a long test password 1"})
        self.assertEqual(status, 200)
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        status, _, data = self.call("GET", "/api/state", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        item = {"scope": "private", "section": "us", "kind": "checkin",
                "title": "A private thought", "body": "For me"}
        status, _, _ = self.call("POST", "/api/items", item, {"Cookie": cookie})
        self.assertEqual(status, 403)
        status, _, _ = self.call("POST", "/api/items", item,
                                 {"Cookie": cookie, "X-Together-CSRF": data["csrf"]})
        self.assertEqual(status, 201)
        status, _, data = self.call("GET", "/api/state", headers={"Cookie": cookie})
        self.assertEqual(data["items"][0]["title"], "A private thought")

    def test_setup_status_is_closed_after_first_account(self):
        status, _, data = self.call("GET", "/api/setup/status")
        self.assertEqual((status, data), (200, {"needs_setup": False}))
        status, _, _ = self.call("POST", "/api/setup", {
            "display_name": "Alex", "password": "a long fictional password"})
        self.assertEqual(status, 400)

    def test_static_assets_have_security_headers(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        connection.request("GET", "/")
        response = connection.getresponse()
        body = response.read().decode()
        self.assertEqual(response.status, 200)
        self.assertIn("script-src 'self'", response.getheader("Content-Security-Policy"))
        self.assertIn("Our days, in one place", body)
        self.assertNotIn("/assets/", body)
        connection.close()

    def test_home_browser_requires_parent_session(self):
        status, _, _ = self.call("GET", "/api/home/state")
        self.assertEqual(status, 401)
        status, headers, _ = self.call("POST", "/api/login", {
            "username": "parent_one", "password": "a long test password 1"})
        self.assertEqual(status, 200)
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        with patch("together.server.home_bridge.snapshot", return_value={"calendar": [], "posts": []}):
            status, _, data = self.call("GET", "/api/home/state", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertEqual(data["calendar"], [])
        status, _, _ = self.call("POST", "/api/home/parent-post",
                                 {"child": "child_one", "body": "Test"}, {"Cookie": cookie})
        self.assertEqual(status, 403)

    def test_parent_export_requires_sign_in_and_downloads_scoped_records(self):
        status, _, _ = self.call("GET", "/api/home/export")
        self.assertEqual(status, 401)
        _, headers, _ = self.call("POST", "/api/login", {
            "username": "parent_one", "password": "a long test password 1"})
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        with closing(local_home_data.database(self.store.path.with_name("home_shared.sqlite"))) as db:
            home_bridge.together_plans.create(db, "parent_one", "note", "Shared note")
            home_bridge.together_plans.create(db, "parent_two", "meal", "Private meal",
                day="2027-01-12", meal_visibility="private", meal_for="self")
        status, headers, data = self.call("GET", "/api/home/export", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers["Content-Disposition"])
        self.assertEqual([row["title"] for row in data["plans"]], ["Shared note"])

    def test_recovery_hint_and_reset_work_without_sign_in_but_setup_requires_auth(self):
        status, _, _ = self.call("POST", "/api/home/recovery",
                                  {"current_password": "a long test password 1", "hint": "Reminder"})
        self.assertEqual(status, 401)
        _, headers, _ = self.call("POST", "/api/login", {
            "username": "parent_one", "password": "a long test password 1"})
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        _, _, state = self.call("GET", "/api/state", headers={"Cookie": cookie})
        status, _, _ = self.call("POST", "/api/home/recovery", {
            "current_password": "a long test password 1", "hint": "Reminder"},
            {"Cookie": cookie})
        self.assertEqual(status, 403)
        status, _, result = self.call("POST", "/api/home/recovery", {
            "current_password": "a long test password 1", "hint": "Reminder"},
            {"Cookie": cookie, "X-Together-CSRF": state["csrf"]})
        self.assertEqual(status, 200)
        code = result["code"]
        status, _, hint = self.call("POST", "/api/recovery/hint", {"username": "parent_one"})
        self.assertEqual(status, 200)
        self.assertEqual(hint["hint"], "Reminder")
        status, _, _ = self.call("POST", "/api/recovery/reset", {
            "username": "parent_one", "code": "x" * 32,
            "password": "a replacement password"})
        self.assertEqual(status, 400)
        status, _, _ = self.call("POST", "/api/recovery/reset", {
            "username": "parent_one", "code": code, "password": "a replacement password"})
        self.assertEqual(status, 200)
        status, _, _ = self.call("GET", "/api/state", headers={"Cookie": cookie})
        self.assertEqual(status, 401)
        status, _, _ = self.call("POST", "/api/recovery/reset", {
            "username": "parent_one", "code": code, "password": "a replacement password 2"})
        self.assertEqual(status, 400)

    def test_parent_two_can_join_with_one_use_code_and_own_password(self):
        _, headers, _ = self.call("POST", "/api/login", {
            "username": "parent_one", "password": "a long test password 1"})
        parent_one = headers["Set-Cookie"].split(";", 1)[0]
        _, _, state = self.call("GET", "/api/state", headers={"Cookie": parent_one})
        status, _, _ = self.call("POST", "/api/home/invite", {}, {"Cookie": parent_one})
        self.assertEqual(status, 403)
        status, _, result = self.call("POST", "/api/home/invite", {},
            {"Cookie": parent_one, "X-Together-CSRF": state["csrf"]})
        self.assertEqual(status, 200)
        code = result["code"]
        self.assertEqual(len(code), 32)
        status, _, _ = self.call("POST", "/api/home/accept-invite",
            {"code": code, "password": "short"})
        self.assertEqual(status, 400)
        status, headers, _ = self.call("POST", "/api/home/accept-invite",
            {"code": code, "display_name": "Demo Other Parent",
             "password": "Parent Two chooses this password"})
        self.assertEqual(status, 200)
        parent_two = headers["Set-Cookie"].split(";", 1)[0]
        _, _, state = self.call("GET", "/api/state", headers={"Cookie": parent_two})
        self.assertEqual(state["user"]["username"], "parent_two")
        self.assertEqual(state["user"]["display_name"], "Demo Other Parent")
        status, _, _ = self.call("POST", "/api/home/accept-invite",
            {"code": code, "password": "Another valid password"})
        self.assertEqual(status, 400)
        status, _, _ = self.call("POST", "/api/home/invite", {},
            {"Cookie": parent_two, "X-Together-CSRF": state["csrf"]})
        self.assertEqual(status, 403)

    def test_child_pairing_is_one_use_and_child_api_has_no_parent_session(self):
        code = self.store.pair_child_code("child_one")
        status, _, _ = self.call("GET", "/api/child/state")
        self.assertEqual(status, 401)
        status, headers, _ = self.call("POST", "/api/child/pair", {"code": code})
        self.assertEqual(status, 200)
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        status, _, _ = self.call("POST", "/api/child/pair", {"code": code})
        self.assertEqual(status, 401)
        with patch("together.server.home_bridge.child_snapshot", return_value={"calendar": [], "posts": []}):
            status, _, data = self.call("GET", "/api/child/state", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertEqual(data["child"], "child_one")
        self.assertNotIn("user", data)
        status, _, _ = self.call("POST", "/api/child/post", {"kind": "note", "body": "Hi"},
                                 {"Cookie": cookie})
        self.assertEqual(status, 403)

    def test_pairing_signs_out_only_the_parent_session_on_this_browser(self):
        parent = self.store.authenticate("parent_one", "a long test password 1")
        tablet, _ = self.store.new_session(parent["id"])
        laptop, _ = self.store.new_session(parent["id"])
        headers = {"Cookie": "together_session=" + tablet}
        self.assertEqual(self.call("POST", "/api/child/pair", {"code": ""}, headers)[0], 401)
        self.assertIsNotNone(self.store.session(tablet))
        code = self.store.pair_child_code("child_one")
        self.assertEqual(self.call("POST", "/api/child/pair", {"code": code}, headers)[0], 200)
        self.assertEqual(self.call("GET", "/api/home/state", headers=headers)[0], 401)
        self.assertIsNotNone(self.store.session(laptop))

    def test_public_proxy_host_uses_secure_cookie_and_exact_origin(self):
        self.server.public_origin = "https://together.example.org"
        self.server.public_host = "together.example.org"
        host = {"Host": "together.example.org", "Origin": "https://together.example.org"}
        status, headers, _ = self.call("POST", "/api/login", {
            "username": "parent_one", "password": "a long test password 1"}, host)
        self.assertEqual(status, 200)
        self.assertIn("Secure", headers["Set-Cookie"])
        status, _, _ = self.call("POST", "/api/login", {
            "username": "parent_one", "password": "a long test password 1"},
            {"Host": "together.example.org", "Origin": "https://wrong.example"})
        self.assertEqual(status, 403)
        status, _, _ = self.call("GET", "/", headers={"Host": "wrong.example"})
        self.assertEqual(status, 403)

    def test_custom_databases_in_one_directory_have_separate_records(self):
        path = self.store.path.with_name("demo.sqlite")
        with TogetherServer(("127.0.0.1", 0), Store(path)) as demo:
            self.assertEqual(demo.records_path, path.with_name("demo.sqlite.home_shared.sqlite"))
            self.assertNotEqual(demo.records_path, self.server.records_path)

    def test_server_uses_its_own_records_for_parents_children_and_exports(self):
        other_root = Path(self.temp.name) / "other"
        with patch.dict(os.environ, TOGETHER_DATA_DIR=str(other_root)), \
             patch.object(home_bridge, "_source", return_value={}):
            with closing(local_home_data.database()) as db:
                home_bridge.together_plans.create(db, "parent_one", "note", "Other household")
                home_bridge.together_mailbox.create_child(db, "child_one", "note", "Other tablet")

            token, csrf = self.store.new_session(self.store.authenticate(
                "parent_one", "a long test password 1")["id"])
            parent = {"Cookie": "together_session=" + token, "X-Together-CSRF": csrf}
            self.assertEqual(self.call("POST", "/api/home/plan",
                {"kind": "note", "title": "Local household"}, parent)[0], 201)
            code = self.store.pair_child_code("child_one")
            _, token, csrf = self.store.consume_child_code(code)
            child = {"Cookie": "together_child=" + token, "X-Together-CSRF": csrf}
            self.assertEqual(self.call("POST", "/api/child/post",
                {"kind": "note", "body": "Local tablet", "child": "child_two"}, child)[0], 201)
            for route in ("/api/home/state", "/api/home/export", "/api/child/state"):
                status, _, data = self.call("GET", route, headers=child if "child" in route else parent)
                self.assertEqual(status, 200)
                self.assertEqual([(r["child"], r["body"]) for r in data["posts"]],
                                 [("child_one", "Local tablet")])
                if "child" not in route:
                    self.assertEqual([r["title"] for r in data["plans"]], ["Local household"])
            with closing(local_home_data.database()) as db:
                self.assertEqual([r["title"] for r in home_bridge.together_plans.parent_feed(db)],
                                 ["Other household"])
                self.assertEqual([r["body"] for r in home_bridge.together_mailbox.parent_feed(db)],
                                 ["Other tablet"])

    def test_parent_plan_round_trip_and_child_isolation(self):
        self.store.add_user("parent_two", "Parent Two", "a long test password 2")
        with patch.object(home_bridge, "_source", return_value={}):
            status, headers, _ = self.call("POST", "/api/login", {
                "username": "parent_one", "password": "a long test password 1"})
            self.assertEqual(status, 200)
            parent_one = headers["Set-Cookie"].split(";", 1)[0]
            _, _, state = self.call("GET", "/api/home/state", headers={"Cookie": parent_one})
            own = {"Cookie": parent_one, "X-Together-CSRF": state["csrf"]}
            status, _, _ = self.call("POST", "/api/home/plan", {
                "kind": "meal", "title": "Private dinner", "day": "2026-12-18",
                "meal_visibility": "private"}, own)
            self.assertEqual(status, 403)
            status, _, _ = self.call("POST", "/api/home/plan", {
                "kind": "meal", "title": "Tacos", "day": "2026-12-18"},
                {"Cookie": parent_one})
            self.assertEqual(status, 403)
            status, _, result = self.call("POST", "/api/home/plan", {
                "kind": "meal", "title": "Tacos", "day": "2026-12-18",
                "start_time": "18:00", "location": "Home", "meal_visibility": "shared"}, own)
            self.assertEqual(status, 201)
            plan_id = result["id"]
            _, _, state = self.call("GET", "/api/home/state", headers={"Cookie": parent_one})
            self.assertEqual(state["plans"][0]["status"], "proposed")
            self.assertEqual(state["plans"][0]["start_time"], "18:00")
            self.assertEqual(state["plans"][0]["location"], "Home")
            self.assertIn("Tacos", [x["title"] for x in state["calendar"]])
            status, _, _ = self.call("POST", "/api/home/plan-decision",
                                     {"id": plan_id, "agree": True}, own)
            self.assertEqual(status, 400)
            _, headers, _ = self.call("POST", "/api/login", {
                "username": "parent_two", "password": "a long test password 2"})
            parent_two = headers["Set-Cookie"].split(";", 1)[0]
            _, _, state = self.call("GET", "/api/home/state", headers={"Cookie": parent_two})
            her_headers = {"Cookie": parent_two, "X-Together-CSRF": state["csrf"]}
            status, _, omitted = self.call("POST", "/api/home/plan", {
                "kind": "meal", "title": "Dinner without sharing choice", "day": "2026-12-20",
                "meal_slot": "dinner", "meal_for": "self"}, her_headers)
            self.assertEqual(status, 201)
            status, _, _ = self.call("POST", "/api/home/meal-store", {"store": "jewel"}, her_headers)
            self.assertEqual(status, 200)
            status, _, private = self.call("POST", "/api/home/plan", {
                "kind": "meal", "title": "Pasta at my house", "day": "2026-12-19",
                "meal_slot": "dinner", "meal_for": "children", "meal_visibility": "private"}, her_headers)
            self.assertEqual(status, 201)
            _, _, her_state = self.call("GET", "/api/home/state", headers={"Cookie": parent_two})
            self.assertEqual(her_state["pickup_store"], "jewel")
            self.assertIn(private["id"], [row["id"] for row in her_state["plans"]])
            self.assertEqual(next(row for row in her_state["plans"] if row["id"] == omitted["id"])["meal_visibility"], "private")
            _, _, his_state = self.call("GET", "/api/home/state", headers={"Cookie": parent_one})
            self.assertNotIn(private["id"], [row["id"] for row in his_state["plans"]])
            self.assertNotIn(omitted["id"], [row["id"] for row in his_state["plans"]])
            self.assertNotIn("Pasta at my house", [row["title"] for row in his_state["calendar"]])
            status, _, _ = self.call("POST", "/api/home/plan-decision",
                {"id": plan_id, "agree": True},
                her_headers)
            self.assertEqual(status, 200)
            code = self.store.pair_child_code("child_one")
            _, headers, _ = self.call("POST", "/api/child/pair", {"code": code})
            child_cookie = headers["Set-Cookie"].split(";", 1)[0]
            _, _, child = self.call("GET", "/api/child/state", headers={"Cookie": child_cookie})
            self.assertNotIn("Tacos", str(child))


class FirstRunHttpTests(unittest.TestCase):
    call = HttpTests.call

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "private" / "together.sqlite")
        self.server = TogetherServer(("127.0.0.1", 0), self.store)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def test_browser_setup_name_login_and_account_change(self):
        status, _, data = self.call("GET", "/api/setup/status")
        self.assertEqual((status, data), (200, {"needs_setup": True}))
        status, _, _ = self.call("POST", "/api/setup", {
            "display_name": "Alex", "password": "short"})
        self.assertEqual(status, 400)
        status, headers, _ = self.call("POST", "/api/setup", {
            "display_name": "Alex", "password": "a long fictional password"})
        self.assertEqual(status, 201)
        cookie = headers["Set-Cookie"].split(";", 1)[0]
        self.assertEqual(self.call("GET", "/api/setup/status")[2], {"needs_setup": False})
        self.assertEqual(self.call("POST", "/api/setup", {
            "display_name": "Morgan", "password": "another fictional password"})[0], 400)
        status, _, data = self.call("GET", "/api/state", headers={"Cookie": cookie})
        self.assertEqual((status, data["user"]["username"]), (200, "parent_one"))
        self.assertEqual(self.call("POST", "/api/home/account/name", {
            "display_name": "Taylor", "current_password": "a long fictional password"},
            {"Cookie": cookie})[0], 403)
        own = {"Cookie": cookie, "X-Together-CSRF": data["csrf"]}
        self.assertEqual(self.call("POST", "/api/home/account/name", {
            "display_name": "Taylor", "current_password": "wrong password"}, own)[0], 400)
        self.assertEqual(self.call("POST", "/api/home/account/name", {
            "display_name": "Taylor", "current_password": "a long fictional password"}, own)[0], 200)
        self.assertEqual(self.call("POST", "/api/login", {
            "username": "Alex", "password": "a long fictional password"})[0], 401)
        self.assertEqual(self.call("POST", "/api/login", {
            "username": "taylor", "password": "a long fictional password"})[0], 200)


if __name__ == "__main__":
    unittest.main()
