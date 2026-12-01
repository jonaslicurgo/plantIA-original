"""Validate production-only startup using a temporary SQLite volume."""

import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.run_production import validate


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
