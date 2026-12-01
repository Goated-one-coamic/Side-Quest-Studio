import sqlite3
import tempfile
import unittest
from pathlib import Path

from core.backup import snapshot
from core.storage import MIGRATIONS, Store


class BackupTests(unittest.IsolatedAsyncioTestCase):
    async def test_upgrade_export_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.db"
            conn = sqlite3.connect(path)
            conn.executescript(MIGRATIONS[0] + "PRAGMA user_version=1;")
            conn.execute("INSERT INTO settings VALUES(1,'welcome','message',?)", ('"Hi {user}"',))
            conn.commit()
            conn.close()
            db = await Store(path).open()
            try:
                self.assertEqual(await db.get(1, "welcome", "message"), "Hi {user}")
                out = snapshot(path, Path(tmp) / "copy.db")
                with self.assertRaises(FileExistsError):
                    snapshot(path, out)
            finally:
                await db.close()
            restored = await Store(snapshot(out, Path(tmp) / "new.db")).open()
            try:
                self.assertEqual(await restored.get(1, "welcome", "message"), "Hi {user}")
            finally:
                await restored.close()
