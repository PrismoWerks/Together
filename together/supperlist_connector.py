"""Account-scoped Supperlist connection for the Together parent browser.

Only the signed-in parent's own Supperlist grant is used. The backend URL is
fixed to the local service; users cannot turn this into an arbitrary URL fetch.
"""

from __future__ import annotations

import json
import re
import time
from datetime import date, timedelta
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .core import Store, TogetherError


BASE = "http://127.0.0.1:8766"


class ConnectorError(TogetherError):
    pass


def _request(path: str, method: str = "GET", payload: dict | None = None,
             token: str = "", request_key: str = "") -> dict:
    body = json.dumps(payload).encode() if payload is not None else None
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    if request_key:
        headers["Idempotency-Key"] = request_key
    request = Request(BASE + path, data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=4) as response:
            raw = response.read(1_000_001)
            if len(raw) > 1_000_000:
                raise ConnectorError("Supperlist returned too much data.")
            result = json.loads(raw)
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise ConnectorError("Supperlist connection expired or was revoked.") from exc
        raise ConnectorError("Supperlist could not complete that request.") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise ConnectorError("Supperlist is unavailable on this computer.") from exc
    except (ValueError, UnicodeError) as exc:
        raise ConnectorError("Supperlist returned an unreadable response.") from exc
    if not isinstance(result, dict):
        raise ConnectorError("Supperlist returned an unexpected response.")
    return result


