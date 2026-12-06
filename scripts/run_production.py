"""Start production only with its own persistent storage and configuration."""

import os
from pathlib import Path
import re
import sqlite3
from contextlib import closing
from tempfile import NamedTemporaryFile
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
    bootstrap = environ.get("PLANET_INITIALIZE_EMPTY_DB", "0")
    if bootstrap not in {"0", "1"}:
        raise ValueError("Use PLANET_INITIALIZE_EMPTY_DB=0 or 1")
    if bootstrap == "1" and environ.get("PLANET_STRIPE_LIVE_ENABLED") != "0":
        raise ValueError("Initialize the empty production database with Stripe disabled")
    _validate_storage(root, bootstrap == "1")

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
    # Pix and refunds have their own live switches, off unless explicitly set.
    for name in ("PLANET_PIX_LIVE_ENABLED", "PLANET_REFUNDS_LIVE_ENABLED"):
        value = environ.get(name, "0")
        if value not in {"0", "1"}:
            raise ValueError(f"Use {name}=0 or 1")
        if value == "1" and (not enabled or bootstrap == "1"):
            raise ValueError(f"{name} requires Stripe live to be enabled")
    if environ.get("PLANET_REFUNDS_SANDBOX_ENABLED", "").strip():
        raise ValueError("Remove PLANET_REFUNDS_SANDBOX_ENABLED from production")
    for name, pattern in LIVE_SETTINGS.items():
        value = environ.get(name, "").strip()
        if (enabled or value) and not re.fullmatch(pattern, value):
            raise ValueError(f"Configure a valid {name} for Stripe live")

    port_value = environ.get("PORT", "8000")
    if not re.fullmatch(r"[0-9]{1,5}", port_value) or not 1 <= int(port_value) <= 65535:
        raise ValueError("Configure a valid service PORT")
    return int(port_value)


def _validate_storage(root, bootstrap):
    database, uploads = root / "plantia.db", root / "uploads"
    if database.is_symlink() or uploads.is_symlink():
        raise ValueError("The production database and uploads must not be symbolic links")
    if not database.exists() and bootstrap:
        if any(os.path.lexists(root / f"plantia.db{suffix}") for suffix in ("-wal", "-shm", "-journal")):
            raise ValueError("An existing SQLite sidecar requires recovery before initialization")
        if uploads.exists() and (not uploads.is_dir() or any(uploads.iterdir())):
            raise ValueError("Existing uploads require review before initializing a new database")
        return
    if not database.is_file() or not uploads.is_dir():
        raise ValueError("Verify the production volume contains plantia.db and uploads")
    try:
        with database.open("rb") as existing:
            if existing.read(16) != b"SQLite format 3\x00":
                raise ValueError("The production database is not a SQLite file")
    except OSError:
        raise ValueError("The production database is unreadable") from None
    if not os.access(database, os.R_OK | os.W_OK) or not os.access(uploads, os.W_OK):
        raise ValueError("The production database and uploads must be writable")


def _validate_catalog(environ, root):
    catalog = Path(environ.get("PLANET_BOTANICAL_INDEX", str(root / "botanical.sqlite"))).resolve()
    if not catalog.is_relative_to(root) or catalog == root / "plantia.db" or not catalog.is_file():
        raise ValueError("Provision the GBIF botanical SQLite index on the production volume")
    try:
        with closing(sqlite3.connect(catalog.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
            count = int(db.execute("SELECT value FROM metadata WHERE key='species'").fetchone()[0])
            if count < 100_000:
                raise ValueError
            for table in ("taxa", "names", "names_search"):
                db.execute(f"SELECT rowid FROM {table} LIMIT 1").fetchone()
    except (sqlite3.Error, TypeError, ValueError):
        raise ValueError("Provide a valid GBIF index with at least 100000 species") from None


def prepare_volume(environ):
    service_port = validate(environ)
    root = Path(environ["PLANET_DATA_DIR"]).resolve()
    database = root / "plantia.db"
    if environ.get("PLANET_INITIALIZE_EMPTY_DB") == "1":
        _validate_catalog(environ, root)
        if not database.exists():
            try:
                (root / "uploads").mkdir(exist_ok=True)
                with NamedTemporaryFile(prefix=".plantia-bootstrap-", dir=root) as staged:
                    with closing(sqlite3.connect(staged.name)) as db:
                        db.execute("VACUUM")
                    try:
                        os.link(staged.name, database)
                    except FileExistsError:
                        # Another initializer won; keep its database and validate it.
                        pass
                    directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
                    try:
                        os.fsync(directory)
                    finally:
                        os.close(directory)
            except (OSError, sqlite3.Error):
                raise ValueError("Could not initialize the production database on the mounted volume") from None
            _validate_storage(root, False)
    return service_port


if __name__ == "__main__":
    import uvicorn

    try:
        service_port = prepare_volume(os.environ)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    uvicorn.run("main:app", host="0.0.0.0", port=service_port, workers=1)
