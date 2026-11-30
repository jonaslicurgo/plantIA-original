"""Exercise persistent verification jobs with an isolated database and mail transport."""

from threading import Event
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

import test_regression as fixture
from plantia import verification_outbox as outbox


class VerificationOutbox(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(fixture.app, base_url="https://testserver")
        with fixture.get_engine().begin() as db:
            db.execute(text("DELETE FROM rate_windows"))
        config = patch.dict("os.environ", {"PLANET_REQUIRE_VERIFIED_EMAIL": "1"})
        config.start()
        self.addCleanup(config.stop)

    def test_accepted_post_is_recoverable_without_background_callback(self):
        email = "outbox-interrupted@example.com"
        self.assertTrue(fixture.accounts.register(email, fixture.PASSWORD))
        with patch.object(outbox, "process") as callback:
            response = self.client.post("/conta/reenviar", data={"email": email}, headers=fixture.ORIGIN)
        self.assertEqual(response.status_code, 202)
        job_id = callback.call_args.args[0]
        with fixture.get_engine().begin() as db:
            outbox.initialize(db)
        attempted = Event()

        def send_mail(*args, **kwargs):
            attempted.set()

        with patch.object(fixture.accounts, "send_verification", side_effect=send_mail) as send:
            with TestClient(fixture.app, base_url="https://testserver"):
                self.assertTrue(attempted.wait(5))
            outbox.process(job_id)
        send.assert_called_once()
        recipient, code, _ = send.call_args.args
        self.assertEqual(recipient, email)
        self.assertRegex(code, r"^[0-9]{6}$")
        self.assertTrue(fixture.accounts.verify_email(code, fixture.PASSWORD, email=email))

    def test_reclaims_lease_with_same_code_and_provider_key(self):
        email = "outbox-lease@example.com"
        self.assertTrue(fixture.accounts.register(email, fixture.PASSWORD))
        clock = 1_900_000_000
        with patch.object(outbox, "time", return_value=clock):
            job_id = outbox.enqueue(email, "pt-BR")
            interrupted = outbox._claim(job_id)
            with patch.object(fixture.accounts, "send_verification") as send:
                outbox.process(job_id)
            send.assert_not_called()
        with patch.object(outbox, "time", return_value=clock + outbox.LEASE + 1):
            with patch.object(fixture.accounts, "send_verification") as send:
                outbox.process(job_id)
        self.assertEqual(send.call_args.args[1], interrupted["code"])
        self.assertEqual(send.call_args.kwargs["delivery_id"], job_id)

    def test_active_code_and_frequency_limits_log_without_recipient(self):
        email = "outbox-limited@example.com"
        self.assertTrue(fixture.accounts.register(email, fixture.PASSWORD))
        for _ in range(5):
            self.assertIsNotNone(fixture.accounts.issue_verification(email))
        with patch.object(fixture.accounts, "send_verification") as send, self.assertLogs(outbox.LOGGER) as logs:
            for _ in range(3):
                response = self.client.post("/conta/reenviar", data={"email": email}, headers=fixture.ORIGIN)
                self.assertEqual(response.status_code, 202)
        send.assert_not_called()
        self.assertTrue(any("active_code_limit" in line for line in logs.output))
        self.assertTrue(any("frequency_limited" in line for line in logs.output))
        self.assertNotIn(email, str(logs.output))

    def test_enqueue_database_failure_returns_503_and_redacts_details(self):
        email = "outbox-db-error@example.com"
        error = OperationalError("fixture query", {"email": email}, ValueError("fixture"))
        with patch.object(outbox, "enqueue", side_effect=error), self.assertLogs(outbox.LOGGER) as logs:
            response = self.client.post("/conta/reenviar", data={"email": email}, headers=fixture.ORIGIN)
        self.assertEqual(response.status_code, 503)
        self.assertIn("database_error", str(logs.output))
        self.assertNotIn(email, str(logs.output))
