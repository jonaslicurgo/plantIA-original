"""Check verification email settings and, on request, send one test message.

Run inside the deployed service (Railway shell):

    python -m scripts.email_check                       # settings + Resend domain status
    python -m scripts.email_check --send voce@exemplo.com  # also sends one test email

Prints setting names, formats and provider outcomes only: never the API key,
never a code. Sending uses the same function as the verification email.
"""
import argparse
from email.utils import parseaddr
from http.client import HTTPException, HTTPSConnection
import json
import os
import re
import socket
import ssl
from contextlib import closing
from urllib.parse import urlsplit


def _domain(address):
    return address.rpartition("@")[2].lower() if "@" in address else None


def settings_report(environ=os.environ):
    raw_from = environ.get("PLANET_RESEND_FROM", "").strip()
    name, address = parseaddr(raw_from)
    key = environ.get("PLANET_RESEND_API_KEY", "").strip()
    origin = urlsplit(environ.get("PLANET_PUBLIC_ORIGIN", "").strip())
    railway = environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip().lower()
    problems = []
    if environ.get("PLANET_REQUIRE_VERIFIED_EMAIL") != "1":
        problems.append("PLANET_REQUIRE_VERIFIED_EMAIL não é 1: o cadastro não pede código")
    if not key:
        problems.append("PLANET_RESEND_API_KEY ausente")
    elif not re.fullmatch(r"re_[A-Za-z0-9_]+", key):
        problems.append("PLANET_RESEND_API_KEY não tem o formato re_… (aspas ou espaços colados ao valor?)")
    if not raw_from:
        problems.append("PLANET_RESEND_FROM ausente")
    elif raw_from[0] in "\"'" and raw_from[-1] == raw_from[0]:
        problems.append("PLANET_RESEND_FROM está entre aspas: remova as aspas externas no Railway")
    elif not re.fullmatch(r"[^@\s<>]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", address or ""):
        problems.append("PLANET_RESEND_FROM inválido: use Nome <endereco@dominio>")
    elif _domain(address) == "resend.dev":
        problems.append("Remetente de teste resend.dev: só entrega ao e-mail do dono da conta Resend")
    if origin.scheme != "https" or not origin.hostname:
        problems.append("PLANET_PUBLIC_ORIGIN ausente ou sem https://")
    elif railway and origin.hostname.lower() != railway:
        problems.append("PLANET_PUBLIC_ORIGIN difere do domínio público do Railway")
    return {
        "require_verified_email": environ.get("PLANET_REQUIRE_VERIFIED_EMAIL") == "1",
        "api_key_present": bool(key),
        "sender_name": name or None,
        "sender_domain": _domain(address or ""),
        "public_origin_host": origin.hostname,
        "problems": problems,
    }


def resend_domains(key):
    """Domain verification status. A sending-only key cannot read it (normal)."""
    try:
        with closing(HTTPSConnection("api.resend.com", timeout=10)) as connection:
            connection.request("GET", "/domains", headers={
                "Authorization": "Bearer " + key, "User-Agent": "PLANET-IA/1.0"})
            with closing(connection.getresponse()) as response:
                body = response.read(65536)
                if response.status in (401, 403):
                    try:
                        name = json.loads(body).get("name")
                    except (ValueError, AttributeError):
                        name = None
                    if name == "restricted_api_key":
                        return {"readable": False, "reason": "chave só de envio (normal); veja o status no painel"}
                    return {"readable": False, "reason": f"chave recusada pela Resend (HTTP {response.status})"}
                if response.status != 200:
                    return {"readable": False, "reason": f"HTTP {response.status}"}
                data = json.loads(body).get("data", [])
                return {"readable": True, "domains": [
                    {"name": item.get("name"), "status": item.get("status"), "region": item.get("region")}
                    for item in data if isinstance(item, dict)]}
    except (OSError, ssl.SSLError, socket.gaierror, HTTPException, ValueError) as error:
        return {"readable": False, "reason": f"sem conexão com api.resend.com ({type(error).__name__})"}


def send_test(recipient):
    from plantia import accounts

    try:
        accounts.send_email(recipient, "PLANET-IA · teste de entrega",
                            "Teste de entrega do PLANET-IA. Nenhuma ação é necessária.")
    except accounts.ResendDeliveryError as error:
        return {"sent": False, "reason": error.reason, "http_status": error.status}
    return {"sent": True, "reason": "provider_accepted"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--send", metavar="EMAIL", help="send one test message to this address")
    args = parser.parse_args(argv)
    report = settings_report()
    key = os.getenv("PLANET_RESEND_API_KEY", "").strip()
    if key:
        report["resend"] = resend_domains(key)
        sender = report["sender_domain"]
        domains = report["resend"].get("domains")
        if domains is not None and sender and sender != "resend.dev":
            match = [d for d in domains if d["name"] == sender]
            if not match:
                report["problems"].append(f"Domínio {sender} não cadastrado nesta conta Resend")
            elif match[0]["status"] != "verified":
                report["problems"].append(f"Domínio {sender} na Resend com status {match[0]['status']}")
    if args.send:
        report["test_email"] = send_test(args.send.strip())
    report["ok"] = not report["problems"] and report.get("test_email", {"sent": True})["sent"]
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
