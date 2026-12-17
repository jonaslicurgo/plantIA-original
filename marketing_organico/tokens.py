"""Tokens: cofre local seguro, OAuth oficial, monitoramento, renovação e verificação SEPARADA por rede.

Autorizar o Instagram não autoriza a Página do Facebook (e vice-versa): cada rede tem token,
permissões e estado próprios. Nenhum token é registrado em log, banco, auditoria ou painel.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .armazenamento import de_iso, iso
from .config import INSTAGRAM_USUARIO_ESPERADO, PAGINA_FACEBOOK_ESPERADA, PERMISSOES, TOKEN_NO_PROXY
from .meta_api import ErroMeta, trocar_codigo, url_autorizacao

DIAS_ALERTA = 15
RAIZ_REPO = Path(__file__).resolve().parents[1]


class Cofre:
    """Arquivo JSON com permissão 0600, FORA do repositório. Alternativa às variáveis de ambiente."""

    def __init__(self, caminho):
        self.caminho = Path(caminho).expanduser().resolve()
        if RAIZ_REPO in self.caminho.parents or self.caminho == RAIZ_REPO:
            raise ValueError("o cofre não pode ficar dentro do repositório")

    def ler(self):
        if not self.caminho.is_file():
            return {}
        if self.caminho.stat().st_mode & 0o077:
            raise PermissionError("o cofre deve ter permissão 0600 (só o dono lê)")
        return json.loads(self.caminho.read_text(encoding="utf-8"))

    def gravar(self, **valores):
        dados = {**self.ler(), **valores}
        self.caminho.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, temporario = tempfile.mkstemp(dir=self.caminho.parent, prefix=".cofre-")
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(dados, f)
            os.replace(temporario, self.caminho)
        except BaseException:
            Path(temporario).unlink(missing_ok=True)
            raise


def _do_cofre(config, chave):
    return Cofre(config.cofre).ler().get(chave, "") if config.cofre else ""


def token_de_pagina(config):
    return config.page_token or _do_cofre(config, "page_token")


def token_do_instagram(config):
    return config.ig_token or _do_cofre(config, "ig_token")


# ---- OAuth (Instagram e Facebook, separados) ---------------------------------------------------
def iniciar_oauth(config, armazenamento, rede, relogio):
    """Gera a URL oficial de autorização e guarda só o hash do `state` (proteção contra CSRF)."""
    estado = secrets.token_urlsafe(24)
    armazenamento.gravar_estado(f"oauth:{rede}", {"state_sha256": hashlib.sha256(estado.encode()).hexdigest(),
                                                   "criado_em": iso(relogio())})
    armazenamento.auditar("oauth", "iniciado", rede)
    return url_autorizacao(config, rede, estado)


def concluir_oauth(cliente, config, armazenamento, rede, codigo, estado, relogio):
    """Confere o `state`, troca o código por token de longa duração e grava SÓ no cofre (0600)."""
    pendente = armazenamento.ler_estado(f"oauth:{rede}") or {}
    if not pendente or hashlib.sha256(estado.encode()).hexdigest() != pendente.get("state_sha256"):
        raise PermissionError("state inválido: reinicie a autorização")
    if relogio() - de_iso(pendente["criado_em"]) > timedelta(minutes=15):
        raise PermissionError("autorização expirada: reinicie")
    if not config.cofre:
        raise PermissionError("defina PLANET_MKT_COFRE (arquivo 0600 fora do repositório) antes de autorizar")
    resultado = trocar_codigo(cliente, rede, codigo)
    armazenamento.apagar_estado(f"oauth:{rede}")
    if rede == "instagram":
        Cofre(config.cofre).gravar(ig_token=resultado["ig_token"])
        expira = relogio() + timedelta(seconds=int(resultado.get("expira_em_s") or 0)) if resultado.get("expira_em_s") else None
        armazenamento.gravar_estado("token:instagram", {"origem": "oauth", "emitido_em": iso(relogio()),
                                                         "expira_em": iso(expira) if expira else "desconhecido",
                                                         "permissoes": resultado["permissoes_instagram"]})
    else:
        Cofre(config.cofre).gravar(page_token=resultado["page_token"], user_token=resultado["user_token"])
        armazenamento.gravar_estado("token:facebook", {"origem": "oauth", "emitido_em": iso(relogio())})
    armazenamento.auditar("oauth", "concluido", rede)
    return {"rede": rede, "gravado_no_cofre": True}


# ---- monitoramento -----------------------------------------------------------------------------
def _monitorar_facebook(cliente, armazenamento, relogio, rede="facebook", alvo_id=None):
    """Token de Página (login do Facebook): debug_token com granular_scopes (IDs autorizados por permissão)."""
    alertas = []
    dados = cliente.depurar_token()
    agora = relogio()
    expira = int(dados.get("expires_at") or 0)
    granular = {g.get("scope"): g.get("target_ids") for g in dados.get("granular_scopes") or []}
    exigidas = PERMISSOES[(rede, "facebook")]
    escopos = set(dados.get("scopes") or ())
    faltando = [p for p in exigidas if p not in escopos]
    # Permissão concedida para OUTRA página/conta não vale: confere o ID alvo.
    fora_do_alvo = [p for p in exigidas if alvo_id and granular.get(p) and str(alvo_id) not in map(str, granular[p])]
    estado = {"verificado_em": iso(agora), "valido": bool(dados.get("is_valid")), "login": "facebook",
              "expira_em": iso(datetime.fromtimestamp(expira, timezone.utc)) if expira else "nunca",
              "permissoes_faltando": faltando + fora_do_alvo, "invalido": not dados.get("is_valid")}
    if expira:
        dias = (expira - agora.timestamp()) / 86400
        estado["dias_restantes"] = round(dias, 1)
        if dias <= 0:
            alertas.append("token expirado")
            estado["invalido"] = True
        elif dias <= DIAS_ALERTA:
            alertas.append(f"token expira em {dias:.0f} dias: renove")
    if not dados.get("is_valid"):
        alertas.append("token inválido")
    if faltando:
        alertas.append("permissões faltando: " + ", ".join(faltando))
    if fora_do_alvo:
        alertas.append("permissões concedidas para outra conta/página: " + ", ".join(fora_do_alvo))
    return estado, alertas


def _monitorar_instagram_login(cliente, armazenamento, relogio):
    """Token do login do Instagram: identidade por /me e validade pelo registro do OAuth/renovação."""
    agora = relogio()
    anterior = armazenamento.ler_estado("token:instagram") or {}
    conta = cliente.ig_conta(None)
    estado = {**anterior, "verificado_em": iso(agora), "valido": True, "invalido": False, "login": "instagram",
              "usuario": conta.get("username"), "tipo_conta": conta.get("account_type")}
    alertas = []
    exigidas = PERMISSOES[("instagram", "instagram")]
    concedidas = anterior.get("permissoes")
    estado["permissoes_faltando"] = [p for p in exigidas if concedidas is not None and p not in concedidas]
    if estado["permissoes_faltando"]:
        alertas.append("permissões faltando: " + ", ".join(estado["permissoes_faltando"]))
    expira = anterior.get("expira_em")
    if (not expira or expira == "desconhecido") and cliente.ig_token == TOKEN_NO_PROXY:
        # Token gerado no painel do app (60 dias). Sem como lê-lo, conta 60 dias a partir do 1º uso confirmado.
        expira = iso(agora + timedelta(days=60))
        estado["expira_em"], estado["expira_estimado"] = expira, True
    if expira and expira not in {"desconhecido", "nunca"}:
        dias = (de_iso(expira) - agora).total_seconds() / 86400
        estado["dias_restantes"] = round(dias, 1)
        if dias <= 0:
            alertas.append("token expirado")
            estado["invalido"] = True
        elif dias <= DIAS_ALERTA:
            alertas.append(f"token expira em {dias:.0f} dias: renovação automática")
    else:
        alertas.append("validade do token desconhecida: rode `renovar-token --rede instagram` para registrá-la")
    return estado, alertas


def _monitorar_unificado(cliente, armazenamento, relogio, ig_id=None):
    """Login unificado (token de usuário do sistema, graph.facebook.com), somente leitura.

    Validade: /me?fields=client_business_id. Permissões: /me/permissions. Conta: /me/assigned_instagram_accounts.
    Confirmação prática de publicar: cota de publicação (exige instagram_basic + instagram_content_publish).
    Métricas (instagram_manage_insights) só geram aviso: não impedem publicar.
    """
    agora = relogio()
    anterior = armazenamento.ler_estado("token:instagram") or {}
    negocio = cliente.negocio_cliente()
    concedidas = cliente.permissoes_concedidas()
    conta = cliente.ig_conta(ig_id)
    obrigatorias = ("instagram_basic", "instagram_content_publish")
    estado = {**anterior, "verificado_em": iso(agora), "valido": True, "invalido": False, "login": "unificado",
              "usuario": conta.get("username"), "contas_compartilhadas": conta.get("contas"),
              "tem_negocio_cliente": bool(negocio.get("client_business_id")),
              "permissoes_concedidas": sorted(concedidas),
              "expira_em": anterior.get("expira_em") or "nunca",
              "permissoes_faltando": [p for p in obrigatorias if p not in concedidas]}
    alertas = []
    if estado["permissoes_faltando"]:
        alertas.append("permissões faltando: " + ", ".join(estado["permissoes_faltando"]))
    estado["metricas_confirmadas"] = "instagram_manage_insights" in concedidas
    if not estado["metricas_confirmadas"]:
        alertas.append("métricas indisponíveis: adicione instagram_manage_insights (não impede publicar)")
    if not conta.get("id"):
        alertas.append("nenhuma conta do Instagram compartilhada com o app")
        if "instagram_basic" not in estado["permissoes_faltando"]:
            estado["permissoes_faltando"].append("conta @planetia.contato não compartilhada")
        return estado, alertas
    if "instagram_content_publish" in concedidas:
        try:
            cliente.ig_limite(conta["id"])
            estado["publicar_confirmado"] = True
        except ErroMeta as e:
            if e.tipo != "permissao":
                raise
            estado["permissoes_faltando"].append("instagram_content_publish")
            alertas.append("a cota de publicação recusou: confira instagram_content_publish")
    return estado, alertas


def _monitorar_pagina_unificado(cliente, armazenamento, relogio):
    """Página Planet-ia pelo mesmo login unificado: autorização própria, conferida à parte do Instagram."""
    concedidas = cliente.permissoes_concedidas()
    exigidas = ("pages_show_list", "pages_read_engagement", "pages_manage_posts")
    estado = {"verificado_em": iso(relogio()), "login": "unificado", "valido": True, "invalido": False,
              "permissoes_concedidas": sorted(p for p in concedidas if p.startswith("pages_") or p == "read_insights"),
              "permissoes_faltando": [p for p in exigidas if p not in concedidas]}
    alertas = []
    if estado["permissoes_faltando"]:
        alertas.append("permissões da Página faltando: " + ", ".join(estado["permissoes_faltando"]))
    if "read_insights" not in concedidas:
        alertas.append("métricas da Página indisponíveis: adicione read_insights (não impede publicar)")
    pagina = cliente.carregar_pagina_unificado(PAGINA_FACEBOOK_ESPERADA) if "pages_show_list" in concedidas else {}
    if pagina.get("id"):
        estado["pagina_id"], estado["pagina_compartilhada"] = pagina["id"], True
        armazenamento.gravar_estado("fb_page_id", pagina["id"])
        if pagina.get("token_carregado"):
            # O token da Página fica só na memória; entra na lista de segredos que nunca são gravados.
            armazenamento.segredos = tuple(armazenamento.segredos) + (cliente.token,)
    else:
        estado["pagina_compartilhada"] = False
        estado["permissoes_faltando"].append(f"Página {PAGINA_FACEBOOK_ESPERADA} não compartilhada com o app")
        alertas.append(f"a Página {PAGINA_FACEBOOK_ESPERADA} não está entre os ativos do token")
    return estado, alertas


def monitorar(cliente, armazenamento, relogio, config=None, rede=None):
    """Monitora uma rede (ou todas as ativas). Grava estado SEM o token. Devolve (estado, alertas)."""
    redes = [rede] if rede else list(config.redes if config else ("facebook",))
    estados, todos = {}, []
    for r in redes:
        try:
            if r == "facebook" and cliente.ig_unificado:
                estado, alertas = _monitorar_pagina_unificado(cliente, armazenamento, relogio)
            elif r == "instagram" and cliente.ig_unificado:
                estado, alertas = _monitorar_unificado(cliente, armazenamento, relogio,
                                                       config.ig_user_id if config else None)
            elif r == "instagram" and cliente.ig_login:
                estado, alertas = _monitorar_instagram_login(cliente, armazenamento, relogio)
            else:
                estado, alertas = _monitorar_facebook(cliente, armazenamento, relogio, r,
                                                      config.ig_user_id if (config and r == "instagram") else
                                                      (config.fb_page_id if config else None))
        except ErroMeta as e:
            estado = {"verificado_em": iso(relogio()), "erro": str(e), "invalido": e.tipo == "token",
                      "permissoes_faltando": []}
            alertas = [f"não foi possível verificar o token: {e}"]
        armazenamento.gravar_estado(f"token:{r}", estado)
        if estado.get("permissoes_faltando"):
            armazenamento.gravar_estado(f"permissao_ausente:{r}", {"faltando": estado["permissoes_faltando"]})
        else:
            armazenamento.apagar_estado(f"permissao_ausente:{r}")
        armazenamento.auditar("tokens", "monitorado", r, {"alertas": alertas})
        estados[r], todos = estado, todos + [f"{r}: {a}" for a in alertas]
    if rede:
        return estados[rede], todos
    return estados, todos


def renovar(cliente, config, armazenamento, relogio=None, rede="facebook"):
    """Renovação permitida pela Meta, gravada só no cofre 0600.

    Instagram (login do Instagram): refresh_access_token (+60 dias; token com pelo menos 24 h).
    Facebook: token de usuário de longa duração -> novo token da Página. Com usuário do sistema não é preciso.
    """
    if not config.cofre and not (rede == "instagram" and cliente.ig_token == TOKEN_NO_PROXY):
        return {"renovado": False, "motivo": "sem PLANET_MKT_COFRE: atualize o segredo manualmente no local de execução"}
    if rede == "instagram":
        if cliente.ig_unificado:
            return {"renovado": False, "motivo": "login unificado: o token de usuário do sistema não expira por padrão; "
                    "se a configuração definir validade, gere outro no painel do app e atualize o cofre"}
        if not cliente.ig_login:
            return {"renovado": False, "motivo": "Instagram usa o token da Página (login do Facebook)"}
        if cliente.ig_token == TOKEN_NO_PROXY:
            return {"renovado": False, "motivo": "token guardado no cofre de rede: gere um novo no painel do app "
                    "Central de Vendas IA e atualize o segredo (o processo nunca vê o token)"}
        novo, expira_s = cliente.ig_renovar()
        Cofre(config.cofre).gravar(ig_token=novo)
        cliente.ig_token = novo
        agora = relogio() if relogio else datetime.now(timezone.utc)
        anterior = armazenamento.ler_estado("token:instagram") or {}
        armazenamento.gravar_estado("token:instagram", {
            **anterior, "renovado_em": iso(agora), "invalido": False,
            "expira_em": iso(agora + timedelta(seconds=int(expira_s))) if expira_s else "desconhecido"})
        armazenamento.auditar("tokens", "renovado", "instagram", {"expira_em_s": expira_s})
        return {"renovado": True, "rede": "instagram", "expira_em_s": expira_s}
    if not (config.user_token and config.app_id and config.app_secret):
        return {"renovado": False, "motivo": "faltam PLANET_MKT_META_USER_TOKEN, APP_ID ou APP_SECRET"}
    novo_usuario, expira_em = cliente.trocar_token_usuario(config.user_token)
    novo_pagina = cliente.token_da_pagina(config.fb_page_id, novo_usuario)
    Cofre(config.cofre).gravar(page_token=novo_pagina, user_token=novo_usuario)
    armazenamento.apagar_estado("token:facebook")
    armazenamento.auditar("tokens", "renovado", "facebook", {"expira_em_s": expira_em})
    return {"renovado": True, "rede": "facebook", "expira_em_s": expira_em}


def renovar_se_preciso(cliente, config, armazenamento, relogio):
    """Rotina diária: renova o token do Instagram quando faltam <= 15 dias (ou validade desconhecida)."""
    if "instagram" not in config.redes or not cliente.ig_login:
        return None
    estado = armazenamento.ler_estado("token:instagram") or {}
    expira = estado.get("expira_em")
    vencendo = not expira or expira in {"desconhecido"} or (
        expira != "nunca" and de_iso(expira) - relogio() <= timedelta(days=DIAS_ALERTA))
    if not vencendo:
        return None
    try:
        return renovar(cliente, config, armazenamento, relogio, "instagram")
    except ErroMeta as e:
        armazenamento.auditar("tokens", "renovacao_falhou", "instagram", {"erro": str(e)})
        return {"renovado": False, "motivo": str(e)}


# ---- verificação (somente leitura), separada por rede -------------------------------------------
def verificar(cliente, config, armazenamento, relogio):
    relatorio = {"quando": iso(relogio()), "redes_ativas": list(config.redes), "instagram": [], "facebook": [],
                 "ok": True}

    def item(rede, nome, ok, detalhe=""):
        relatorio[rede].append({"item": nome, "ok": bool(ok), "detalhe": detalhe})
        if rede in config.redes:
            relatorio["ok"] &= bool(ok)

    # Instagram
    estado, alertas = monitorar(cliente, armazenamento, relogio, config, "instagram")
    login = ("login unificado (token de usuário do sistema)" if cliente.ig_unificado else
             "login do Instagram" if cliente.ig_login else "login do Facebook (via Página)")
    item("instagram", f"token do Instagram ({login})", not estado.get("invalido") and not estado.get("erro"),
         "; ".join(alertas))
    item("instagram", "permissões do Instagram", not estado.get("permissoes_faltando") and not estado.get("erro"),
         ", ".join(estado.get("permissoes_faltando", [])) or (
             "instagram_content_publish confirmada (cota de publicação respondeu)" if estado.get("publicar_confirmado")
             else "instagram_business_content_publish / instagram_content_publish"))
    try:
        conta = cliente.ig_conta(config.ig_user_id)
        item("instagram", "conta @planetia.contato", conta.get("username") == INSTAGRAM_USUARIO_ESPERADO,
             f"@{conta.get('username')}")
        ig_id = config.ig_user_id or conta.get("id")
        item("instagram", "ID da conta", bool(ig_id) and (not config.ig_user_id or str(conta.get("id")) == str(config.ig_user_id)),
             str(ig_id or ""))
        if ig_id:
            armazenamento.gravar_estado("ig_user_id", str(ig_id))
        uso, total = cliente.ig_limite(ig_id)
        item("instagram", "publicação liberada (cota da API)", uso < (total or 50), f"{uso}/{total} nas últimas 24 h")
    except ErroMeta as e:
        item("instagram", "consulta à conta do Instagram", False, f"{e.tipo}: {e}")

    # Facebook (conferido à parte; desligado não reprova o Instagram)
    if "facebook" in config.redes or token_de_pagina(config) or config.page_token or cliente.ig_unificado:
        estado_fb, alertas_fb = monitorar(cliente, armazenamento, relogio, config, "facebook")
        item("facebook", "token da Página", not estado_fb.get("invalido") and not estado_fb.get("erro"),
             "; ".join(alertas_fb))
        item("facebook", "permissões da Página", not estado_fb.get("permissoes_faltando") and not estado_fb.get("erro"),
             ", ".join(estado_fb.get("permissoes_faltando", [])) or "pages_manage_posts")
        try:
            page_id = str(config.fb_page_id or armazenamento.ler_estado("fb_page_id") or "")
            if cliente.ig_unificado and not estado_fb.get("pagina_compartilhada"):
                raise ErroMeta("permissao", "Página não compartilhada com o app (login unificado)")
            pagina = cliente.pagina(page_id)
            item("facebook", "Página Planet-ia", pagina.get("name", "").lower() == PAGINA_FACEBOOK_ESPERADA.lower(),
                 f"nome: {pagina.get('name')}")
        except ErroMeta as e:
            item("facebook", "consulta à Página", False, f"{e.tipo}: {e}")
    else:
        relatorio["facebook"].append({"item": "Página do Facebook", "ok": False,
                                      "detalhe": "não autorizada (sem token de Página): desligada"})
    if "facebook" not in config.redes:
        relatorio["facebook"].append({"item": "publicação no Facebook", "ok": False,
                                      "detalhe": "desligada (PLANET_MKT_REDES não inclui facebook)"})
    if config.modo == "publicacao":
        item("instagram", "mídia em HTTPS público", config.midia_base_url.startswith("https://"),
             "PLANET_MKT_MIDIA_BASE_URL")
    armazenamento.gravar_estado("verificacao", relatorio)
    armazenamento.auditar("verificador", "verificacao", "", {"ok": relatorio["ok"]})
    return relatorio
