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

GRAPH = "https://graph.facebook.com"
RUPLOAD = "https://rupload.facebook.com"
HOSTS_META = frozenset({"graph.facebook.com", "rupload.facebook.com"})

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

    # ---- base -------------------------------------------------------------------
    def _prova(self, token):
        if not self.config.app_secret:
            return {}
        assinatura = hmac.new(self.config.app_secret.encode(), token.encode(), hashlib.sha256).hexdigest()
        return {"appsecret_proof": assinatura}

    def chamar(self, metodo, caminho, parametros=None, token=None, host=GRAPH, cabecalhos=None):
        token = token or self.token
        if not token:
            raise ErroMeta("token", "token ausente")
        p = {k: (json.dumps(v) if isinstance(v, (list, dict)) else v) for k, v in (parametros or {}).items()
             if v is not None}
        p["access_token"] = token
        p.update(self._prova(token))
        url = f"{host}/{self.versao}/{caminho.lstrip('/')}"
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

    def ig_conta(self, ig_id):
        return self.chamar("GET", ig_id, {"fields": "id,username,name"})

    def ig_limite(self, ig_id):
        corpo = self.chamar("GET", f"{ig_id}/content_publishing_limit", {"fields": "quota_usage,config"})
        dados = (corpo.get("data") or [{}])[0]
        return dados.get("quota_usage", 0), (dados.get("config") or {}).get("quota_total")

    # ---- Instagram ---------------------------------------------------------------
    def ig_criar_container(self, ig_id, **campos):
        return self.chamar("POST", f"{ig_id}/media", campos)["id"]

    def ig_status(self, container_id):
        return self.chamar("GET", container_id, {"fields": "status_code,status"}).get("status_code")

    def ig_publicar(self, ig_id, container_id):
        return self.chamar("POST", f"{ig_id}/media_publish", {"creation_id": container_id})["id"]

    def ig_recentes(self, ig_id, limite=25):
        return self.chamar("GET", f"{ig_id}/media", {"fields": "id,caption,timestamp,media_product_type",
                                                    "limit": limite}).get("data", [])

    def ig_insights(self, midia_id, metricas):
        corpo = self.chamar("GET", f"{midia_id}/insights", {"metric": ",".join(metricas)})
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
