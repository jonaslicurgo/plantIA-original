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
IG_ID = "17841400000000000"
PAGE_ID = "100000000000000"


def erro(codigo, mensagem, status=400, sub=None, transitorio=False):
    corpo = {"error": {"message": mensagem, "type": "OAuthException", "code": codigo, "is_transient": transitorio}}
    if sub:
        corpo["error"]["error_subcode"] = sub
    return status, corpo


class GraphSimulada:
    def __init__(self, ig_id=IG_ID, page_id=PAGE_ID, token=TOKEN_SIMULADO, usuario="planetia.contato",
                 pagina="Planet-ia", escopos=None, polls_processando=1):
        self.ig_id, self.page_id, self.token = ig_id, page_id, token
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
        if alvo.hostname == "rupload.facebook.com":
            caminho = "/".join(partes)
            token = (cabecalhos.get("Authorization") or "").removeprefix("OAuth ").strip()
        else:
            caminho = "/".join(partes[1:])
            token = parametros.get("access_token")
        self.chamadas.append((metodo, caminho, {k: v for k, v in parametros.items()
                                                if k not in {"access_token", "appsecret_proof"}}))
        injetada = self._falha(metodo, caminho)
        if injetada:
            return injetada
        if caminho == "debug_token":
            return 200, {"data": {"is_valid": self.token_valido, "expires_at": self.expira_em,
                                  "data_access_expires_at": 0, "scopes": self.escopos, "type": "PAGE",
                                  "profile_id": self.page_id}}
        if caminho == "oauth/access_token":
            return 200, {"access_token": TOKEN_SIMULADO + "-USUARIO-NOVO", "expires_in": 5184000}
        if token not in {self.token, TOKEN_SIMULADO + "-USUARIO-NOVO"} or not self.token_valido:
            return erro(190, "Error validating access token: Session has expired.", 400, 463)
        resposta = self._rotear(metodo, caminho, parametros, cabecalhos)
        if any(re.search(p, caminho) for p in self.perder_resposta) and metodo == "POST":
            self.perder_resposta.clear()
            raise TimeoutError("resposta perdida (simulado)")
        return resposta

    def _novo_id(self):
        return str(next(self.ids))

    def _rotear(self, metodo, caminho, p, cab):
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
            if "instagram_content_publish" not in self.escopos:
                return erro(10, "Application does not have permission for this action", 403)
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
