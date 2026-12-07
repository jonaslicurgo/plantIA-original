"""Sandbox test clocks for renewal homologation: staging only, explicit switch, never live."""

import os
from time import time_ns
import unittest
from unittest.mock import patch

from sqlalchemy import text

import test_regression  # noqa: F401  (configures the isolated database)
from plantia.database import get_engine
from plantia.services import stripe_billing

STAGING = {"PLANET_STRIPE_MODE": "test", "PLANET_DEPLOYMENT": "staging", "RAILWAY_ENVIRONMENT_NAME": "staging",
           "PLANET_STRIPE_KEY": "sk_test_fixture", "PLANET_STRIPE_WEBHOOK_SECRET": "whsec_fixture"}


class TestClocks(unittest.TestCase):
    def create(self, env):
        owner = time_ns() % 10**12
        with get_engine().begin() as db:
            db.execute(text("INSERT INTO accounts(id,email,password) VALUES (:id,:email,'x')"),
                       {"id": owner, "email": f"clock-{owner}@example.com"})
        calls = []

        def send(path, data=None, idempotency=None, **_):
            calls.append((path, dict(data or {})))
            return {"id": "clock_fixture" if "test_clock" in path else f"cus_fixture{owner}"}
        with patch.dict(os.environ, env), patch.object(stripe_billing, "send", side_effect=send):
            self.assertEqual(stripe_billing.customer(owner), f"cus_fixture{owner}")
        return calls

    def test_switch_on_staging_attaches_a_clock_to_new_customers(self):
        calls = self.create({**STAGING, "PLANET_STRIPE_TEST_CLOCKS": "1"})
        self.assertEqual([path for path, _ in calls], ["/test_helpers/test_clocks", "/customers"])
        self.assertEqual(calls[1][1]["test_clock"], "clock_fixture")

    def test_without_switch_or_outside_staging_no_clock(self):
        for env in (STAGING, {**STAGING, "PLANET_STRIPE_TEST_CLOCKS": "1", "PLANET_DEPLOYMENT": ""},
                    {**STAGING, "PLANET_STRIPE_TEST_CLOCKS": "1", "PLANET_STRIPE_MODE": "live",
                     "PLANET_DEPLOYMENT": "production", "RAILWAY_ENVIRONMENT_NAME": "production"}):
            with patch.dict(os.environ, env):
                self.assertFalse(stripe_billing.test_clocks_enabled())
        calls = self.create(STAGING)
        self.assertEqual([path for path, _ in calls], ["/customers"])
        self.assertNotIn("test_clock", calls[0][1])


if __name__ == "__main__":
    unittest.main()
