"""Start production only with its own persistent storage and configuration."""

import os
from pathlib import Path
import re
from urllib.parse import urlsplit

LIVE_SETTINGS = {
    "PLANET_STRIPE_LIVE_KEY": r"(?:sk|rk)_live_[A-Za-z0-9]+",
    "PLANET_STRIPE_LIVE_WEBHOOK_SECRET": r"whsec_[A-Za-z0-9]+",
    "PLANET_STRIPE_LIVE_PORTAL_CONFIGURATION": r"bpc_[A-Za-z0-9]+",
    "PLANET_STRIPE_LIVE_PREMIUM_INTRO_COUPON": r"[A-Za-z0-9_-]{1,80}",
}


def validate(environ):
    if environ.get("PLANET_DEPLOYMENT") != "production" or environ.get("RAILWAY_ENVIRONMENT_NAME") != "production":
        raise ValueError("Production startup requires the Railway production environment")

    mount = environ.get("RAILWAY_VOLUME_MOUNT_PATH")
    data = environ.get("PLANET_DATA_DIR")
    if not mount or not data or not Path(mount).is_absolute() or not Path(data).is_absolute():
        raise ValueError("Set the production volume mount and PLANET_DATA_DIR")
    root = Path(data).resolve()
    if root == Path("/") or Path(mount).resolve() != root or not root.is_dir() or not os.access(root, os.W_OK):
        raise ValueError("Mount the writable production volume at PLANET_DATA_DIR")
    database = root / "plantia.db"
    uploads = root / "uploads"
    if database.is_symlink() or uploads.is_symlink() or not database.is_file() or not uploads.is_dir():
        raise ValueError("Verify the production volume contains plantia.db and uploads")
    try:
        with database.open("rb") as existing:
            if existing.read(16) != b"SQLite format 3\x00":
                raise ValueError("The production database is not a SQLite file")
    except OSError:
        raise ValueError("The production database is unreadable") from None
    if not os.access(database, os.R_OK | os.W_OK) or not os.access(uploads, os.W_OK):
        raise ValueError("The production database and uploads must be writable")

    try:
        origin = urlsplit(environ.get("PLANET_PUBLIC_ORIGIN", ""))
        port = origin.port
    except ValueError:
        raise ValueError("Set the canonical production HTTPS origin") from None
    if (origin.scheme != "https" or not origin.hostname or origin.username is not None
            or origin.password is not None or origin.path or origin.query or origin.fragment
            or port not in {None, 443} or environ.get("PLANET_INSECURE_LOCAL_HTTP") not in {None, "", "0"}):
        raise ValueError("Set the canonical production HTTPS origin and keep secure cookies enabled")
    if environ.get("PLANET_REQUIRE_VERIFIED_EMAIL") != "1":
        raise ValueError("Enable email verification in production")
    for name in ("PLANET_RESEND_API_KEY", "PLANET_RESEND_FROM", "PLANET_PRIVACY_CONTACT", "GEMINI_API_KEY"):
        if not environ.get(name, "").strip():
            raise ValueError(f"Configure {name} in production")
    sender = environ["PLANET_RESEND_FROM"].strip().rstrip(">").lower()
    if sender.endswith("@resend.dev"):
        raise ValueError("Use a verified production sender domain")
    google_id = environ.get("PLANET_GOOGLE_CLIENT_ID", "").strip()
    google_secret = environ.get("PLANET_GOOGLE_CLIENT_SECRET", "").strip()
    if (google_id or google_secret) and (not google_id.endswith(".apps.googleusercontent.com") or not google_secret):
        raise ValueError("Configure both production Google OAuth settings")

    if environ.get("PLANET_STRIPE_MODE") != "live" or environ.get("PLANET_STRIPE_LIVE_ENABLED") not in {"0", "1"}:
        raise ValueError("Select Stripe live with an explicit activation flag")
    legacy = (
        "PLANET_STRIPE_KEY", "PLANET_STRIPE_WEBHOOK_SECRET", "PLANET_STRIPE_PORTAL_CONFIGURATION",
        "PLANET_STRIPE_PREMIUM_INTRO_COUPON",
    )
    if any(value.strip() and (key in legacy or key.startswith("PLANET_STRIPE_TEST_"))
           for key, value in environ.items()):
        raise ValueError("Remove test and legacy Stripe variables from production")
    enabled = environ["PLANET_STRIPE_LIVE_ENABLED"] == "1"
    for name, pattern in LIVE_SETTINGS.items():
        value = environ.get(name, "").strip()
        if (enabled or value) and not re.fullmatch(pattern, value):
            raise ValueError(f"Configure a valid {name} for Stripe live")

    port_value = environ.get("PORT", "8000")
    if not re.fullmatch(r"[0-9]{1,5}", port_value) or not 1 <= int(port_value) <= 65535:
        raise ValueError("Configure a valid service PORT")
    return int(port_value)


if __name__ == "__main__":
    import uvicorn

    try:
        service_port = validate(os.environ)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    uvicorn.run("main:app", host="0.0.0.0", port=service_port, workers=1)
