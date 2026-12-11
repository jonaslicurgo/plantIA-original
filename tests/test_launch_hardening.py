import os
import unittest
from unittest.mock import patch

from starlette.responses import Response

from plantia import security


class LaunchHardeningTests(unittest.TestCase):
    def test_hsts_only_on_https_deployments(self):
        with patch.dict(os.environ, {"PLANET_INSECURE_LOCAL_HTTP": "0"}):
            self.assertEqual(security._private_headers(Response()).headers["Strict-Transport-Security"], "max-age=31536000")
        with patch.dict(os.environ, {"PLANET_INSECURE_LOCAL_HTTP": "1"}):
            self.assertNotIn("Strict-Transport-Security", security._private_headers(Response()).headers)

    def test_ai_global_cap_keeps_default_and_is_adjustable(self):
        with patch.dict(os.environ, {"PLANET_AI_GLOBAL_HOURLY": ""}, clear=False):
            os.environ.pop("PLANET_AI_GLOBAL_HOURLY")
            self.assertEqual(security._ai_global_hourly(), 120)
        for value, expected in (("500", 500), ("0", 1), ("abc", 120)):
            with patch.dict(os.environ, {"PLANET_AI_GLOBAL_HOURLY": value}):
                self.assertEqual(security._ai_global_hourly(), expected)


if __name__ == "__main__":
    unittest.main()
