"""Private ticket storage and durable notifications."""
import logging
import re
from secrets import token_hex
from string import Formatter
from time import time

from sqlalchemy import text

from plantia import accounts, commercial
from plantia.database import get_engine
from plantia.i18n import catalog

CATEGORIES = ("suggestion", "complaint", "bug", "identification", "payment", "question", "refund")
STATES = ("pending", "working", "resolved")


def init():
    with commercial.transaction() as db:
        for statement in (
            """CREATE TABLE IF NOT EXISTS support_tickets (
                id TEXT PRIMARY KEY, owner INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                name TEXT NOT NULL, category TEXT NOT NULL, country TEXT NOT NULL, locale TEXT NOT NULL,
                status TEXT NOT NULL, created INTEGER NOT NULL, updated INTEGER NOT NULL,
                first_reply INTEGER, resolved INTEGER, client_unread INTEGER NOT NULL DEFAULT 1)""",
            "CREATE INDEX IF NOT EXISTS support_owner ON support_tickets(owner,updated)",
            "CREATE INDEX IF NOT EXISTS support_queue ON support_tickets(status,updated)",
            """CREATE TABLE IF NOT EXISTS support_messages (
                id INTEGER PRIMARY KEY, ticket TEXT NOT NULL REFERENCES support_tickets(id) ON DELETE CASCADE,
                kind TEXT NOT NULL, body TEXT NOT NULL, created INTEGER NOT NULL, photo BLOB)""",
            "CREATE INDEX IF NOT EXISTS support_thread ON support_messages(ticket,id)",
            """CREATE TABLE IF NOT EXISTS support_templates (
                category TEXT, locale TEXT, body TEXT NOT NULL, PRIMARY KEY(category,locale))""",
            """CREATE TABLE IF NOT EXISTS support_mail (
                id TEXT PRIMARY KEY, ticket TEXT NOT NULL REFERENCES support_tickets(id) ON DELETE CASCADE,
                kind TEXT NOT NULL, due INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0)""",
            "CREATE INDEX IF NOT EXISTS support_mail_due ON support_mail(due)",
            "CREATE INDEX IF NOT EXISTS support_unread ON support_tickets(owner) WHERE client_unread=1",
            "CREATE INDEX IF NOT EXISTS support_recent ON support_tickets(updated DESC,id DESC)",
            """CREATE TABLE IF NOT EXISTS support_contacts (
                id INTEGER PRIMARY KEY CHECK(id=1), whatsapp TEXT NOT NULL)""",
        ):
            db.exec_driver_sql(statement)
        columns = {row[1] for row in db.exec_driver_sql("PRAGMA table_info(support_contacts)")}
        if "email" not in columns:
            db.exec_driver_sql("ALTER TABLE support_contacts ADD COLUMN email TEXT NOT NULL DEFAULT ''")


# Contato oficial do proprietário: usado até que outro seja salvo no painel (Suporte).
OFFICIAL_CONTACT = "planetia.contato@gmail.com"


def contact_email(db=None, *fallback_env):
    """E-mail oficial: o salvo no painel; senão a variável de ambiente; senão o contato oficial."""
    import os
    from plantia.api.auth import normalized
    saved = ""
    try:
        if db is None:
            with get_engine().connect() as conn:
                saved = conn.exec_driver_sql("SELECT email FROM support_contacts WHERE id=1").scalar() or ""
        else:
            saved = db.exec_driver_sql("SELECT email FROM support_contacts WHERE id=1").scalar() or ""
    except Exception:
        saved = ""
    for candidate in (saved, *(os.getenv(name, "") for name in fallback_env), os.getenv("PLANET_SUPPORT_EMAIL", "")):
        value = normalized(candidate) if candidate else None
        if value:
            return value
    return OFFICIAL_CONTACT


def template(db, category, locale):
    return db.execute(text("SELECT body FROM support_templates WHERE category=:kind AND locale=:locale"),
                      {"kind": category, "locale": locale}).scalar() or catalog(locale)[f"support.auto.{category}"]


def valid_template(value):
    try:
        fields = set()
        for _, key, spec, conversion in Formatter().parse(value):
            if key is not None:
                if key not in {"nome_cliente", "protocolo"} or spec or conversion:
                    return False
                fields.add(key)
        return "protocolo" in fields
    except ValueError:
        return False


