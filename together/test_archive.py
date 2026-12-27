import base64
import hashlib
import io
import sqlite3
import unittest
from unittest.mock import patch

from PIL import Image, PngImagePlugin

from together import archive
from together import home_bridge


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_equal_shared_snapshot_with_private_meal_isolation_and_picture(self):
        plans = home_bridge.together_plans
        mailbox = home_bridge.together_mailbox
        shared_id = plans.create(self.db, "parent_one", "event", "School pickup", day="2027-01-12")
        plans.reply(self.db, shared_id, "parent_two", "I can do 4 pm")
        plans.create(self.db, "parent_one", "meal", "Pasta at Dad's", day="2027-01-12",
                     meal_slot="dinner", meal_for="self", meal_visibility="private")
        plans.create(self.db, "parent_two", "meal", "Tacos at Mom's", day="2027-01-13",
                     meal_slot="dinner", meal_for="self", meal_visibility="private")
        picture = io.BytesIO()
        Image.new("RGB", (2, 2), "blue").save(picture, format="PNG")
        mailbox.create_child(self.db, "child_one", "drawing", "For both of you",
                             "data:image/png;base64," + base64.b64encode(picture.getvalue()).decode())
        mailbox.create_parent(self.db, "parent_one", "child_two", "Good morning")

        his = archive.build(self.db, "parent_one")
        hers = archive.build(self.db, "parent_two")
        self.assertEqual(his["format"], "together-home-snapshot-v2")
        self.assertEqual({p["title"] for p in his["plans"]},
                         {"School pickup", "Pasta at Dad's"})
        self.assertEqual({p["title"] for p in hers["plans"]},
                         {"School pickup", "Tacos at Mom's"})
        self.assertEqual(his["plans"][0]["replies"], hers["plans"][0]["replies"])
        self.assertEqual(his["posts"], hers["posts"])
        image = his["posts"][0]["image"]
        self.assertEqual(hashlib.sha256(base64.b64decode(image["base64"])).hexdigest(),
                         image["sha256"])

    def test_oversized_picture_is_rejected_before_pixel_decode(self):
        picture = io.BytesIO()
        Image.new("RGB", (1201, 1)).save(picture, format="PNG")
        data = "data:image/png;base64," + base64.b64encode(picture.getvalue()).decode()
        with patch.object(PngImagePlugin.PngImageFile, "load", side_effect=AssertionError("decoded")):
            with self.assertRaisesRegex(ValueError, "1200 pixels"):
                home_bridge.together_mailbox.create_child(self.db, "child_one", "photo", "", data)

    def test_export_is_not_limited_to_recent_feed(self):
        plans = home_bridge.together_plans
        for index in range(105):
            plans.create(self.db, "parent_one", "note", f"Note {index}")
        exported = archive.build(self.db, "parent_two")
        self.assertEqual(len(exported["plans"]), 105)

    def test_child_cannot_request_parent_export(self):
        with self.assertRaises(ValueError):
            archive.build(self.db, "child_one")


if __name__ == "__main__":
    unittest.main()
