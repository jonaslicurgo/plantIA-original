"""Read-only check of who can enter the admin area, without passwords or full emails.

Run in the service shell: python -m scripts.admin_access_check
It opens the database read-only and changes nothing.
"""

import os
import sqlite3
from pathlib import Path


def mask(email):
    name, _, domain = email.partition("@")
    return f"{name[:3]}***@{domain}" if domain else "***"


def main():
    database = Path(os.getenv("PLANET_DATA_DIR", "data")) / "plantia.db"
    db = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
    columns = {row[1] for row in db.execute("PRAGMA table_info(accounts)")}
    google = "google_identities" in {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    rows = db.execute("SELECT id,email,commercial_role,email_verified,suspended FROM accounts "
                      "WHERE commercial_role IN ('admin','auditor') ORDER BY id").fetchall()
    print(f"Contas com perfil administrativo: {len(rows)}")
    for identifier, email, role, verified, suspended in rows:
        linked = google and db.execute("SELECT 1 FROM google_identities WHERE account_id=?", (identifier,)).fetchone()
        missing = [text for ok, text in ((verified, "confirmar o e-mail em Minha conta"),
                                         (not suspended, "reativar a conta")) if not ok]
        print(f"#{identifier} {mask(email)} perfil={role} e-mail={'confirmado' if verified else 'NÃO confirmado'} "
              f"situação={'suspensa' if suspended else 'ativa'} google={'sim' if linked else 'não'}"
              f" -> {'pode entrar' if not missing else 'falta: ' + ', '.join(missing)}")
    if not rows:
        print("Nenhuma conta administrativa. Use: python -m scripts.commercial_bootstrap <id_da_conta>")
    print("Configuração: domínio administrativo", "definido" if os.getenv("PLANET_ADMIN_ORIGIN") else "AUSENTE",
          "| envio de e-mail", "configurado" if all(os.getenv(k) for k in (
              "PLANET_PUBLIC_ORIGIN", "PLANET_RESEND_API_KEY", "PLANET_RESEND_FROM")) else "AUSENTE",
          "| coluna created_at", "sim" if "created_at" in columns else "não")


if __name__ == "__main__":
    main()
