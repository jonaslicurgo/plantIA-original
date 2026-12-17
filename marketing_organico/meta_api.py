"""Cliente das APIs oficiais da Meta (Graph API: Instagram profissional e Página do Facebook).

Sem login por navegador e sem raspagem: só HTTPS para graph.facebook.com e rupload.facebook.com,
com token de Página. O token vai no corpo (POST) ou no parâmetro da consulta e nunca é registrado.
"""

from __future__ import annotations

import hashlib
import hmac
import json

import urllib.error
import urllib.parse
import urllib.request
from .config import TOKEN_NO_PROXY

GRAPH = "https://graph.facebook.com"
GRAPH_IG = "https://graph.instagram.com"       # API do Instagram com login do Instagram
API_IG = "https://api.instagram.com"           # troca do código OAuth do Instagram
RUPLOAD = "https://rupload.facebook.com"
HOSTS_META = frozenset({"graph.facebook.com", "rupload.facebook.com", "graph.instagram.com", "api.instagram.com"})

# Classificação dos códigos de erro documentados da Graph API.
CODIGOS_TOKEN = {190, 102, 463, 467}
CODIGOS_PERMISSAO = {10, 200, 3, 299}
CODIGOS_LIMITE = {4, 17, 32, 613, 80001, 80002, 80004, 80005, 80006, 80008, 80014}
CODIGOS_TEMPORARIOS = {1, 2, -1, 9004, 9007, 368}


class ErroMeta(Exception):
    """Erro classificado: token, permissao, limite, temporario, definitivo, rede."""

    def __init__(self, tipo, mensagem, codigo=None, subcodigo=None, status=None):
        super().__init__(mensagem)
        self.tipo, self.codigo, self.subcodigo, self.status = tipo, codigo, subcodigo, status

    @property
    def repetivel(self):
        return self.tipo in {"limite", "temporario", "rede"}


def classificar(status, corpo):
    erro = (corpo or {}).get("error") or {}
    codigo, sub = erro.get("code"), erro.get("error_subcode")
    mensagem = str(erro.get("message") or f"HTTP {status}")[:300]
    if codigo in CODIGOS_TOKEN or sub in {458, 459, 460, 463, 464, 467}:
        return ErroMeta("token", mensagem, codigo, sub, status)
    if codigo in CODIGOS_PERMISSAO or (isinstance(codigo, int) and 200 <= codigo <= 299):
        return ErroMeta("permissao", mensagem, codigo, sub, status)
    if codigo in CODIGOS_LIMITE or status == 429:
        return ErroMeta("limite", mensagem, codigo, sub, status)
    if codigo in CODIGOS_TEMPORARIOS or erro.get("is_transient") or (status and status >= 500):
        return ErroMeta("temporario", mensagem, codigo, sub, status)
    return ErroMeta("definitivo", mensagem, codigo, sub, status)


