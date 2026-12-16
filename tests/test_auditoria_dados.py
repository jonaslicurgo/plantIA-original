"""Auditoria de dados: integridade do catálogo botânico e ensaio isolado de backup/restauração."""
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
CATALOG = json.loads((ROOT / "plantia/data/botanical_catalog.json").read_text(encoding="utf-8"))


class CatalogIntegrity(unittest.TestCase):
    def test_ids_and_names_unique_without_alias_collisions(self):
        seen = set()
        for item in CATALOG:
            for key in [item["name"].lower(), *[a.lower() for a in item.get("aliases", [])]]:
                self.assertNotIn(key, seen, key)
                seen.add(key)
        self.assertEqual(len({i["id"] for i in CATALOG}), len(CATALOG))

    def test_required_fields_and_core_labels(self):
        for item in CATALOG:
            for field in ("id", "name", "source", "labels", "categories"):
                self.assertTrue(item.get(field), (item["id"], field))
            self.assertTrue(item["labels"].get("en") and item["labels"].get("pt"), item["id"])

    def test_photos_exist_and_carry_attribution(self):
        for item in CATALOG:
            photo = item.get("photo")
            if not photo:
                continue
            self.assertTrue((ROOT / "plantia" / photo["url"].lstrip("/")).is_file(), item["id"])
            for field in ("source", "author", "license", "license_url"):
                self.assertTrue(photo.get(field), (item["id"], field))


class RestoreRehearsal(unittest.TestCase):
    def test_backup_api_restore_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            for name in ("orig", "restored"):
                (tmp / name / "uploads").mkdir(parents=True)
            src = sqlite3.connect(tmp / "orig/plantia.db")
            src.execute("PRAGMA journal_mode=WAL")
            src.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
            src.executemany("INSERT INTO t(v) VALUES (?)", [(str(i),) for i in range(100)])
            src.commit()
            (tmp / "orig/uploads/a.jpg").write_bytes(os.urandom(2048))
            copy = sqlite3.connect(tmp / "restored/plantia.db")
            src.backup(copy)
            copy.close()
            shutil.copy(tmp / "orig/uploads/a.jpg", tmp / "restored/uploads/a.jpg")
            restored = sqlite3.connect(tmp / "restored/plantia.db")
            self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(restored.execute("SELECT count(*) FROM t").fetchone()[0], 100)
            digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
            self.assertEqual(digest(tmp / "orig/uploads/a.jpg"), digest(tmp / "restored/uploads/a.jpg"))
            src.close()
            restored.close()


if __name__ == "__main__":
    unittest.main()
