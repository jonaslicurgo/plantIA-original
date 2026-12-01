"""Validate production-only startup using a temporary SQLite volume."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.run_production import prepare_volume, validate


class ProductionLauncher(unittest.TestCase):
    def setUp(self):
        volume = tempfile.TemporaryDirectory(prefix="planet-production-launcher-")
        self.addCleanup(volume.cleanup)
        self.root = Path(volume.name)
        with sqlite3.connect(self.root / "plantia.db") as db:
            db.execute("CREATE TABLE fixture (id INTEGER)")
        (self.root / "uploads").mkdir()
        self.env = {
            "PLANET_DEPLOYMENT": "production", "RAILWAY_ENVIRONMENT_NAME": "production",
            "RAILWAY_VOLUME_MOUNT_PATH": volume.name, "PLANET_DATA_DIR": volume.name,
            "PLANET_PUBLIC_ORIGIN": "https://planetia.example.com", "PLANET_REQUIRE_VERIFIED_EMAIL": "1",
            "PLANET_PRIVACY_CONTACT": "privacy@example.com", "PLANET_RESEND_API_KEY": "re_fixture",
            "PLANET_RESEND_FROM": "PLANET-IA <verify@example.com>", "GEMINI_API_KEY": "fixture",
            "PLANET_STRIPE_MODE": "live", "PLANET_STRIPE_LIVE_ENABLED": "0", "PORT": "8080",
        }

    def test_allows_production_start_with_billing_off_and_checks_live_configuration(self):
        self.assertEqual(validate(self.env), 8080)
        enabled = {
            **self.env, "PLANET_STRIPE_LIVE_ENABLED": "1", "PLANET_STRIPE_LIVE_KEY": "rk_live_fixture",
            "PLANET_STRIPE_LIVE_WEBHOOK_SECRET": "whsec_fixture",
            "PLANET_STRIPE_LIVE_PORTAL_CONFIGURATION": "bpc_fixture",
            "PLANET_STRIPE_LIVE_PREMIUM_INTRO_COUPON": "coupon_fixture",
        }
        self.assertEqual(validate(enabled), 8080)
        for key in ("PLANET_STRIPE_LIVE_KEY", "PLANET_STRIPE_LIVE_WEBHOOK_SECRET",
                    "PLANET_STRIPE_LIVE_PORTAL_CONFIGURATION", "PLANET_STRIPE_LIVE_PREMIUM_INTRO_COUPON"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate({**enabled, key: ""})

    def test_rejects_mismatched_environment_volume_session_and_payment_settings(self):
        for key, value in (
            ("RAILWAY_ENVIRONMENT_NAME", "staging"), ("RAILWAY_VOLUME_MOUNT_PATH", "/"),
            ("PLANET_STRIPE_MODE", "test"), ("PLANET_STRIPE_LIVE_ENABLED", ""),
            ("PLANET_STRIPE_TEST_KEY", "sk_test_fixture"), ("PLANET_STRIPE_KEY", "sk_test_fixture"),
            ("PLANET_STRIPE_LIVE_KEY", "sk_test_fixture"), ("PLANET_INSECURE_LOCAL_HTTP", "1"),
            ("PLANET_PUBLIC_ORIGIN", "http://example.com"), ("PLANET_PUBLIC_ORIGIN", "https://example.com/path"),
            ("PLANET_RESEND_FROM", "PLANET-IA <onboarding@resend.dev>"),
            ("PLANET_REQUIRE_VERIFIED_EMAIL", "0"), ("PORT", "0"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate({**self.env, key: value})
        (self.root / "plantia.db").unlink()
        with self.assertRaisesRegex(ValueError, "plantia.db"):
            validate(self.env)


    def _catalog(self):
        with sqlite3.connect(self.root / "botanical.sqlite") as db:
            db.executescript("""CREATE TABLE metadata (key, value);
                INSERT INTO metadata VALUES ('species', '444376');
                CREATE TABLE taxa (id);
                CREATE TABLE names (taxon);
                CREATE VIRTUAL TABLE names_search USING fts5(name);
            """)

    def test_explicit_bootstrap_creates_once_without_replacing_database_or_catalog(self):
        database = self.root / "plantia.db"
        database.unlink()
        (self.root / "uploads").rmdir()
        env = {**self.env, "PLANET_INITIALIZE_EMPTY_DB": "1"}
        with self.assertRaisesRegex(ValueError, "GBIF"):
            prepare_volume(env)
        self.assertFalse(database.exists())
        self._catalog()
        index = self.root / "botanical.sqlite"
        original = index.read_bytes()
        self.assertEqual(prepare_volume(env), 8080)
        self.assertTrue((self.root / "uploads").is_dir())
        inode = database.stat().st_ino
        with sqlite3.connect(database) as db:
            db.execute("CREATE TABLE marker (value TEXT)")
            db.execute("INSERT INTO marker VALUES ('preserved')")
        self.assertEqual(prepare_volume(env), 8080)
        self.assertEqual(prepare_volume(self.env), 8080)
        self.assertEqual(database.stat().st_ino, inode)
        with sqlite3.connect(database) as db:
            self.assertEqual(db.execute("SELECT value FROM marker").fetchone()[0], "preserved")
        self.assertEqual(index.read_bytes(), original)

    def test_bootstrap_refuses_existing_paths_and_enabled_billing(self):
        database = self.root / "plantia.db"
        env = {**self.env, "PLANET_INITIALIZE_EMPTY_DB": "1"}
        with self.assertRaisesRegex(ValueError, "Stripe disabled"):
            prepare_volume({**env, "PLANET_STRIPE_LIVE_ENABLED": "1"})
        database.write_bytes(b"invalid database")
        with self.assertRaisesRegex(ValueError, "not a SQLite file"):
            prepare_volume(env)
        self.assertEqual(database.read_bytes(), b"invalid database")
        database.unlink()
        sidecar = self.root / "plantia.db-wal"
        sidecar.touch()
        with self.assertRaisesRegex(ValueError, "sidecar"):
            prepare_volume(env)
        sidecar.unlink()
        (self.root / "uploads" / "existing.jpg").touch()
        with self.assertRaisesRegex(ValueError, "Existing uploads"):
            prepare_volume(env)
        self.assertFalse(database.exists())