def transporte_real(metodo, url, parametros, cabecalhos, timeout=60):
    """HTTPS real. Só usado no modo publicação ou em `verificar`; nunca no modo simulação."""
    alvo = urllib.parse.urlparse(url)
    if alvo.scheme != "https" or alvo.hostname not in HOSTS_META:
        raise ErroMeta("definitivo", "destino fora das APIs oficiais da Meta")
    dados = None
    if metodo == "GET":
        url = f"{url}?{urllib.parse.urlencode(parametros)}" if parametros else url
    else:
        dados = urllib.parse.urlencode(parametros).encode()
    pedido = urllib.request.Request(url, data=dados, method=metodo,
                                    headers={"User-Agent": "planet-ia-marketing/1.0", **cabecalhos})
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
            return resposta.status, json.loads(resposta.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ErroMeta("rede", f"falha de rede: {type(e).__name__}") from None


class ClienteMeta:
    def __init__(self, config, transporte, token=None):
        self.config = config
        self.transporte = transporte
        self.token = token if token is not None else config.page_token
        self.versao = config.graph_versao
        # Instagram: token e host próprios. Autorizar o Instagram não autoriza a Página (e vice-versa).
        self.ig_login = config.ig_auth == "instagram"
        self.ig_unificado = config.ig_auth == "unificado"
        self.ig_host = GRAPH_IG if self.ig_login else GRAPH
        self.ig_token = config.ig_token if (self.ig_login or self.ig_unificado) else self.token

    # ---- base -------------------------------------------------------------------
    def _prova(self, token, host=GRAPH):
        if host != GRAPH or not self.config.app_secret or "|" in token or token == TOKEN_NO_PROXY:
            return {}
        assinatura = hmac.new(self.config.app_secret.encode(), token.encode(), hashlib.sha256).hexdigest()
        return {"appsecret_proof": assinatura}

    def chamar(self, metodo, caminho, parametros=None, token=None, host=GRAPH, cabecalhos=None, versionado=True,
               sem_token=False):
        token = token or self.token
        if not token and not sem_token:
            raise ErroMeta("token", "token ausente")
        p = {k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in (parametros or {}).items()
             if v is not None}
        if token == TOKEN_NO_PROXY:
            # O cofre de rede injeta o token como cabeçalho Authorization; nada de token na URL.
            if host not in {GRAPH_IG, GRAPH}:
                raise ErroMeta("token", "token por proxy só vale para a Graph API")
        elif not sem_token:
            p["access_token"] = token
            p.update(self._prova(token, host))
        url = f"{host}/{self.versao}/{caminho.lstrip('/')}" if versionado else f"{host}/{caminho.lstrip('/')}"
        status, corpo = self.transporte(metodo, url, p, cabecalhos or {})
        if status >= 400 or (isinstance(corpo, dict) and "error" in corpo):
            raise classificar(status, corpo)
        return corpo

    # ---- verificação --------------------------------------------------------------
    def depurar_token(self, token=None):
        if not (self.config.app_id and self.config.app_secret):
            raise ErroMeta("permissao", "PLANET_MKT_META_APP_ID/APP_SECRET ausentes para depurar o token")
        app_token = f"{self.config.app_id}|{self.config.app_secret}"
        corpo = self.chamar("GET", "debug_token", {"input_token": token or self.token}, token=app_token)
        return corpo.get("data", {})

    def pagina(self, page_id):
        return self.chamar("GET", page_id, {"fields": "id,name,instagram_business_account{id,username}"})

    def _ig(self, metodo, caminho, parametros=None):
        if not self.ig_token:
            raise ErroMeta("token", "token do Instagram ausente")
        return self.chamar(metodo, caminho, parametros, token=self.ig_token, host=self.ig_host)

    def ig_conta(self, ig_id):
        if self.ig_unificado:
            # Token de usuário do sistema: /me é o usuário do sistema; as contas vêm de assigned_instagram_accounts.
            contas = self._ig("GET", "me/assigned_instagram_accounts", {"fields": "id,username"}).get("data") or []
            escolhida = next((c for c in contas if ig_id and str(c.get("id")) == str(ig_id)), None) or next(
                (c for c in contas if c.get("username") == "planetia.contato"), None) or (contas[0] if contas else {})
            return {"id": str(escolhida.get("id") or ""), "username": escolhida.get("username"),
                    "contas": [c.get("username") for c in contas]}
        if self.ig_login:
            corpo = self._ig("GET", "me", {"fields": "user_id,username,account_type"})
            return {"id": str(corpo.get("user_id") or corpo.get("id")), "username": corpo.get("username"),
                    "account_type": corpo.get("account_type")}
        return self._ig("GET", ig_id, {"fields": "id,username,name"})

    def permissoes_concedidas(self):
        """Login unificado: GET /me/permissions (somente leitura). Devolve o conjunto das concedidas."""
        corpo = self._ig("GET", "me/permissions")
        return {p.get("permission") for p in corpo.get("data") or [] if p.get("status") == "granted"}

    def carregar_pagina_unificado(self, nome_esperado):
        """Login unificado: acha a Página compartilhada e guarda o token dela SÓ na memória deste processo."""
        corpo = self._ig("GET", "me/accounts", {"fields": "id,name,access_token,tasks"})
        for pagina in corpo.get("data") or []:
            if (pagina.get("name") or "").lower() == nome_esperado.lower():
                if pagina.get("access_token"):
                    self.token = pagina["access_token"]
                return {"id": str(pagina.get("id")), "name": pagina.get("name"), "tasks": pagina.get("tasks") or [],
                        "token_carregado": bool(pagina.get("access_token"))}
        return {"id": "", "name": None, "tasks": [], "token_carregado": False,
                "paginas_visiveis": len(corpo.get("data") or [])}

    def negocio_cliente(self):
        """Login unificado: valida o token e devolve o ID do portfólio empresarial (client_business_id)."""
        return self._ig("GET", "me", {"fields": "client_business_id"})

    def ig_limite(self, ig_id):
        corpo = self._ig("GET", f"{ig_id}/content_publishing_limit", {"fields": "quota_usage,config"})
        dados = (corpo.get("data") or [{}])[0]
        return dados.get("quota_usage", 0), (dados.get("config") or {}).get("quota_total")

    # ---- Instagram ---------------------------------------------------------------
    def ig_criar_container(self, ig_id, **campos):
        return self._ig("POST", f"{ig_id}/media", campos)["id"]

    def ig_status(self, container_id):
        return self._ig("GET", container_id, {"fields": "status_code,status"}).get("status_code")

    def ig_publicar(self, ig_id, container_id):
        return self._ig("POST", f"{ig_id}/media_publish", {"creation_id": container_id})["id"]

    def ig_recentes(self, ig_id, limite=25):
        return self._ig("GET", f"{ig_id}/media", {"fields": "id,caption,timestamp,media_product_type",
                                                    "limit": limite}).get("data", [])

    def ig_insights(self, midia_id, metricas):
        corpo = self._ig("GET", f"{midia_id}/insights", {"metric": ",".join(metricas)})
        return {m["name"]: (m.get("values") or [{}])[0].get("value", m.get("total_value", {}).get("value"))
                for m in corpo.get("data", [])}

    # ---- Página do Facebook ---------------------------------------------------------
    def fb_foto(self, page_id, url, legenda=None, publicada=True):
        corpo = self.chamar("POST", f"{page_id}/photos", {"url": url, "message": legenda,
                                                         "published": "true" if publicada else "false"})
        return corpo.get("post_id") or corpo["id"], corpo["id"]

    def fb_post_multifoto(self, page_id, foto_ids, legenda):
        anexos = {f"attached_media[{i}]": json.dumps({"media_fbid": fid}) for i, fid in enumerate(foto_ids)}
        return self.chamar("POST", f"{page_id}/feed", {"message": legenda, **anexos})["id"]

    def fb_story_foto(self, page_id, foto_id):
        return self.chamar("POST", f"{page_id}/photo_stories", {"photo_id": foto_id}).get("post_id")

    def fb_video_iniciar(self, page_id, borda):
        corpo = self.chamar("POST", f"{page_id}/{borda}", {"upload_phase": "start"})
        return corpo["video_id"]

    def fb_video_enviar(self, video_id, url_arquivo):
        """Envio hospedado: a Meta baixa o arquivo de `url_arquivo` (cabeçalho Authorization: OAuth)."""
        if not self.token:
            raise ErroMeta("token", "token ausente")
        url = f"{RUPLOAD}/video-upload/{self.versao}/{video_id}"
        status, corpo = self.transporte("POST", url, {}, {"Authorization": f"OAuth {self.token}",
                                                          "file_url": url_arquivo})
        if status >= 400 or (isinstance(corpo, dict) and "error" in corpo):
            raise classificar(status, corpo)
        return corpo

    def fb_video_concluir(self, page_id, borda, video_id, descricao=None):
        corpo = self.chamar("POST", f"{page_id}/{borda}", {"upload_phase": "finish", "video_id": video_id,
                                                           "video_state": "PUBLISHED", "description": descricao})
        return corpo.get("post_id") or video_id

    def fb_recentes(self, page_id, limite=25):
        return self.chamar("GET", f"{page_id}/published_posts", {"fields": "id,message,created_time",
                                                                 "limit": limite}).get("data", [])

    def fb_insights(self, post_id, metricas):
        corpo = self.chamar("GET", f"{post_id}/insights", {"metric": ",".join(metricas)})
        return {m["name"]: (m.get("values") or [{}])[0].get("value") for m in corpo.get("data", [])}

    # ---- renovação (token de usuário de longa duração -> token de Página) --------------
    def trocar_token_usuario(self, user_token):
        corpo = self.chamar("GET", "oauth/access_token", {
            "grant_type": "fb_exchange_token", "client_id": self.config.app_id,
            "client_secret": self.config.app_secret, "fb_exchange_token": user_token}, token=user_token)
        return corpo["access_token"], corpo.get("expires_in")

    def token_da_pagina(self, page_id, user_token):
        return self.chamar("GET", page_id, {"fields": "access_token"}, token=user_token)["access_token"]

    # ---- Instagram com login do Instagram: renovação do token de longa duração (60 dias) ---------
    def ig_renovar(self):
        """Só para token de longa duração com pelo menos 24 h de emitido. Devolve (token, expira_em_s)."""
        corpo = self.chamar("GET", "refresh_access_token", {"grant_type": "ig_refresh_token"}, token=self.ig_token,
                            host=GRAPH_IG, versionado=False)
        return corpo["access_token"], corpo.get("expires_in")


# ---- OAuth oficial (o proprietário autoriza no navegador DELE; o código é colado no terminal DELE) ----
ESCOPOS_IG = ("instagram_business_basic", "instagram_business_content_publish", "instagram_business_manage_insights")
ESCOPOS_FB = ("pages_show_list", "pages_read_engagement", "pages_manage_posts", "read_insights", "business_management")


def url_autorizacao(config, rede, estado):
    if rede == "instagram":
        if not (config.ig_app_id and config.redirect_uri):
            raise ValueError("defina PLANET_MKT_IG_APP_ID e PLANET_MKT_REDIRECT_URI")
        q = {"client_id": config.ig_app_id, "redirect_uri": config.redirect_uri, "response_type": "code",
             "scope": ",".join(ESCOPOS_IG), "state": estado}
        return "https://www.instagram.com/oauth/authorize?" + urllib.parse.urlencode(q)
    if not (config.app_id and config.redirect_uri):
        raise ValueError("defina PLANET_MKT_META_APP_ID e PLANET_MKT_REDIRECT_URI")
    q = {"client_id": config.app_id, "redirect_uri": config.redirect_uri, "response_type": "code",
         "scope": ",".join(ESCOPOS_FB), "state": estado}
    return f"https://www.facebook.com/{config.graph_versao}/dialog/oauth?" + urllib.parse.urlencode(q)


def trocar_codigo(cliente, rede, codigo):
    """Código OAuth -> token de longa duração. Instagram: token do usuário do Instagram (60 dias).
    Facebook: token de usuário de longa duração -> token da Página (sem expiração enquanto válido)."""
    cfg = cliente.config
    if rede == "instagram":
        corpo = cliente.chamar("POST", "oauth/access_token", {
            "client_id": cfg.ig_app_id, "client_secret": cfg.ig_app_secret, "grant_type": "authorization_code",
            "redirect_uri": cfg.redirect_uri, "code": codigo}, host=API_IG, versionado=False, sem_token=True)
        curto = corpo.get("access_token") or (corpo.get("data") or [{}])[0].get("access_token")
        permissoes = corpo.get("permissions") or (corpo.get("data") or [{}])[0].get("permissions") or ""
        longo = cliente.chamar("GET", "access_token", {"grant_type": "ig_exchange_token",
                                                        "client_secret": cfg.ig_app_secret},
                               token=curto, host=GRAPH_IG, versionado=False)
        lista = permissoes.split(",") if isinstance(permissoes, str) else list(permissoes)
        return {"ig_token": longo["access_token"], "expira_em_s": longo.get("expires_in"),
                "permissoes_instagram": [p.strip() for p in lista if p.strip()]}
    corpo = cliente.chamar("GET", "oauth/access_token", {
        "client_id": cfg.app_id, "client_secret": cfg.app_secret, "redirect_uri": cfg.redirect_uri,
        "code": codigo}, sem_token=True)
    usuario, _exp = cliente.trocar_token_usuario(corpo["access_token"])
    pagina = cliente.token_da_pagina(cfg.fb_page_id, usuario)
    return {"page_token": pagina, "user_token": usuario}
