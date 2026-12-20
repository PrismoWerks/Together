"""Create a separate demo database from the committed fictional sample."""

from __future__ import annotations

import argparse
import json
import secrets
from pathlib import Path

from .core import Store
from . import local_home_data, parenting_schedule, together_mailbox, together_plans


SAMPLE = Path(__file__).resolve().parent.parent / "samples" / "demo.json"


def seed(root: Path, sample: Path = SAMPLE) -> dict[str, str]:
    root = Path(root)
    if (root / "together.sqlite").exists() or (root / "home_shared.sqlite").exists():
        raise FileExistsError("Demo database already exists; choose an empty data directory.")
    records = json.loads(sample.read_text(encoding="utf-8"))
    store = Store(root / "together.sqlite")
    passwords = {}
    for account in records["accounts"]:
        password = secrets.token_urlsafe(24)
        store.add_user(account["username"], account["display_name"], password)
        passwords[account["username"]] = password
    with local_home_data.database(root / "home_shared.sqlite") as db:
        if records.get("rotation"):
            rotation_id = parenting_schedule.propose(db, "parent_one", records["rotation"])
            parenting_schedule.respond(db, "parent_two", rotation_id, "agree")
        for plan in records["plans"]:
            together_plans.create(db, **plan)
        for post in records["child_posts"]:
            together_mailbox.create_child(db, **post)
    return passwords


def main() -> None:
    parser = argparse.ArgumentParser(description="Create fictional Together demo data")
    parser.add_argument("data_dir", type=Path, help="Empty directory outside the repository")
    args = parser.parse_args()
    for username, password in seed(args.data_dir).items():
        print(f"{username}: {password}")
    print("Demo passwords were shown once. Do not use this database for real family plans.")


if __name__ == "__main__":
    main()
