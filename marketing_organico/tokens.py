"""Tokens: cofre local seguro, monitoramento de validade, renovação permitida e verificação das contas."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .armazenamento import iso
from .config import INSTAGRAM_USUARIO_ESPERADO, PAGINA_FACEBOOK_ESPERADA, PERMISSOES_NECESSARIAS
from .meta_api import ErroMeta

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


def token_de_pagina(config):
    if config.page_token:
        return config.page_token
    if config.cofre:
        return Cofre(config.cofre).ler().get("page_token", "")
    return ""


def monitorar(cliente, armazenamento, relogio):
    """Consulta debug_token e grava o estado (sem o token). Devolve o estado e os alertas."""
    alertas = []
    try:
        dados = cliente.depurar_token()
    except ErroMeta as e:
        estado = {"verificado_em": iso(relogio()), "erro": str(e), "invalido": e.tipo == "token"}
        armazenamento.gravar_estado("token", estado)
        return estado, [f"não foi possível depurar o token: {e}"]
    agora = relogio()
    expira = int(dados.get("expires_at") or 0)
    acesso = int(dados.get("data_access_expires_at") or 0)
    escopos = set(dados.get("scopes") or ())
    faltando = [p for p in PERMISSOES_NECESSARIAS if p not in escopos]
    estado = {"verificado_em": iso(agora), "valido": bool(dados.get("is_valid")), "tipo": dados.get("type"),
              "expira_em": iso(datetime.fromtimestamp(expira, timezone.utc)) if expira else "nunca",
              "acesso_a_dados_expira_em": iso(datetime.fromtimestamp(acesso, timezone.utc)) if acesso else "nunca",
              "permissoes_faltando": faltando, "invalido": not dados.get("is_valid")}
    for rotulo, momento in (("token", expira), ("acesso aos dados", acesso)):
        if momento:
            dias = (momento - agora.timestamp()) / 86400
            estado[f"dias_{'token' if rotulo == 'token' else 'acesso'}"] = round(dias, 1)
            if dias <= 0:
                alertas.append(f"{rotulo} expirado")
                estado["invalido"] = True
            elif dias <= DIAS_ALERTA:
                alertas.append(f"{rotulo} expira em {dias:.0f} dias: renove")
    if not dados.get("is_valid"):
        alertas.append("token inválido")
    if faltando:
        alertas.append("permissões faltando: " + ", ".join(faltando))
    armazenamento.gravar_estado("token", estado)
    if not faltando:
        armazenamento.apagar_estado("permissao_ausente")
    armazenamento.auditar("tokens", "monitorado", "", {"alertas": alertas, "faltando": faltando})
    return estado, alertas


def renovar(cliente, config, armazenamento):
    """Renovação permitida pela Meta: troca o token de usuário de longa duração e deriva o token de Página.

    Só grava no cofre (0600). Variáveis de ambiente não podem ser reescritas daqui: nesse caso o
    proprietário atualiza o segredo no painel do serviço onde a automação roda.
    O caminho recomendado é um token de usuário do sistema do Business Manager, que não expira.
    """
    if not (config.user_token and config.app_id and config.app_secret):
        return {"renovado": False, "motivo": "faltam PLANET_MKT_META_USER_TOKEN, APP_ID ou APP_SECRET"}
    novo_usuario, expira_em = cliente.trocar_token_usuario(config.user_token)
    novo_pagina = cliente.token_da_pagina(config.fb_page_id, novo_usuario)
    if not config.cofre:
        armazenamento.auditar("tokens", "renovacao_sem_cofre", "", {})
        return {"renovado": False, "motivo": "sem PLANET_MKT_COFRE: atualize o segredo manualmente"}
    Cofre(config.cofre).gravar(page_token=novo_pagina, user_token=novo_usuario)
    armazenamento.apagar_estado("token")
    armazenamento.auditar("tokens", "renovado", "", {"expira_em_s": expira_em})
    return {"renovado": True, "expira_em_s": expira_em}


def verificar(cliente, config, armazenamento, relogio):
    """Verificação somente leitura: token, permissões, IDs, contas certas e cota de publicação."""
    relatorio = {"quando": iso(relogio()), "itens": [], "ok": True}

    def item(nome, ok, detalhe=""):
        relatorio["itens"].append({"item": nome, "ok": bool(ok), "detalhe": detalhe})
        relatorio["ok"] &= bool(ok)

    item("IDs configurados", config.ig_user_id and config.fb_page_id,
         "PLANET_MKT_IG_USER_ID e PLANET_MKT_FB_PAGE_ID")
    estado, alertas = monitorar(cliente, armazenamento, relogio)
    item("token válido", estado.get("valido") and not estado.get("invalido"), "; ".join(alertas))
    item("permissões", not estado.get("permissoes_faltando"), ", ".join(estado.get("permissoes_faltando", [])))
    try:
        pagina = cliente.pagina(config.fb_page_id)
        item("Página do Facebook", pagina.get("name", "").lower() == PAGINA_FACEBOOK_ESPERADA.lower(),
             f"nome: {pagina.get('name')}")
        vinculada = (pagina.get("instagram_business_account") or {})
        item("Instagram vinculado à Página", vinculada.get("id") == config.ig_user_id,
             f"vinculado: {vinculada.get('username')}")
        conta = cliente.ig_conta(config.ig_user_id)
        item("conta do Instagram", conta.get("username") == INSTAGRAM_USUARIO_ESPERADO, f"@{conta.get('username')}")
        uso, total = cliente.ig_limite(config.ig_user_id)
        item("cota de publicação do Instagram", uso < (total or 50), f"{uso}/{total} nas últimas 24 h")
    except ErroMeta as e:
        item("consulta às contas", False, f"{e.tipo}: {e}")
    if config.modo == "publicacao":
        item("mídia em HTTPS público", config.midia_base_url.startswith("https://"), "PLANET_MKT_MIDIA_BASE_URL")
    armazenamento.gravar_estado("verificacao", relatorio)
    armazenamento.auditar("verificador", "verificacao", "", {"ok": relatorio["ok"]})
    return relatorio
