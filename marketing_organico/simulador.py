"""Simulador da Graph API (Instagram + Página do Facebook) para o modo simulação e para os testes.

Reproduz o comportamento documentado: containers com processamento assíncrono, publicação em duas etapas,
limite de 50 publicações por 24 h, erros de token/permissão/limite, upload hospedado de vídeo e insights.
Nenhuma chamada de rede é feita.
"""

from __future__ import annotations

import itertools
import re
from urllib.parse import urlparse

TOKEN_SIMULADO = "SIMULADO-PAGE-TOKEN"
TOKEN_IG_SIMULADO = "SIMULADO-IG-TOKEN"
TOKEN_SUAT_SIMULADO = "SIMULADO-EAG-USUARIO-DO-SISTEMA"  # login unificado
IG_ID = "17841400000000000"
PAGE_ID = "100000000000000"


def erro(codigo, mensagem, status=400, sub=None, transitorio=False):
    corpo = {"error": {"message": mensagem, "type": "OAuthException", "code": codigo, "is_transient": transitorio}}
    if sub:
        corpo["error"]["error_subcode"] = sub
    return status, corpo


class GraphSimulada:
    def __init__(self, ig_id=IG_ID, page_id=PAGE_ID, token=TOKEN_SIMULADO, usuario="planetia.contato",
                 pagina="Planet-ia", escopos=None, polls_processando=1, ig_token=TOKEN_IG_SIMULADO, escopos_ig=None):
        self.ig_id, self.page_id, self.token, self.ig_token = ig_id, page_id, token, ig_token
        # Login do Instagram: permissões próprias, independentes das da Página.
        self.escopos_ig = list(escopos_ig if escopos_ig is not None else (
            "instagram_business_basic", "instagram_business_content_publish", "instagram_business_manage_insights"))
        self.ig_token_valido = True
        self.suat, self.suat_valido = TOKEN_SUAT_SIMULADO, True
        self.pagina_compartilhada = True
        self.escopos_unificado = ["instagram_basic", "instagram_content_publish", "instagram_manage_insights",
                                  "instagram_manage_messages", "instagram_manage_comments"]
        self.alvos = {}  # escopo -> lista de IDs autorizados (granular_scopes); vazio = todos
        self.usuario, self.nome_pagina = usuario, pagina
        self.escopos = list(escopos if escopos is not None else (
            "pages_show_list", "pages_read_engagement", "pages_manage_posts", "instagram_basic",
            "instagram_content_publish", "instagram_manage_insights", "read_insights", "business_management"))
        self.token_valido = True
        self.expira_em = 0  # 0 = não expira (token de Página derivado de usuário de longa duração / usuário do sistema)
        self.polls_processando = polls_processando
        self.ids = itertools.count(1000)
        self.containers, self.ig_publicadas = {}, []
        self.fb_fotos, self.fb_posts, self.fb_videos, self.fb_stories = {}, [], {}, []
        self.chamadas = []
        self.falhas = []          # [(metodo, regex_caminho, status, corpo, vezes)]
        self.perder_resposta = set()  # caminhos cuja ação acontece mas a resposta "se perde" (timeout)
        self.uso_24h = 0

    # ---- injeção de falhas ---------------------------------------------------------
    def falhar(self, metodo, padrao, resposta, vezes=1):
        status, corpo = resposta
        self.falhas.append([metodo, re.compile(padrao), status, corpo, vezes])

    def _falha(self, metodo, caminho):
        for f in self.falhas:
            if f[0] == metodo and f[1].search(caminho) and f[4] > 0:
                f[4] -= 1
                return f[2], f[3]
        return None

    # ---- transporte ------------------------------------------------------------------
    def __call__(self, metodo, url, parametros, cabecalhos):
        alvo = urlparse(url)
        partes = alvo.path.strip("/").split("/")
        host_ig = alvo.hostname in {"graph.instagram.com", "api.instagram.com"}
        if alvo.hostname == "rupload.facebook.com":
            caminho = "/".join(partes)
            token = (cabecalhos.get("Authorization") or "").removeprefix("OAuth ").strip()
        else:
            caminho = "/".join(partes[1:]) if partes and re.fullmatch(r"v\d+\.\d+", partes[0]) else "/".join(partes)
            token = parametros.get("access_token") or (cabecalhos.get("Authorization") or "").removeprefix("Bearer ").strip() or None
        self.chamadas.append((metodo, caminho, {k: v for k, v in parametros.items()
                                                if k not in {"access_token", "appsecret_proof"}}))
        injetada = self._falha(metodo, caminho)
        if injetada:
            return injetada
        if host_ig:
            resposta = self._instagram_login(metodo, caminho, parametros, token)
            if resposta is not None:
                return resposta
            if token != self.ig_token or not self.ig_token_valido:
                return erro(190, "Error validating access token: Session has expired.", 400, 463)
            if metodo == "POST" and caminho.endswith("/media") and "instagram_business_content_publish" not in self.escopos_ig:
                return erro(10, "Application does not have permission for this action", 403)
            resposta = self._rotear(metodo, caminho, parametros, cabecalhos, ig_login=True)
            return self._talvez_perder(metodo, caminho, resposta)
        if token == self.suat and alvo.hostname == "graph.facebook.com":
            return self._unificado(metodo, caminho, parametros, cabecalhos)
        if caminho == "debug_token":
            granular = [{"scope": e, **({"target_ids": self.alvos[e]} if e in self.alvos else {})} for e in self.escopos]
            return 200, {"data": {"is_valid": self.token_valido, "expires_at": self.expira_em,
                                  "data_access_expires_at": 0, "scopes": self.escopos, "type": "PAGE",
                                  "profile_id": self.page_id, "granular_scopes": granular}}
        if caminho == "oauth/access_token":
            if parametros.get("code"):
                return 200, {"access_token": "SIMULADO-USUARIO-CURTO", "token_type": "bearer"}
            return 200, {"access_token": TOKEN_SIMULADO + "-USUARIO-NOVO", "expires_in": 5184000}
        if token not in {self.token, TOKEN_SIMULADO + "-USUARIO-NOVO"} or not self.token_valido:
            return erro(190, "Error validating access token: Session has expired.", 400, 463)
        if metodo == "POST" and caminho == f"{self.ig_id}/media" and "instagram_content_publish" not in self.escopos:
            return erro(10, "Application does not have permission for this action", 403)
        return self._talvez_perder(metodo, caminho, self._rotear(metodo, caminho, parametros, cabecalhos))

    def _unificado(self, metodo, caminho, p, cab):
        """Token de usuário do sistema (login unificado): só os ativos compartilhados, em graph.facebook.com."""
        if not self.suat_valido:
            return erro(190, "Error validating access token: Session has expired.", 400, 463)
        if caminho == "me":
            return 200, {"id": "9990001", "client_business_id": "8880001"}
        if caminho == "me/permissions":
            return 200, {"data": [{"permission": e, "status": "granted"} for e in self.escopos_unificado]}
        if caminho == "me/accounts":
            if "pages_show_list" not in self.escopos_unificado or not self.pagina_compartilhada:
                return 200, {"data": []}
            return 200, {"data": [{"id": self.page_id, "name": self.nome_pagina, "access_token": self.token,
                                   "tasks": ["CREATE_CONTENT", "ANALYZE"]}]}
        if caminho == "me/assigned_instagram_accounts":
            if "instagram_basic" not in self.escopos_unificado:
                return erro(10, "Application does not have permission for this action", 403)
            return 200, {"data": [{"id": self.ig_id, "username": self.usuario}]}
        if caminho == self.page_id or caminho.startswith(f"{self.page_id}/"):
            return erro(100, "Unsupported request: the Page is not shared with this system user", 400)
        publicar = (caminho == f"{self.ig_id}/content_publishing_limit"
                    or (metodo == "POST" and caminho in {f"{self.ig_id}/media", f"{self.ig_id}/media_publish"}))
        if publicar and "instagram_content_publish" not in self.escopos_unificado:
            return erro(10, "Application does not have permission for this action", 403)
        if caminho == f"{self.ig_id}/insights" and "instagram_manage_insights" not in self.escopos_unificado:
            return erro(10, "Application does not have permission for this action", 403)
        if caminho == f"{self.ig_id}/insights":
            return 200, {"data": []}
        return self._talvez_perder(metodo, caminho, self._rotear(metodo, caminho, p, cab))

    def _talvez_perder(self, metodo, caminho, resposta):
        if any(re.search(p, caminho) for p in self.perder_resposta) and metodo == "POST":
            self.perder_resposta.clear()
            raise TimeoutError("resposta perdida (simulado)")
        return resposta

    def _instagram_login(self, metodo, caminho, p, token):
        """Rotas exclusivas do login do Instagram (OAuth, troca e renovação do token)."""
        if caminho == "oauth/access_token" and metodo == "POST":
            if p.get("code") != "CODIGO-VALIDO":
                return erro(100, "Invalid authorization code", 400)
            return 200, {"access_token": "SIMULADO-IG-CURTO", "user_id": self.ig_id,
                         "permissions": ",".join(self.escopos_ig)}
        if caminho == "access_token" and p.get("grant_type") == "ig_exchange_token":
            if token != "SIMULADO-IG-CURTO":
                return erro(190, "Invalid short-lived token", 400)
            return 200, {"access_token": self.ig_token, "token_type": "bearer", "expires_in": 5183944}
        if caminho == "refresh_access_token":
            if token != self.ig_token or not self.ig_token_valido:
                return erro(190, "Error validating access token", 400)
            self.ig_token = self.ig_token + "-R"
            return 200, {"access_token": self.ig_token, "token_type": "bearer", "expires_in": 5183944}
        if caminho == "me" and token == self.ig_token and self.ig_token_valido:
            return 200, {"user_id": self.ig_id, "username": self.usuario, "account_type": "BUSINESS"}
        return None

    def _novo_id(self):
        return str(next(self.ids))

    def _rotear(self, metodo, caminho, p, cab, ig_login=False):
        ig, pg = self.ig_id, self.page_id
        if metodo == "GET" and caminho == pg:
            if p.get("fields") == "access_token":
                return 200, {"access_token": self.token, "id": pg}
            return 200, {"id": pg, "name": self.nome_pagina,
                         "instagram_business_account": {"id": ig, "username": self.usuario}}
        if metodo == "GET" and caminho == ig:
            return 200, {"id": ig, "username": self.usuario, "name": "PLANET-IA"}
        if caminho == f"{ig}/content_publishing_limit":
            return 200, {"data": [{"quota_usage": self.uso_24h, "config": {"quota_total": 50, "quota_duration": 86400}}]}
        if metodo == "POST" and caminho == f"{ig}/media":
            cid = self._novo_id()
            tipo = p.get("media_type", "IMAGE")
            if tipo == "CAROUSEL":
                filhos = str(p.get("children", "")).strip("[]").replace('"', "").split(",")
                if not 2 <= len([f for f in filhos if f]) <= 10:
                    return erro(100, "Invalid children", 400)
            elif not (p.get("image_url") or p.get("video_url")):
                return erro(100, "image_url or video_url required", 400)
            pendente = self.polls_processando if tipo in {"REELS", "VIDEO", "STORIES"} and p.get("video_url") else 0
            self.containers[cid] = {"tipo": tipo, "parametros": dict(p), "pendente": pendente, "publicado": False}
            return 200, {"id": cid}
        if metodo == "GET" and caminho in self.containers:
            c = self.containers[caminho]
            if c["publicado"]:
                return 200, {"status_code": "PUBLISHED", "id": caminho}
            if c["pendente"] > 0:
                c["pendente"] -= 1
                return 200, {"status_code": "IN_PROGRESS", "id": caminho}
            return 200, {"status_code": "FINISHED", "id": caminho}
        if metodo == "POST" and caminho == f"{ig}/media_publish":
            c = self.containers.get(str(p.get("creation_id")))
            if not c:
                return erro(100, "Invalid creation_id", 400)
            if c["pendente"] > 0:
                return erro(9007, "Media ID is not available", 400, 2207027)
            if c["publicado"]:
                return erro(100, "Container already published", 400)
            if self.uso_24h >= 50:
                return erro(9, "Application request limit reached", 400, 2207042)
            c["publicado"] = True
            self.uso_24h += 1
            mid = self._novo_id()
            self.ig_publicadas.append({"id": mid, "caption": c["parametros"].get("caption", ""),
                                       "tipo": c["tipo"], "container": p.get("creation_id")})
            return 200, {"id": mid}
        if metodo == "GET" and caminho == f"{ig}/media":
            return 200, {"data": [{"id": m["id"], "caption": m["caption"]} for m in reversed(self.ig_publicadas)]}
        if metodo == "GET" and caminho.endswith("/insights"):
            alvo = caminho.split("/")[0]
            metricas = str(p.get("metric", "")).split(",")
            base = (int(alvo) % 97) + 100 if alvo.isdigit() else 100
            valores = {"views": base * 3, "reach": base * 2, "likes": base // 5, "comments": base // 20,
                       "saved": base // 15, "shares": base // 25, "total_interactions": base // 3,
                       "post_impressions_unique": base * 2, "post_clicks": base // 10, "post_reactions_by_type_total": 0}
            return 200, {"data": [{"name": m, "values": [{"value": valores.get(m, 0)}]} for m in metricas if m]}
        if metodo == "POST" and caminho == f"{pg}/photos":
            if "pages_manage_posts" not in self.escopos:
                return erro(200, "Requires pages_manage_posts permission", 403)
            fid = self._novo_id()
            publicada = p.get("published", "true") == "true"
            self.fb_fotos[fid] = {"url": p.get("url"), "publicada": publicada}
            if publicada:
                post = f"{pg}_{fid}"
                self.fb_posts.append({"id": post, "message": p.get("message", ""), "tipo": "foto"})
                return 200, {"id": fid, "post_id": post}
            return 200, {"id": fid}
        if metodo == "POST" and caminho == f"{pg}/feed":
            post = f"{pg}_{self._novo_id()}"
            anexos = [k for k in p if k.startswith("attached_media")]
            self.fb_posts.append({"id": post, "message": p.get("message", ""), "tipo": "multifoto",
                                  "anexos": len(anexos)})
            return 200, {"id": post}
        if metodo == "POST" and caminho == f"{pg}/photo_stories":
            sid = self._novo_id()
            self.fb_stories.append({"id": sid, "photo_id": p.get("photo_id")})
            return 200, {"success": True, "post_id": sid}
        if metodo == "POST" and caminho in {f"{pg}/video_reels", f"{pg}/video_stories"}:
            if p.get("upload_phase") == "start":
                vid = self._novo_id()
                self.fb_videos[vid] = {"enviado": False, "borda": caminho.split("/")[1]}
                return 200, {"video_id": vid, "upload_url": f"https://rupload.facebook.com/video-upload/v26.0/{vid}"}
            vid = str(p.get("video_id"))
            v = self.fb_videos.get(vid)
            if not v or not v["enviado"]:
                return erro(6000, "There was a problem uploading your video file", 400)
            post = f"{pg}_{vid}"
            if v["borda"] == "video_reels":
                self.fb_posts.append({"id": post, "message": p.get("description", ""), "tipo": "reels"})
            else:
                self.fb_stories.append({"id": post, "video_id": vid})
            return 200, {"success": True, "post_id": post}
        if metodo == "POST" and caminho.startswith("video-upload/"):
            vid = caminho.rsplit("/", 1)[-1]
            if vid not in self.fb_videos or not cab.get("file_url", "").startswith("https://"):
                return erro(100, "Invalid upload", 400)
            self.fb_videos[vid]["enviado"] = True
            return 200, {"success": True}
        if metodo == "GET" and caminho == f"{pg}/published_posts":
            return 200, {"data": [{"id": x["id"], "message": x["message"]} for x in reversed(self.fb_posts)]}
        return erro(100, f"Unsupported request: {metodo} {caminho}", 400)