def enqueue(db, ticket, kind):
    db.execute(text("INSERT INTO support_mail(id,ticket,kind,due) VALUES (:id,:ticket,:kind,:due)"),
               {"id": token_hex(16), "ticket": ticket, "kind": kind, "due": int(time())})


def create(owner, name, category, country, locale, message, image, *, invoice="", refund_reason=""):
    ticket = "PI-" + token_hex(8).upper()
    now = int(time())
    with commercial.transaction() as db:
        if invoice:
            from plantia import refunds
            previous = refunds.existing(db, owner, invoice, refund_reason)
            if previous:
                return previous
        db.execute(text("""INSERT INTO support_tickets(id,owner,name,category,country,locale,status,created,updated)
            VALUES (:id,:owner,:name,:category,:country,:locale,'pending',:now,:now)"""),
            dict(id=ticket, owner=owner, name=name, category=category, country=country, locale=locale, now=now))
        confirmation = template(db, category, locale).format(nome_cliente=name, protocolo=ticket)
        for kind, body, photo in (("customer", message, image), ("automatic", confirmation, None)):
            db.execute(text("INSERT INTO support_messages(ticket,kind,body,created,photo) VALUES (:id,:kind,:body,:now,:photo)"),
                       dict(id=ticket, kind=kind, body=body, now=now, photo=photo))
        enqueue(db, ticket, "confirmation")
        if invoice:
            refunds.register(db, ticket, owner, invoice, refund_reason)
    return ticket


def notify_due(limit=10):
    import os

    if not all(os.getenv(key) for key in ("PLANET_RESEND_API_KEY", "PLANET_RESEND_FROM", "PLANET_PUBLIC_ORIGIN")):
        return
    now = int(time())
    with commercial.transaction() as db:
        db.execute(text("UPDATE support_mail SET due=-1 WHERE due>=0 AND due<=:now AND attempts>=6"),
                   {"now": now})
        rows = db.execute(text("""SELECT m.id,m.ticket,m.kind,m.attempts,t.locale,a.email,a.email_verified,
                (SELECT body FROM support_messages WHERE ticket=t.id AND kind='automatic' ORDER BY id LIMIT 1) confirmation
            FROM support_mail m JOIN support_tickets t ON m.ticket=t.id JOIN accounts a ON t.owner=a.id
            WHERE m.due>=0 AND m.due<=:now ORDER BY m.due LIMIT :limit"""), {"now": now, "limit": limit}).mappings().all()
        for row in rows:
            db.execute(text("UPDATE support_mail SET due=:lease,attempts=attempts+1 WHERE id=:id"),
                       {"lease": now + 180, "id": row["id"]})
    for row in rows:
        strings = catalog(row["locale"])
        if not row["email_verified"]:
            with commercial.transaction() as db:
                db.execute(text("DELETE FROM support_mail WHERE id=:id AND attempts=:attempt"),
                           {"id": row["id"], "attempt": row["attempts"] + 1})
            continue
        message = row["confirmation"] if row["kind"] == "confirmation" else None
        if not message:
            message = strings["support.mail." + row["kind"]].format(protocolo=row["ticket"])
        url = os.environ["PLANET_PUBLIC_ORIGIN"].rstrip("/") + "/suporte/" + row["ticket"]
        try:
            accounts.send_email(row["email"], "PLANET-IA · " + strings["support.title"], message + "\n" + url,
                                idempotency_key="planet-support-" + row["id"])
        except (OSError, KeyError, ValueError) as error:
            rejected = isinstance(error, accounts.ResendDeliveryError) and error.status in {400, 401, 403, 404, 422}
            logging.getLogger(__name__).warning("Support mail delivery failed")
            with commercial.transaction() as db:
                db.execute(text("UPDATE support_mail SET due=:next WHERE id=:id AND attempts=:attempt"),
                           {"next": -1 if rejected or row["attempts"] >= 5 else int(time()) + min(3600, 60 * 2 ** row["attempts"]),
                            "id": row["id"], "attempt": row["attempts"] + 1})
        else:
            with commercial.transaction() as db:
                db.execute(text("DELETE FROM support_mail WHERE id=:id AND attempts=:attempt"),
                           {"id": row["id"], "attempt": row["attempts"] + 1})
