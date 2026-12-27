"""Loopback-only HTTP pilot for Together. No cloud or external account connection."""

from __future__ import annotations

import argparse
import errno
import getpass
import json
import re
import time
from contextlib import closing
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .core import SESSION_SECONDS, Store, TogetherError
from . import archive, family_records, home_bridge, parenting_schedule, schedule_requests, supperlist_connector
from .local_home_data import data_root, database, records_path


DEFAULT_DATA = data_root() / "together.sqlite"
ASSETS = {
    "/": ("home.html", "text/html; charset=utf-8"),
    "/legacy": ("index.html", "text/html; charset=utf-8"),
    "/parent_session.js": ("parent_session.js", "text/javascript; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/home": ("home.html", "text/html; charset=utf-8"),
    "/home.js": ("home.js", "text/javascript; charset=utf-8"),
    "/home.css": ("home.css", "text/css; charset=utf-8"),
    "/kids": ("kids.html", "text/html; charset=utf-8"),
    "/kids.js": ("kids.js", "text/javascript; charset=utf-8"),
    "/kids.css": ("kids.css", "text/css; charset=utf-8"),
}


class TogetherServer(ThreadingHTTPServer):
    def __init__(self, address, store: Store, public_origin: str | None = None,
                 private_meal_owner: str | None = None):
        if private_meal_owner not in (None, "parent_one", "parent_two"):
            raise ValueError("Choose the parent who controls this private meal host.")
        self.private_meal_owner = private_meal_owner
        self.private_record_owner = private_meal_owner or ("parent_one" if not public_origin else None)
        self.public_origin = None
        self.public_host = None
        if public_origin:
            public_origin = public_origin.rstrip("/")
            url = urlsplit(public_origin)
            if (url.scheme != "https" or not url.hostname or url.username or url.password
                    or url.path or url.query or url.fragment):
                raise ValueError("The public origin must be an HTTPS address without a path.")
            self.public_origin = public_origin.rstrip("/")
            self.public_host = url.netloc
        super().__init__(address, TogetherHandler)
        self.store = store
        self.records_path = records_path(store.path)
        self.supperlist = supperlist_connector.Connector(store)


class TogetherHandler(BaseHTTPRequestHandler):
    server: TogetherServer

    def common_headers(self, content_type: str):
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; "
                         "style-src 'self'; connect-src 'self'; img-src 'self' data:; "
                         "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")

    def send_bytes(self, status: int, data: bytes, content_type: str,
                   cookie: str | None = None):
        self.send_response(status)
        self.common_headers(content_type)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, status: int, data: dict, cookie: str | None = None):
        self.send_bytes(status, json.dumps(data, separators=(",", ":")).encode(),
                        "application/json; charset=utf-8", cookie)

    def valid_host(self) -> bool:
        return self.headers.get("Host", "") in {
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
            self.server.public_host,
        }

    def valid_origin(self) -> bool:
        origin = self.headers.get("Origin")
        return not origin or origin in {
            f"http://127.0.0.1:{self.server.server_port}",
            f"http://localhost:{self.server.server_port}",
            self.server.public_origin,
        }

    def session_cookie(self, name: str, value: str, age: int) -> str:
        secure = "; Secure" if self.headers.get("Host") == self.server.public_host else ""
        return f"{name}={value}; HttpOnly; SameSite=Strict; Path=/; Max-Age={age}{secure}"

    def token(self) -> str:
        jar = cookies.SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie", ""))
            return jar["together_session"].value if "together_session" in jar else ""
        except cookies.CookieError:
            return ""

    def current_user(self) -> dict | None:
        return self.server.store.session(self.token())

    def child_token(self) -> str:
        jar = cookies.SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie", ""))
            return jar["together_child"].value if "together_child" in jar else ""
        except cookies.CookieError:
            return ""

    def json_body(self, max_bytes: int = 16384) -> dict:
        if self.headers.get("Content-Type", "").split(";", 1)[0].strip() != "application/json":
            raise TogetherError("Send JSON.")
        if self.headers.get("Transfer-Encoding"):
            raise TogetherError("Chunked requests are unsupported.")
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError as exc:
            raise TogetherError("Invalid request length.") from exc
        if not 0 <= length <= max_bytes:
            raise TogetherError("Request is too large.")
        try:
            payload = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeError) as exc:
            raise TogetherError("Invalid JSON.") from exc
        if not isinstance(payload, dict):
            raise TogetherError("Expected an object.")
        return payload

    def do_GET(self):
        if not self.valid_host():
            return self.send_json(403, {"error": "Invalid host."})
        route = self.path.split("?", 1)[0]
        if route in ASSETS:
            name, mime = ASSETS[route]
            return self.send_bytes(200, (Path(__file__).parent / name).read_bytes(), mime)
        if route == "/api/setup/status":
            return self.send_json(200, {"needs_setup": self.server.store.counts()[0] == 0})
        if route == "/api/state":
            user = self.current_user()
            if not user:
                return self.send_json(401, {"error": "Sign in to continue."})
            state = self.server.store.view(user["id"])
            return self.send_json(200, {"user": user, "csrf": user["csrf"], **state})
        if route == "/api/home/state":
            user = self.current_user()
            if not user or user["username"] not in ("parent_one", "parent_two"):
                return self.send_json(401, {"error": "Parent sign-in required."})
            try:
                return self.send_json(200, {"user": user, "csrf": user["csrf"],
                                            "parent_names": self.server.store.parent_names(),
                                            "private_records_available": user["username"] == self.server.private_record_owner,
                                            **home_bridge.snapshot(user["username"], self.server.records_path)})
            except (OSError, ValueError, TypeError):
                return self.send_json(503, {"error": "Home family sources are unavailable."})
        if route == "/api/home/supperlist":
            user = self.current_user()
            if not user or user["username"] not in ("parent_one", "parent_two"):
                return self.send_json(401, {"error": "Parent sign-in required."})
            if user["username"] != self.server.private_meal_owner:
                return self.send_json(200, {"connected": False, "hosted_elsewhere": True})
            status = self.server.supperlist.status(user["id"])
            if not status["connected"]:
                return self.send_json(200, status)
            params = parse_qs(urlsplit(self.path).query)
            try:
                from datetime import datetime, timedelta
                local_day = datetime.now().astimezone().date()
                start = (params.get("from") or [local_day.isoformat()])[0]
                end = (params.get("to") or [(local_day + timedelta(days=30)).isoformat()])[0]
                return self.send_json(200, self.server.supperlist.meals(user["id"], start, end))
            except supperlist_connector.ConnectorError as exc:
                return self.send_json(503, {"connected": True, "error": str(exc)})
        if route in ("/api/home/export", "/api/home/report"):
            user = self.current_user()
            if not user or user["username"] not in ("parent_one", "parent_two"):
                return self.send_json(401, {"error": "Parent sign-in required."})
            try:
                with closing(database(self.server.records_path)) as db:
                    document = archive.build(db, user["username"])
                data = (archive.printable(document) if route == "/api/home/report" else
                        json.dumps(document, ensure_ascii=False, indent=2).encode("utf-8"))
            except (OSError, ValueError, TypeError):
                return self.send_json(503, {"error": "Together records are unavailable."})
            self.send_response(200)
            self.common_headers("text/html; charset=utf-8" if route == "/api/home/report"
                                else "application/json; charset=utf-8")
            if route == "/api/home/export":
                self.send_header("Content-Disposition", 'attachment; filename="together-export.json"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if route == "/api/child/state":
            session = self.server.store.child_session(self.child_token())
            if not session:
                return self.send_json(401, {"error": "Pair this tablet with a parent."})
            try:
                return self.send_json(200, {"child": session["child"], "csrf": session["csrf"],
                                            **home_bridge.child_snapshot(session["child"], self.server.records_path)})
            except (OSError, ValueError, TypeError):
                return self.send_json(503, {"error": "Family sources are unavailable."})
        self.send_json(404, {"error": "Not found."})

    def do_POST(self):
        if not self.valid_host() or not self.valid_origin():
            return self.send_json(403, {"error": "Request origin is not allowed."})
        route = self.path.split("?", 1)[0]
        try:
            payload = self.json_body(1_500_000 if route == "/api/child/post" else 16384)
            if route == "/api/setup":
                user_id = self.server.store.create_first_parent(payload.get("display_name"),
                                                                  payload.get("password"))
                token, _ = self.server.store.new_session(user_id)
                return self.send_json(201, {"ok": True},
                    self.session_cookie("together_session", token, SESSION_SECONDS))
            if route == "/api/child/pair":
                paired = self.server.store.consume_child_code(payload.get("code", ""), self.token())
                if not paired:
                    time.sleep(0.25)
                    return self.send_json(401, {"error": "Pairing code expired or incorrect."})
                child, token, _ = paired
                return self.send_json(200, {"child": child},
                    self.session_cookie("together_child", token, 30*86400))
            if route == "/api/home/accept-invite":
                user_id = self.server.store.accept_parent_invite(payload.get("code"),
                                                                  payload.get("password"),
                                                                  payload.get("display_name", "Parent Two"))
                token, _ = self.server.store.new_session(user_id)
                return self.send_json(200, {"ok": True},
                    self.session_cookie("together_session", token, SESSION_SECONDS))
            if route == "/api/recovery/hint":
                return self.send_json(200, {"hint": self.server.store.recovery_hint(payload.get("username"))})
            if route == "/api/recovery/reset":
                try:
                    self.server.store.recover_password(payload.get("username"), payload.get("code"),
                                                      payload.get("password"))
                except TogetherError:
                    time.sleep(0.25)
                    raise
                return self.send_json(200, {"ok": True})
            if route in ("/api/child/post", "/api/child/logout"):
                session = self.server.store.child_session(self.child_token())
                if not session:
                    return self.send_json(401, {"error": "Pair this tablet with a parent."})
                if self.headers.get("X-Together-CSRF") != session["csrf"]:
                    return self.send_json(403, {"error": "Refresh and try again."})
                if route == "/api/child/logout":
                    self.server.store.end_child_session(self.child_token())
                    return self.send_json(200, {"ok": True},
                        self.session_cookie("together_child", "", 0))
                with closing(database(self.server.records_path)) as db:
                    post_id = home_bridge.together_mailbox.create_child(db, session["child"],
                        payload.get("kind"), payload.get("body"), payload.get("image"))
                return self.send_json(201, {"id": post_id, "state": "parent_inbox"})
            if route == "/api/login":
                username = payload.get("username", "")
                password = payload.get("password", "")
                if not isinstance(username, str) or not isinstance(password, str):
                    raise TogetherError("Invalid sign-in.")
                user = self.server.store.authenticate(username, password)
                if not user:
                    time.sleep(0.25)
                    return self.send_json(401, {"error": "Username or password was not recognized."})
                token, _ = self.server.store.new_session(user["id"])
                return self.send_json(200, {"ok": True},
                                      self.session_cookie("together_session", token, SESSION_SECONDS))
            user = self.current_user()
            if not user:
                return self.send_json(401, {"error": "Sign in to continue."})
            if self.headers.get("X-Together-CSRF") != user["csrf"]:
                return self.send_json(403, {"error": "Refresh this page and try again."})
            if route == "/api/home/account/name":
                self.server.store.change_sign_in_name(user["id"],
                    payload.get("current_password"), payload.get("display_name"))
                return self.send_json(200, {"ok": True})
            if route == "/api/logout":
                self.server.store.end_session(self.token())
                return self.send_json(200, {"ok": True},
                                      self.session_cookie("together_session", "", 0))
            if route == "/api/home/recovery":
                if user["username"] not in ("parent_one", "parent_two"):
                    return self.send_json(403, {"error": "Parent account required."})
                code = self.server.store.configure_recovery(user["id"],
                    payload.get("current_password"), payload.get("hint", ""))
                return self.send_json(200, {"code": code})
            if route == "/api/home/parent-post":
                if user["username"] not in ("parent_one", "parent_two"):
                    return self.send_json(403, {"error": "Parent account required."})
                with closing(database(self.server.records_path)) as db:
                    post_id = home_bridge.together_mailbox.create_parent(
                        db, user["username"], payload.get("child"), payload.get("body"))
                return self.send_json(201, {"id": post_id, "state": "pending_parent"})
            if route == "/api/home/invite":
                if user["username"] != "parent_one":
                    return self.send_json(403, {"error": "Only Parent One can prepare this invite."})
                return self.send_json(200, {"code": self.server.store.create_parent_invite(),
                                            "expires_in_hours": 24})
            if route == "/api/home/decide":
                if user["username"] not in ("parent_one", "parent_two"):
                    return self.send_json(403, {"error": "Parent account required."})
                with closing(database(self.server.records_path)) as db:
                    home_bridge.together_mailbox.decide(db, payload.get("id"),
                        user["username"], payload.get("approve"))
                return self.send_json(200, {"ok": True})
            if route == "/api/home/meal-store":
                if user["username"] not in ("parent_one", "parent_two"):
                    return self.send_json(403, {"error": "Parent account required."})
                with closing(database(self.server.records_path)) as db:
                    home_bridge.together_plans.set_pickup_store(db, user["username"],
                                                               payload.get("store"))
                return self.send_json(200, {"ok": True})
            if route in ("/api/home/family-record", "/api/home/family-record-action",
                         "/api/home/family-info-revise", "/api/home/family-handoff-revise"):
                if user["username"] not in ("parent_one", "parent_two"):
                    return self.send_json(403, {"error": "Parent account required."})
                if (route == "/api/home/family-record" and payload.get("visibility", "private") == "private"
                        and user["username"] != self.server.private_record_owner):
                    return self.send_json(403, {"error":
                        "Save private records only on a device you control; this shared server keeps shared entries."})
                with closing(database(self.server.records_path)) as db:
                    if route == "/api/home/family-record":
                        record_id = family_records.create(db, user["username"], payload)
                        return self.send_json(201, {"id": record_id})
                    if route == "/api/home/family-record-action":
                        family_records.act(db, user["username"], payload.get("id"),
                                           payload.get("action"), payload.get("note", ""))
                    elif route == "/api/home/family-info-revise":
                        family_records.revise_info(db, user["username"], payload.get("id"), payload)
                    else:
                        family_records.revise_handoff(db, user["username"], payload.get("id"), payload)
                return self.send_json(200, {"ok": True})
            if route in ("/api/home/schedule", "/api/home/schedule-response"):
                if user["username"] not in ("parent_one", "parent_two"):
                    return self.send_json(403, {"error": "Parent account required."})
                with closing(database(self.server.records_path)) as db:
                    if route == "/api/home/schedule":
                        request_id, overlap = schedule_requests.create(db, user["username"], payload)
                        return self.send_json(201, {"id": request_id, "conflicts": overlap})
                    schedule_requests.respond(db, user["username"], payload.get("id"),
                                              payload.get("action"), payload.get("note", ""))
                return self.send_json(200, {"ok": True})
            if route in ("/api/home/rotation", "/api/home/rotation-response"):
                if user["username"] not in ("parent_one", "parent_two"):
                    return self.send_json(403, {"error": "Parent account required."})
                with closing(database(self.server.records_path)) as db:
                    if route == "/api/home/rotation":
                        rotation_id = parenting_schedule.propose(db, user["username"], payload)
                        return self.send_json(201, {"id": rotation_id})
                    parenting_schedule.respond(db, user["username"], payload.get("id"),
                                                payload.get("action"), payload.get("note", ""))
                return self.send_json(200, {"ok": True})
            if route == "/api/home/supperlist/connect":
                if user["username"] not in ("parent_one", "parent_two"):
                    return self.send_json(403, {"error": "Parent account required."})
                if user["username"] != self.server.private_meal_owner:
                    return self.send_json(403, {"error": "Connect private Supperlist meals on a device you control."})
                status = self.server.supperlist.connect(user["id"], payload.get("code"))
                return self.send_json(200, status)
            if route == "/api/home/supperlist/disconnect":
                if user["username"] not in ("parent_one", "parent_two"):
                    return self.send_json(403, {"error": "Parent account required."})
                self.server.supperlist.disconnect(user["id"])
                return self.send_json(200, {"connected": False})
            if route == "/api/home/supperlist/meal":
                if user["username"] not in ("parent_one", "parent_two"):
                    return self.send_json(403, {"error": "Parent account required."})
                if user["username"] != self.server.private_meal_owner:
                    return self.send_json(403, {"error": "Save private Supperlist meals on a device you control."})
                item=self.server.supperlist.create_private_meal(
                    user["id"],payload.get("meal"),payload.get("request_key"))
                return self.send_json(201, {"source":"supperlist","meal":item})
            if route in ("/api/home/plan", "/api/home/plan-decision",
                         "/api/home/plan-complete", "/api/home/plan-reply"):
                if user["username"] not in ("parent_one", "parent_two"):
                    return self.send_json(403, {"error": "Parent account required."})
                with closing(database(self.server.records_path)) as db:
                    if route == "/api/home/plan":
                        if (payload.get("kind") == "meal"
                                and payload.get("meal_visibility", "private") == "private"
                                and user["username"] != self.server.private_meal_owner):
                            return self.send_json(403, {"error":
                                "Save private meals on a device you control; this shared server only keeps shared meal plans."})
                        plan_id = home_bridge.together_plans.create(db, user["username"],
                            payload.get("kind"), payload.get("title"),
                            payload.get("detail", ""), payload.get("day", ""),
                            payload.get("start_time", ""), payload.get("end_time", ""),
                            payload.get("location", ""), payload.get("meal_slot", ""),
                            payload.get("meal_for", ""),
                            payload.get("meal_visibility", "private" if payload.get("kind") == "meal" else "shared"),
                            payload.get("grocery_items", ""))
                        return self.send_json(201, {"id": plan_id})
                    if route == "/api/home/plan-decision":
                        home_bridge.together_plans.decide(db, payload.get("id"),
                            user["username"], payload.get("agree"))
                    elif route == "/api/home/plan-complete":
                        home_bridge.together_plans.complete(db, payload.get("id"), user["username"])
                    else:
                        home_bridge.together_plans.reply(db, payload.get("id"),
                            user["username"], payload.get("body"))
                return self.send_json(200, {"ok": True})
            if route == "/api/items":
                item_id = self.server.store.create(user["id"], payload)
                return self.send_json(201, {"id": item_id})
            match = re.fullmatch(r"/api/items/([1-9][0-9]{0,17})/respond", route)
            if match:
                self.server.store.respond(user["id"], int(match.group(1)),
                                          payload.get("action"), payload.get("note", ""))
                return self.send_json(200, {"ok": True})
            match = re.fullmatch(r"/api/items/([1-9][0-9]{0,17})/reply", route)
            if match:
                self.server.store.reply(user["id"], int(match.group(1)), payload.get("note"))
                return self.send_json(200, {"ok": True})
            match = re.fullmatch(r"/api/items/([1-9][0-9]{0,17})/complete", route)
            if match:
                self.server.store.complete_task(user["id"], int(match.group(1)))
                return self.send_json(200, {"ok": True})
        except ValueError as exc:
            return self.send_json(400, {"error": str(exc)})
        self.send_json(404, {"error": "Not found."})


def main():
    parser = argparse.ArgumentParser(description="Local Together pilot")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA,
                        help="Account database file. Family records are stored beside this file.")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add-user", help="Create one of the two local accounts")
    add.add_argument("username")
    add.add_argument("display_name")
    reset = sub.add_parser("reset-password", help="Reset a local account password and sign out its sessions")
    reset.add_argument("username", choices=("parent_one", "parent_two"))
    serve = sub.add_parser("serve", help="Serve only on this laptop")
    serve.add_argument("--port", type=int, default=8767)
    serve.add_argument("--public-origin", help="HTTPS origin used by a trusted reverse proxy")
    serve.add_argument("--private-meal-owner", choices=("parent_one", "parent_two"),
                       help="Parent who controls this server and may store a private Supperlist grant")
    pair = sub.add_parser("pair-child", help="Print a one-use code for a child's browser")
    pair.add_argument("child", choices=("child_one", "child_two"))
    args = parser.parse_args()
    store = Store(args.data)
    if args.command == "add-user":
        users, shared = store.counts()
        if users == 1:
            print(f"The new account will be able to read {shared} existing Together items.")
            if input("Type SHARE to grant shared access: ").strip() != "SHARE":
                parser.error("Account creation canceled.")
        password = getpass.getpass("New password (at least 8 characters): ")
        again = getpass.getpass("Repeat password: ")
        if password != again:
            parser.error("Passwords did not match.")
        try:
            store.add_user(args.username, args.display_name, password)
        except TogetherError as exc:
            parser.error(str(exc))
        print("Local account created. No invitation or message was sent.")
    elif args.command == "reset-password":
        password = getpass.getpass("New password (at least 8 characters): ")
        again = getpass.getpass("Repeat password: ")
        if password != again:
            parser.error("Passwords did not match.")
        try:
            store.reset_password(args.username, password)
        except TogetherError as exc:
            parser.error(str(exc))
        user = store.authenticate(args.username, password)
        while True:
            hint = input("Optional password hint (shown on sign-in; never put your password here): ")
            try:
                code = store.configure_recovery(user["id"], password, hint)
                break
            except TogetherError as exc:
                print(exc)
        print("Password changed. Existing sign-ins were ended; plans and messages were kept.")
        print("Save this one-use backup code somewhere private:")
        print(code)
    elif args.command == "pair-child":
        print("Enter this code in the child's browser within 10 minutes:")
        print(store.pair_child_code(args.child))
    else:
        if not 1024 <= args.port <= 65535:
            parser.error("Choose a port from 1024 to 65535.")
        try:
            with TogetherServer(("127.0.0.1", args.port), store, args.public_origin,
                                args.private_meal_owner) as server:
                print(f"Together is available at http://127.0.0.1:{server.server_port}/", flush=True)
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
        except OSError as exc:
            if exc.errno == errno.EADDRINUSE:
                parser.error(f"Port {args.port} is already in use. If Together is open, use the existing server; do not start a second copy.")
            raise


if __name__ == "__main__":
    main()