class Connector:
    def __init__(self, store: Store):
        self.store = store
        with self.store.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS supperlist_connections (
                user_id INTEGER PRIMARY KEY REFERENCES users(id),
                account_id TEXT UNIQUE NOT NULL,
                account_username TEXT NOT NULL DEFAULT '',
                account_display_name TEXT NOT NULL DEFAULT '',
                bearer_token TEXT NOT NULL,
                scopes TEXT NOT NULL DEFAULT 'meal.read.own',
                expires_at INTEGER NOT NULL,
                connected_at INTEGER NOT NULL
            )""")
            columns={row[1] for row in db.execute("PRAGMA table_info(supperlist_connections)")}
            if "scopes" not in columns:
                db.execute("ALTER TABLE supperlist_connections ADD COLUMN scopes TEXT NOT NULL DEFAULT 'meal.read.own'")
            for field in ("account_username","account_display_name"):
                if field not in columns:
                    db.execute(f"ALTER TABLE supperlist_connections ADD COLUMN {field} TEXT NOT NULL DEFAULT ''")

    def _row(self, user_id: int) -> dict | None:
        with self.store.db() as db:
            row = db.execute("SELECT * FROM supperlist_connections WHERE user_id=?", (user_id,)).fetchone()
        return dict(row) if row else None

    def status(self, user_id: int) -> dict:
        row = self._row(user_id)
        if not row:
            return {"connected": False}
        return {"connected": True, "account_id": row["account_id"],
                "username":row["account_username"],
                "display_name":row["account_display_name"],
                "expires_at": row["expires_at"],
                "can_write": "meal.write.own" in row["scopes"].split(","),
                "expired": row["expires_at"] <= int(time.time())}

    def connect(self, user_id: int, code: object) -> dict:
        if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,64}", code):
            raise ConnectorError("Enter the one-use code from Supperlist.")
        result = _request("/api/account/redeem-code", "POST",
                          {"code": code, "client_id": "together"})
        token, account_id, scopes, expires = (result.get(key) for key in
                                              ("token", "account_id", "scopes", "expires_at"))
        username, display_name=result.get("username"),result.get("display_name")
        if (not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,100}", token)
                or not isinstance(account_id, str) or len(account_id) > 100
                or not isinstance(scopes, list) or "meal.read.own" not in scopes
                or not isinstance(username,str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}",username)
                or not isinstance(display_name,str) or not 1 <= len(display_name) <= 80
                or type(expires) is not int or expires <= int(time.time())):
            raise ConnectorError("Supperlist did not provide a usable meal connection.")
        with self.store.db() as db:
            local_user=db.execute("SELECT username FROM users WHERE id=?", (user_id,)).fetchone()
            if not local_user:
                raise ConnectorError("Sign in to Together first.")
            prior = db.execute("SELECT user_id FROM supperlist_connections WHERE account_id=?",
                               (account_id,)).fetchone()
            if prior and prior["user_id"] != user_id:
                raise ConnectorError("That Supperlist account is already connected to another parent.")
            if username != local_user["username"]:
                raise ConnectorError("Sign in to your own Supperlist account before connecting it.")
            db.execute("""INSERT INTO supperlist_connections
                (user_id,account_id,account_username,account_display_name,bearer_token,scopes,expires_at,connected_at)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                account_id=excluded.account_id,account_username=excluded.account_username,
                account_display_name=excluded.account_display_name,
                bearer_token=excluded.bearer_token,
                scopes=excluded.scopes,expires_at=excluded.expires_at,
                connected_at=excluded.connected_at""",
                (user_id, account_id, username, display_name, token,
                 ",".join(scopes), expires, int(time.time())))
        return self.status(user_id)

    def disconnect(self, user_id: int) -> None:
        """Forget the local grant. Supperlist revocation is a separate provider action."""
        with self.store.db() as db:
            db.execute("DELETE FROM supperlist_connections WHERE user_id=?", (user_id,))

    def meals(self, user_id: int, start: str, end: str) -> dict:
        row = self._row(user_id)
        if not row:
            raise ConnectorError("Connect your Supperlist account first.")
        if row["expires_at"] <= int(time.time()):
            raise ConnectorError("Supperlist connection expired. Connect it again.")
        try:
            first, last = date.fromisoformat(start), date.fromisoformat(end)
        except (TypeError, ValueError) as exc:
            raise ConnectorError("Choose a valid meal date range.") from exc
        if last < first or last - first > timedelta(days=366):
            raise ConnectorError("Choose up to one year of meals.")
        path=f"/integrations/v1/meals?from={first.isoformat()}&to={last.isoformat()}"
        result=_request(path, token=row["bearer_token"])
        if (result.get("schema") != "supperlist.meals.v1"
                or result.get("account_id") != row["account_id"]
                or not isinstance(result.get("meals"), list)
                or not isinstance(result.get("recipes"), list)):
            raise ConnectorError("Supperlist returned an unexpected meal account.")
        # Do not forward a provider's future fields into a parent's browser by accident.
        keys=("id","account_id","day","slot","title","recipe_id","servings",
              "detail","grocery_items",
              "audience","visibility","status","version","updated_at")
        meals=[{key:item.get(key) for key in keys} for item in result["meals"]
               if isinstance(item,dict) and item.get("account_id")==row["account_id"]]
        recipes=[{key:item.get(key) for key in ("id","title","servings")}
                 for item in result["recipes"] if isinstance(item,dict)]
        return {"connected": True, "account_id": row["account_id"],
                "username":row["account_username"],
                "display_name":row["account_display_name"],
                "can_write": "meal.write.own" in row["scopes"].split(","),
                "revision": result.get("revision"), "recipes": recipes, "meals": meals}

    def create_private_meal(self, user_id: int, payload: object,
                            request_key: str) -> dict:
        row=self._row(user_id)
        if not row or row["expires_at"] <= int(time.time()):
            raise ConnectorError("Connect your Supperlist account first.")
        if "meal.write.own" not in row["scopes"].split(","):
            raise ConnectorError("Reconnect Supperlist with meal saving permission.")
        if not isinstance(payload, dict):
            raise ConnectorError("Check the meal details.")
        if payload.get("visibility") != "private" or payload.get("audience") == "family":
            raise ConnectorError("Only private meals can be saved to Supperlist here yet.")
        if not isinstance(request_key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{8,100}",request_key):
            raise ConnectorError("Refresh the page and try saving again.")
        meal={key:payload.get(key) for key in ("day","slot","title","recipe_id","servings",
              "audience","visibility","detail","grocery_items")}
        result=_request("/integrations/v1/meals", "POST", {"op":"create","meal":meal},
                        row["bearer_token"], request_key)
        item=result.get("meal")
        if (result.get("schema")!="supperlist.meal.v1" or not isinstance(item,dict)
                or item.get("account_id")!=row["account_id"]
                or not isinstance(item.get("id"),str)):
            raise ConnectorError("Supperlist did not confirm this meal. Refresh before retrying.")
        return {"id":item["id"],"account_id":row["account_id"],"day":item.get("day"),
                "version":item.get("version")}
