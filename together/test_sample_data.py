"""Verify the committed demo produces separate, private SQLite stores."""

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from . import sample_data


class SampleDataTests(unittest.TestCase):
    def test_seed_is_fictional_and_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "demo"
            passwords = sample_data.seed(root)
            self.assertEqual(set(passwords), {"parent_one", "parent_two"})
            with sqlite3.connect(root / "together.sqlite") as db:
                self.assertEqual(db.execute("SELECT count(*) FROM users").fetchone()[0], 2)
            with sqlite3.connect(root / "home_shared.sqlite") as db:
                self.assertEqual(db.execute("SELECT count(*) FROM together_plans").fetchone()[0], 3)
                self.assertEqual(db.execute("SELECT count(*) FROM together_posts").fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT status FROM together_rotations").fetchone()[0], "agreed")
            for name in ("together.sqlite", "home_shared.sqlite"):
                self.assertEqual(os.stat(root / name).st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                sample_data.seed(root)


if __name__ == "__main__":
    unittest.main()
