import tempfile
import unittest
from pathlib import Path

from core.sessions import SessionStore


class SessionStoreTests(unittest.TestCase):
    def test_save_load_and_list_are_local_and_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SessionStore(Path(directory))
            contents = [{"role": "user", "parts": [{"text": "test görevi"}]}]
            store.save("session-1", "model-a", contents)
            loaded = store.load("session-1")
            self.assertEqual(loaded["contents"], contents)
            self.assertEqual(store.list()[0]["session_id"], "session-1")
            self.assertEqual((Path(directory) / ".darwin" / "sessions" / "session-1.json").stat().st_mode & 0o777, 0o600)

    def test_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SessionStore(Path(directory))
            with self.assertRaises(ValueError):
                store.load("../outside")

    def test_symlink_session_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = SessionStore(root)
            store.save("safe", "model", [])
            outside = root / "outside.json"
            outside.write_text('{"contents": []}', encoding="utf-8")
            session_path = root / ".darwin" / "sessions" / "linked.json"
            session_path.symlink_to(outside)

            with self.assertRaises(ValueError):
                store.load("linked")
            self.assertNotIn("linked", {item["session_id"] for item in store.list()})


if __name__ == "__main__":
    unittest.main()
