#!/usr/bin/env python3
"""Teste integrado LOCAL: conteúdo -> clique -> cadastro -> assinatura -> comissão (e o inverso).

Sobe a Central (Postgres local, banco cv_bridge recriado do zero) e o aplicativo (banco temporário, processador
de pagamentos FALSO), faz tudo por HTTP e confere os resultados no banco da Central. Nada sai da máquina,
nenhum segredo real é lido: todos os segredos abaixo são valores de teste descartáveis.

Requisitos: Postgres em localhost:5432 (usuário admin `postgres`, dono `cv`), Node + tsx na Central.
Uso: python3 scripts/e2e_central_local.py [--central /home/user/central-vendas-ia]
Saída: linhas "OK"/"FALHOU" e um resumo; código de saída 0 só se tudo passar.
"""
import argparse
import base64
import hashlib
import html as htmllib
import hmac
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PG = {"PGPASSWORD": "cv"}
WEBHOOK_SECRET = "whsec_e2elocaltest"
OWNER_EMAIL, OWNER_PASSWORD = "dono-e2e@example.com", "senha-de-teste-e2e-123"
results = []
procs = []


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def check(name, condition, detail=""):
    results.append((name, bool(condition)))
    print(("OK      " if condition else "FALHOU  ") + name + (f"  [{detail}]" if detail else ""), flush=True)


def psql(sql, db="cv_bridge", user="cv"):
    env = {**os.environ, **PG}
    out = subprocess.run(["psql", "-h", "localhost", "-U", user, "-d", db, "-At", "-F", "|", "-c", sql],
                         capture_output=True, text=True, env=env)
    if out.returncode:
        raise RuntimeError(out.stderr.strip())
    return [line.split("|") for line in out.stdout.strip().splitlines() if line]


def wait(url, tries=120):
    for _ in range(tries):
        try:
            urllib.request.urlopen(url, timeout=2)
            return True
        except urllib.error.HTTPError:
            return True
        except Exception:  # noqa: BLE001
            time.sleep(0.5)
    return False


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class Http:
    def __init__(self, base):
        self.base, self.jar = base, CookieJar()
        self.opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPCookieProcessor(self.jar))

    def call(self, method, path, data=None, headers=None, form=None):
        body = None
        headers = dict(headers or {})
        if form is not None:
            body = urllib.parse.urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif data is not None:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=body, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=10) as r:
                return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def json(self, *a, **k):
        status, raw, _ = self.call(*a, **k)
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw.decode(errors="replace")


def start(cmd, env, cwd, log):
    p = subprocess.Popen(cmd, env=env, cwd=cwd, stdout=open(log, "wb"), stderr=subprocess.STDOUT)
    procs.append(p)
    return p


def stripe_sign(payload):
    raw = json.dumps(payload).encode()
    stamp = str(int(time.time()))
    sig = hmac.new(WEBHOOK_SECRET.encode(), stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return raw, {"Stripe-Signature": f"t={stamp},v1={sig}", "Content-Type": "application/json"}


def webhook(app, kind, obj, evt):
    raw, headers = stripe_sign({"id": evt, "type": kind, "created": int(time.time()), "livemode": False,
                                "data": {"object": obj}})
    headers["Origin"] = app.base
    req = urllib.request.Request(app.base + "/api/stripe/webhook", data=raw, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def eventually(fn, timeout=25, step=1):
    end = time.time() + timeout
    last = None
    while time.time() < end:
        try:
            last = fn()
            if last:
                return last
        except Exception as exc:  # noqa: BLE001
            last = exc
        time.sleep(step)
    return last if not isinstance(last, Exception) else False


def signup(app, email, query):
    """Passos reais do visitante: página de cadastro (que carrega a origem no formulário) -> envio do formulário."""
    status, html, _ = app.call("GET", "/conta/cadastro?" + query)
    action = html.decode().split('action="/conta/cadastro', 1)[1].split('"', 1)[0] if status == 200 else "?"
    action = htmllib.unescape(action)
    status, _, headers = app.call("POST", "/conta/cadastro" + action, form={"email": email, "password": "senha-forte-e2e-1234"},
                                  headers={"Origin": app.base})
    return status, action


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--central", default="/home/user/central-vendas-ia")
    args = parser.parse_args()
    central_dir = args.central
    work = Path(tempfile.mkdtemp(prefix="planet-e2e-logs-"))
    cport, aport = free_port(), free_port()
    try:
        # ---------------------------------------------------------------- 1. Central do zero
        env = {**os.environ, **PG}
        subprocess.run(["psql", "-h", "localhost", "-U", "postgres", "-c", "drop database if exists cv_bridge"], env=env, check=True, capture_output=True)
        subprocess.run(["psql", "-h", "localhost", "-U", "postgres", "-c", "create database cv_bridge owner cv"], env=env, check=True, capture_output=True)
        cenv = {**os.environ, "DATABASE_URL": "postgresql://cv:cv@localhost:5432/cv_bridge", "PORT": str(cport),
                "PUBLIC_BASE_URL": f"http://127.0.0.1:{cport}", "NODE_ENV": "development", "WORKER_MODE": "separate",
                "CV_MASTER_KEY": base64.b64encode(b"e2e-local-master-key-32-bytes!!!"[:32]).decode(),
                "CV_OWNER_EMAIL": OWNER_EMAIL, "CV_OWNER_PASSWORD": OWNER_PASSWORD, "CV_BUSINESS_NAME": "PLANET-IA (teste local)",
                "ANTHROPIC_API_KEY": ""}
        subprocess.run(["npx", "tsx", "src/infra/migrate-cli.ts"], cwd=central_dir, env=cenv, check=True, capture_output=True)
        subprocess.run(["npx", "tsx", "src/create-owner.ts"], cwd=central_dir, env=cenv, check=True, capture_output=True)

        def start_central():
            start(["npx", "tsx", "src/main.ts"], cenv, central_dir, work / "central.log")
            return wait(f"http://127.0.0.1:{cport}/api/auth/login")
        check("Central sobe (porta %d, banco cv_bridge)" % cport, start_central())
        cen = Http(f"http://127.0.0.1:{cport}")
        _, login = cen.json("POST", "/api/auth/login", {"email": OWNER_EMAIL, "password": OWNER_PASSWORD})
        token = login["token"]
        auth = {"authorization": "Bearer " + token}
        business = psql("select id from businesses limit 1")[0][0]
        B = f"/api/b/{business}"
        # Configuração (papel de proprietário): afiliados com 30% (hipótese), indicação ligada, pagamentos de comissão DESLIGADOS
        cen.json("POST", f"{B}/affiliate-program/terms", {"version": "v1-teste", "body": "Termos de teste local (não jurídicos).", "legalReviewed": False}, auth)
        cen.json("PUT", f"{B}/affiliate-program", {"status": "open"}, auth)
        cen.json("POST", f"{B}/affiliate-program/rules", {"rateBps": 3000, "reason": "hipótese de simulação: 30% da 1ª assinatura"}, auth)
        _, sec = cen.json("POST", f"{B}/affiliate-program/event-secret", None, auth)
        event_secret = sec["secret"]
        _, ap = cen.json("POST", f"{B}/affiliates/apply", {"displayName": "Afiliada Teste", "email": "afi-e2e@example.com",
                         "channels": [{"kind": "instagram", "url": "https://instagram.com/afi"}], "acceptedTermsVersion": "v1-teste"})
        aff_id = psql(f"select id from affiliates where business_id='{business}'")[0][0]
        cen.json("POST", f"{B}/affiliates/{aff_id}/approve", None, auth)
        code = psql(f"select code from affiliate_links where business_id='{business}'")[0][0]
        cen.json("PUT", f"{B}/referrals/config", {"enabled": True}, auth)
        _, ref = cen.json("POST", f"{B}/referrals/code", {"userRef": "ind-ana"}, auth)
        ref_code = ref["code"]
        payouts = cen.json("GET", f"{B}/affiliate-program", None, auth)[1]
        check("Afiliado aprovado, código %s; regra 30%%; trava de pagamento desligada" % code,
              code and psql(f"select rate_bps from affiliate_rules where business_id='{business}'")[0][0] == "3000"
              and psql(f"select payouts_enabled from affiliate_programs where business_id='{business}'")[0][0] == "f", json.dumps(payouts)[:120])

        # ---------------------------------------------------------------- 2. Aplicativo com a ponte ligada
        denv = {**os.environ, "E2E_APP_PORT": str(aport), "E2E_WEBHOOK_SECRET": WEBHOOK_SECRET,
                "E2E_SUB_FILE": str(work / "sub.txt"), "E2E_DATA_DIR": str(work / "appdata"), "E2E_READY_FILE": str(work / "ready"),
                "PLANET_CENTRAL_URL": f"http://127.0.0.1:{cport}", "PLANET_CENTRAL_SECRET": event_secret,
                "PLANET_CENTRAL_BUSINESS_ID": business, "PLANET_CENTRAL_TOKEN": token}
        (work / "sub.txt").write_text("cus_e2e1,active,0")
        (work / "appdata").mkdir()
        start([sys.executable, str(ROOT / "scripts" / "e2e_app_server.py")], denv, str(ROOT), work / "app.log")
        for _ in range(120):
            if (work / "ready").exists():
                break
            time.sleep(0.5)
        app = Http(f"http://127.0.0.1:{aport}")
        check("Aplicativo local sobe com a ponte ligada", (work / "ready").exists())

        # ---------------------------------------------------------------- 3. Afiliado: clique -> cadastro -> assinatura -> comissão
        utm = f"ref={code}&utm_source=instagram&utm_medium=social&utm_campaign=jiboia&utm_content=reel-jiboia"
        status, _, _ = Http(app.base).call("GET", "/?" + utm, headers={"User-Agent": "Mozilla/5.0 (teste)"})
        check("Visita com ?ref= responde 200", status == 200, str(status))
        check("Clique chega à Central (click_events=1)", eventually(lambda: psql(f"select count(*) from click_events where business_id='{business}'")[0][0] == "1"))
        s, action = signup(app, "cliente1@example.com", utm)
        check("Cadastro conclui (303) e o formulário carregou a origem", s == 303 and "ref=" in action, f"{s} {action[:40]}")
        acc = eventually(lambda: psql(f"select account_ref from attributions where business_id='{business}'") or None)
        check("Atribuição do cadastro ao afiliado criada na Central (conta pseudonimizada)", acc and acc[0][0].startswith("a_"), str(acc))
        acc1 = acc[0][0]
        import sqlite3  # preço do plano de teste (ids são locais do app)
        dbfile = next((work / "appdata").rglob("*.db"))
        plan_id = sqlite3.connect(dbfile).execute("select id from commercial_prices where plan='plus_monthly' and market='BR'").fetchone()[0]
        s, _, h = app.call("POST", "/assinatura/checkout", form={"price": plan_id}, headers={"Origin": app.base})
        check("Checkout iniciado (redireciona ao processador falso)", s == 303 and "checkout.stripe.com" in h.get("location", ""), f"{s} {h.get('location', '')[:50]}")
        check("Checkout iniciado vira evento na Central (comm checkout_sessions, só em-app: sem consentimento)",
              eventually(lambda: psql(f"select count(*) from checkout_sessions where business_id='{business}'")[0][0] == "1"))
        invoice = {"id": "in_e2e1", "customer": "cus_e2e1", "subscription": "sub_e2e1", "amount_paid": 1990, "currency": "brl",
                   "billing_reason": "subscription_create", "status_transitions": {"paid_at": int(time.time())}}
        webhook(app, "customer.subscription.created", {"id": "sub_e2e1", "customer": "cus_e2e1"}, "evt_e2esub1")
        st = webhook(app, "invoice.paid", invoice, "evt_e2epaid1")
        check("Webhook do processador (assinado localmente) aceito pelo app", st == 200, str(st))
        com = eventually(lambda: psql(f"select amount_minor,rate_bps,status,base_minor from commissions where business_id='{business}'") or None)
        check("Comissão 30% sobre a 1ª assinatura criada como PENDENTE (1990 -> 597)", com and com[0] == ["597", "3000", "pending", "1990"], str(com))
        check("Pagamento de comissões continua desligado (nenhum lote/pago)",
              psql(f"select count(*) from commissions where business_id='{business}' and status='paid'")[0][0] == "0")
        st = webhook(app, "invoice.paid", invoice, "evt_e2epaid1")  # reentrega do processador
        time.sleep(3)
        check("Reentrega do mesmo webhook não duplica comissão nem eventos",
              psql(f"select count(*) from commissions where business_id='{business}'")[0][0] == "1"
              and psql(f"select count(*) from conversion_events where business_id='{business}' and event_type='invoice_paid'")[0][0] == "1")
        # renovação
        renewal = {**invoice, "id": "in_e2e2", "billing_reason": "subscription_cycle"}
        webhook(app, "invoice.paid", renewal, "evt_e2epaid2")
        check("Renovação vira evento invoice_paid e NÃO gera 2ª comissão (só a 1ª assinatura)",
              eventually(lambda: psql(f"select count(*) from conversion_events where business_id='{business}' and event_type='invoice_paid'")[0][0] == "2")
              and psql(f"select count(*) from commissions where business_id='{business}'")[0][0] == "1")
        # cancelamento
        (work / "sub.txt").write_text("cus_e2e1,active,1")
        webhook(app, "customer.subscription.updated", {"id": "sub_e2e1", "customer": "cus_e2e1", "cancel_at_period_end": True}, "evt_e2ecancel1")
        check("Cancelamento vira evento subscription_canceled",
              eventually(lambda: psql(f"select count(*) from conversion_events where business_id='{business}' and event_type='subscription_canceled'")[0][0] == "1"))
        # reembolso total
        st = webhook(app, "charge.refunded", {"id": "ch_e2e1", "customer": "cus_e2e1", "invoice": "in_e2e1", "refunded": True,
                                              "amount_refunded": 1990, "amount": 1990, "currency": "brl"}, "evt_e2erefund1")
        check("Reembolso reverte a comissão (status reversed + lançamento negativo no livro)",
              eventually(lambda: psql(f"select status from commissions where business_id='{business}'")[0][0] == "reversed")
              and psql(f"select count(*) from commission_ledger where business_id='{business}' and entry_type='reversal' and amount_minor=-597")[0][0] == "1")

        # ---------------------------------------------------------------- 4. Afiliado: chargeback
        (work / "sub.txt").write_text("cus_e2e2,active,0")
        app = Http(app.base)  # nova sessão: o cliente 2 entra pelo mesmo caminho do cliente 1
        s, _ = signup(app, "cliente2@example.com", utm)
        s, _, h = app.call("POST", "/assinatura/checkout", form={"price": plan_id}, headers={"Origin": app.base})
        inv2 = {**invoice, "id": "in_e2e3", "customer": "cus_e2e2", "subscription": "sub_e2e2",
                "status_transitions": {"paid_at": int(time.time())}}
        webhook(app, "customer.subscription.created", {"id": "sub_e2e2", "customer": "cus_e2e2"}, "evt_e2esub2")
        webhook(app, "invoice.paid", inv2, "evt_e2epaid3")
        check("2ª conta: nova comissão pendente",
              eventually(lambda: psql(f"select count(*) from commissions where business_id='{business}' and status='pending'")[0][0] == "1"))
        webhook(app, "charge.dispute.created", {"id": "dp_e2e1", "charge": "ch_e2e1"}, "evt_e2edp1")
        check("Contestação aberta retém a comissão (held)",
              eventually(lambda: psql(f"select status from commissions where business_id='{business}' and status<>'reversed'")[0][0] == "held"))
        (work / "dispute.txt").write_text("lost")  # o processador falso passa a informar a contestação como perdida
        webhook(app, "charge.dispute.closed", {"id": "dp_e2e1", "charge": "ch_e2e1"}, "evt_e2edp2")
        check("Contestação perdida (chargeback_lost) reverte a comissão",
              eventually(lambda: psql(f"select count(*) from commissions where business_id='{business}' and status='reversed'")[0][0] == "2"))

        # ---------------------------------------------------------------- 5. Indicação de usuários
        s, _ = signup(Http(app.base), "indicado@example.com", f"ref=u-{ref_code}&utm_source=whatsapp&utm_content=convite")
        check("Cadastro com ?ref=u-CODIGO registra a indicação na Central (pseudônimo, sem e-mail real)",
              eventually(lambda: psql(f"select count(*) from referrals where business_id='{business}'")[0][0] == "1"))
        referee = Http(app.base)
        signup(referee, "indicado2@example.com", f"ref=u-{ref_code}")  # 2º indicado (cus_e2e3 na sequência de clientes)
        (work / "sub.txt").write_text("cus_e2e3,active,0")
        s, _, h = referee.call("POST", "/assinatura/checkout", form={"price": plan_id}, headers={"Origin": app.base})
        webhook(app, "customer.subscription.created", {"id": "sub_e2e3", "customer": "cus_e2e3"}, "evt_e2esub3")
        webhook(app, "invoice.paid", {**invoice, "id": "in_e2e4", "customer": "cus_e2e3", "subscription": "sub_e2e3", "status_transitions": {"paid_at": int(time.time())}}, "evt_e2epaid4")
        rew = eventually(lambda: psql(f"select role,status from referral_rewards where business_id='{business}' order by role") or None)
        check("1ª cobrança do indicado gera recompensas em pending_owner (nada concedido sem aprovação)",
              rew and all(r[1] == "pending_owner" for r in rew) and len(rew) >= 2, str(rew))

        # ---------------------------------------------------------------- 6. Painel: conteúdo -> cadastro -> assinatura
        _, dash = cen.json("GET", f"{B}/dashboard/funnel", None, auth)
        txt = json.dumps(dash)
        check("Painel da Central recebe cadastro e assinatura com o conteúdo de origem (reel-jiboia)",
              "cadastro" in txt and "assinatura" in txt, txt[:160])
        _, ads = cen.json("GET", f"{B}/dashboard/ads?origem=todas", None, auth)
        money = [o for o in ((ads or {}).get("porOrigem") or {"x": ads}).values() if isinstance(o, dict) and (o.get("receitaBruta") or 0) > 0]
        check("Painel recebe receita (cartão, em reais) e reembolso total; ROI usa a receita líquida",
              bool(money) and money[0]["reembolsos"] > 0 and money[0]["receita"] == round(money[0]["receitaBruta"] - money[0]["reembolsos"], 2),
              json.dumps(ads)[:300])
        n_app = sqlite3.connect(dbfile).execute("select status,count(*) from central_outbox group by status").fetchall()
        check("Fila de saída do app sem itens mortos", all(r[0] != "dead" for r in n_app), str(n_app))

        # ---------------------------------------------------------------- 7. Resiliência: Central fora do ar
        central_proc = next(p for p in procs if "src/main.ts" in p.args)
        subprocess.run(["pkill", "-P", str(central_proc.pid)])
        central_proc.terminate()
        central_proc.wait(timeout=15)
        subprocess.run(["bash", "-c", f"kill $(lsof -ti tcp:{cport}) 2>/dev/null"], capture_output=True)
        time.sleep(1)
        t0 = time.time()
        s, _ = signup(Http(app.base), "durante-queda@example.com", utm)
        check("Com a Central FORA do ar o cadastro do usuário funciona normalmente (303)", s == 303 and time.time() - t0 < 8, f"{s} em {time.time() - t0:.1f}s")
        time.sleep(2)
        pend = sqlite3.connect(dbfile).execute("select count(*) from central_outbox where status='pending'").fetchone()[0]
        check("Eventos ficam na fila persistente do app", pend >= 2, f"pendentes={pend}")
        start_central()
        sqlite3.connect(dbfile).execute("update central_outbox set due=0").connection.commit()
        check("Central volta: a fila é entregue sozinha (reenvio) e a atribuição aparece",
              eventually(lambda: psql(f"select count(*) from attributions where business_id='{business}'")[0][0] == "3", timeout=60, step=2))
    finally:
        for p in procs:
            try:
                p.terminate()
            except Exception:  # noqa: BLE001
                pass
        subprocess.run(["bash", "-c", f"kill $(lsof -ti tcp:{cport}) $(lsof -ti tcp:{aport}) 2>/dev/null"], capture_output=True)
    failed = [n for n, ok in results if not ok]
    print(f"\nRESUMO: {len(results) - len(failed)}/{len(results)} verificações OK" + (f"; FALHARAM: {failed}" if failed else ""))
    print(f"Logs: {work}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
