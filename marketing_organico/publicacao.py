"""Agente de publicação: consome a fila com idempotência, retentativas limitadas e conciliação.

Estados de uma publicação:
pendente -> publicando -> publicado
                       -> processando (container de vídeo ainda em processamento na Meta)
                       -> repetir (erro temporário ou limite; nova tentativa com espera crescente)
                       -> incerto (a resposta se perdeu; concilia com a conta antes de qualquer nova tentativa)
                       -> falhou (erro definitivo ou tentativas esgotadas)
                       -> bloqueado (token inválido ou permissão ausente: a fila inteira para)
                       -> revisao_humana (não dá para provar se publicou; nunca repete sozinho)
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from .armazenamento import agora as _agora, de_iso, iso
from .meta_api import ErroMeta

ESPERA_BASE = 60          # segundos; cresce 4x por tentativa (1 min, 4 min, 16 min...), teto de 2 h
ESPERA_LIMITE = 15 * 60   # mínimo após erro de limite de chamadas
ESPERA_PROCESSAMENTO = 30


class FilaParada(Exception):
    """Token ou permissão: nada mais deve ser tentado até a intervenção humana."""


def espera(tentativas, tipo):
    segundos = min(ESPERA_BASE * (4 ** max(0, tentativas - 1)), 2 * 3600)
    return max(segundos, ESPERA_LIMITE) if tipo == "limite" else segundos


class Publicador:
    def __init__(self, config, armazenamento, cliente, url_midia, relogio=_agora):
        self.config, self.db, self.cliente, self.url_midia, self.relogio = config, armazenamento, cliente, url_midia, relogio

    # ---- portões de segurança -----------------------------------------------------------
    def bloqueio(self):
        """Motivo pelo qual nada pode ser publicado agora (ou None)."""
        if self.config.pausa:
            return "pausa manual (PLANET_MKT_PAUSA=1)"
        if self.config.modo == "rascunho":
            return "modo rascunho: conteúdos ficam aguardando, nada é enviado à Meta"
        if self.config.modo == "publicacao":
            ativacao = self.db.ler_estado("ativacao")
            if not ativacao or ativacao.get("revogada"):
                return "publicação real NÃO autorizada pelo proprietário (rode `ativar` no terminal dele)"
            if not self.config.midia_base_url.startswith("https://"):
                return "PLANET_MKT_MIDIA_BASE_URL ausente: a Meta exige mídia em endereço HTTPS público"
        bloqueadas = self.redes_bloqueadas()
        if bloqueadas and set(self.config.redes) <= set(bloqueadas):
            return "; ".join(f"{r}: {m}" for r, m in bloqueadas.items())
        return None

    def redes_bloqueadas(self):
        """Cada rede para sozinha: token inválido ou permissão ausente no Instagram não afeta a Página."""
        motivos = {}
        for rede in self.config.redes:
            if (self.db.ler_estado(f"token:{rede}") or {}).get("invalido"):
                motivos[rede] = "token inválido ou expirado: renove e rode `verificar`"
            elif self.db.ler_estado(f"permissao_ausente:{rede}"):
                motivos[rede] = "permissão ausente na Meta: veja o relatório de verificação"
        return motivos

    def processar(self, limite=50):
        motivo = self.bloqueio()
        if motivo:
            return {"publicadas": 0, "bloqueio": motivo}
        bloqueadas = dict(self.redes_bloqueadas())
        momento = iso(self.relogio())
        prontas = self.db.publicacoes(
            "status IN ('pendente','repetir','processando','incerto') AND agendado_para<=? "
            "AND (proxima_tentativa IS NULL OR proxima_tentativa<=?) "
            "AND conteudo_id IN (SELECT id FROM conteudos WHERE status='aprovado')", (momento, momento))
        resultado = {"publicadas": 0, "processadas": 0, "bloqueio": None, "redes_bloqueadas": bloqueadas}
        for pub in prontas:
            if resultado["processadas"] >= limite:
                break
            if pub["rede"] not in self.config.redes or pub["rede"] in bloqueadas:
                continue
            try:
                if self._uma(pub):
                    resultado["publicadas"] += 1
                resultado["processadas"] += 1
            except FilaParada as parada:
                bloqueadas[pub["rede"]] = str(parada)
        if bloqueadas and set(self.config.redes) <= set(bloqueadas):
            resultado["bloqueio"] = "; ".join(f"{r}: {m}" for r, m in bloqueadas.items())
        return resultado

    # ---- uma publicação ------------------------------------------------------------------
    def _uma(self, pub):
        if not self.db.reservar(pub["id"], pub["status"], "publicando"):
            return False  # outro processo pegou este item
        conteudo = self.db.conteudo(pub["conteudo_id"])
        try:
            if pub["status"] == "incerto":
                resolvido = self._conciliar(pub, conteudo)
                if resolvido is not None:
                    return resolvido
                pub = self.db.publicacao(pub["id"])
            feito = self._instagram(pub, conteudo) if pub["rede"] == "instagram" else self._facebook(pub, conteudo)
            return feito
        except ErroMeta as e:
            return self._erro(pub, e)

    def _concluir(self, pub, midia_id, conteudo):
        self.db.atualizar_publicacao(pub["id"], status="publicado", midia_id=str(midia_id), erro=None,
                                     proxima_tentativa=None)
        self.db.auditar("publicador", "publicado", pub["id"], {"rede": pub["rede"], "conteudo": conteudo["id"],
                                                                "midia_id": str(midia_id), "modo": self.config.modo})
        self.db.apagar_estado(f"fase:{pub['id']}")
        self._fechar_conteudo(conteudo["id"])
        return True

    def _fechar_conteudo(self, conteudo_id):
        pendentes = self.db.publicacoes("conteudo_id=? AND status!='publicado'", (conteudo_id,))
        if not pendentes:
            self.db.atualizar_conteudo(conteudo_id, status="concluido")

    def _erro(self, pub, e):
        atual = self.db.publicacao(pub["id"])
        tentativas = atual["tentativas"] + (0 if e.tipo == "limite" else 1)
        detalhes = {"rede": pub["rede"], "tipo": e.tipo, "codigo": e.codigo, "mensagem": str(e)}
        if e.tipo == "token":
            self.db.atualizar_publicacao(pub["id"], status="bloqueado", erro=str(e))
            self.db.gravar_estado(f"token:{pub['rede']}", {"invalido": True, "motivo": str(e), "quando": iso(self.relogio())})
            self.db.auditar("publicador", "fila_parada_token", pub["id"], detalhes)
            raise FilaParada("token inválido ou expirado: renove e rode `verificar`")
        if e.tipo == "permissao":
            self.db.atualizar_publicacao(pub["id"], status="bloqueado", erro=str(e))
            self.db.gravar_estado(f"permissao_ausente:{pub['rede']}", {"motivo": str(e), "codigo": e.codigo})
            self.db.auditar("publicador", "fila_parada_permissao", pub["id"], detalhes)
            raise FilaParada("permissão ausente na Meta: veja o relatório de verificação")
        if e.repetivel and tentativas < self.config.max_tentativas:
            proxima = self.relogio() + timedelta(seconds=espera(max(tentativas, 1), e.tipo))
            self.db.atualizar_publicacao(pub["id"], status="repetir", tentativas=tentativas, erro=str(e),
                                         proxima_tentativa=iso(proxima))
            self.db.auditar("publicador", "repetir", pub["id"], {**detalhes, "tentativas": tentativas})
            return False
        self.db.atualizar_publicacao(pub["id"], status="falhou", tentativas=tentativas, erro=str(e))
        self.db.auditar("publicador", "falhou", pub["id"], {**detalhes, "tentativas": tentativas})
        return False

    def _incerto(self, pub, motivo):
        self.db.atualizar_publicacao(pub["id"], status="incerto", erro=motivo,
                                     proxima_tentativa=iso(self.relogio() + timedelta(seconds=ESPERA_BASE)))
        self.db.auditar("publicador", "incerto", pub["id"], {"rede": pub["rede"], "motivo": motivo})
        return False

    def _urls(self, conteudo):
        return [self.url_midia(Path(m).name) for m in conteudo["midias"]]

    # ---- Instagram -------------------------------------------------------------------------
    def _instagram(self, pub, conteudo):
        ig, formato = self.config.ig_user_id, conteudo["formato"]
        urls = self._urls(conteudo)
        container = pub.get("container_id")
        if not container:
            container = self._ig_container(ig, formato, urls, conteudo["legenda_ig"], pub)
            self.db.atualizar_publicacao(pub["id"], container_id=container)
            self.db.auditar("publicador", "container_criado", pub["id"], {"rede": "instagram", "container": container})
        estado = self.cliente.ig_status(container)
        if estado == "PUBLISHED":
            return self._conciliar_ig(pub, conteudo, container, ja_publicado=True)
        if estado == "IN_PROGRESS":
            self.db.atualizar_publicacao(pub["id"], status="processando", proxima_tentativa=iso(
                self.relogio() + timedelta(seconds=ESPERA_PROCESSAMENTO)))
            return False
        if estado in {"ERROR", "EXPIRED"}:
            self.db.atualizar_publicacao(pub["id"], container_id=None, filhos=None)
            raise ErroMeta("temporario", f"container {estado.lower()}: será recriado")
        uso, total = self.cliente.ig_limite(ig)
        teto = min(self.config.limite_ig_24h, total or self.config.limite_ig_24h)
        if uso >= teto:
            raise ErroMeta("limite", f"limite de publicações do Instagram em 24 h atingido ({uso}/{teto})")
        try:
            midia_id = self.cliente.ig_publicar(ig, container)
        except ErroMeta as e:
            if e.tipo == "rede":
                return self._incerto(pub, "resposta da publicação perdida no Instagram")
            if e.codigo == 9007:  # mídia ainda não pronta
                self.db.atualizar_publicacao(pub["id"], status="processando", proxima_tentativa=iso(
                    self.relogio() + timedelta(seconds=ESPERA_PROCESSAMENTO)))
                return False
            raise
        except (TimeoutError, OSError):
            return self._incerto(pub, "resposta da publicação perdida no Instagram")
        return self._concluir(pub, midia_id, conteudo)

    def _ig_container(self, ig, formato, urls, legenda, pub):
        video = urls[0].endswith(".mp4")
        if formato == "carrossel":
            filhos = list(pub.get("filhos") or [])
            for url in urls[len(filhos):]:
                filhos.append(self.cliente.ig_criar_container(ig, image_url=url, is_carousel_item="true"))
                self.db.atualizar_publicacao(pub["id"], filhos=filhos)  # retomada sem recriar filhos
            return self.cliente.ig_criar_container(ig, media_type="CAROUSEL", children=",".join(filhos), caption=legenda)
        if formato == "reels":
            return self.cliente.ig_criar_container(ig, media_type="REELS", video_url=urls[0], caption=legenda,
                                                   share_to_feed="true")
        if formato == "stories":
            campo = {"video_url": urls[0]} if video else {"image_url": urls[0]}
            return self.cliente.ig_criar_container(ig, media_type="STORIES", **campo)
        return self.cliente.ig_criar_container(ig, image_url=urls[0], caption=legenda)

    # ---- Facebook ---------------------------------------------------------------------------
    def _facebook(self, pub, conteudo):
        pg, formato = self.config.fb_page_id, conteudo["formato"]
        urls, legenda = self._urls(conteudo), conteudo["legenda_fb"]
        try:
            if formato == "carrossel":
                fotos = list(pub.get("filhos") or [])
                for url in urls[len(fotos):]:
                    fotos.append(self.cliente.fb_foto(pg, url, publicada=False)[1])
                    self.db.atualizar_publicacao(pub["id"], filhos=fotos)
                self._marcar_fase(pub)
                return self._concluir(pub, self.cliente.fb_post_multifoto(pg, fotos, legenda), conteudo)
            if formato == "reels" or (formato == "stories" and urls[0].endswith(".mp4")):
                borda = "video_reels" if formato == "reels" else "video_stories"
                video = pub.get("container_id")
                if not video:
                    video = self.cliente.fb_video_iniciar(pg, borda)
                    self.db.atualizar_publicacao(pub["id"], container_id=video)
                    self.cliente.fb_video_enviar(video, urls[0])
                self._marcar_fase(pub)
                return self._concluir(pub, self.cliente.fb_video_concluir(
                    pg, borda, video, legenda if formato == "reels" else None), conteudo)
            if formato == "stories":
                foto = pub.get("container_id")
                if not foto:
                    foto = self.cliente.fb_foto(pg, urls[0], publicada=False)[1]
                    self.db.atualizar_publicacao(pub["id"], container_id=foto)
                self._marcar_fase(pub)
                return self._concluir(pub, self.cliente.fb_story_foto(pg, foto), conteudo)
            self._marcar_fase(pub)
            post, _foto = self.cliente.fb_foto(pg, urls[0], legenda)
            return self._concluir(pub, post, conteudo)
        except ErroMeta as e:
            if e.tipo == "rede" and self._na_fase_final(pub):
                return self._incerto(pub, "resposta da publicação perdida no Facebook")
            raise
        except (TimeoutError, OSError):
            return self._incerto(pub, "resposta da publicação perdida no Facebook")

    def _marcar_fase(self, pub):
        self.db.gravar_estado(f"fase:{pub['id']}", "publicar")

    def _na_fase_final(self, pub):
        return self.db.ler_estado(f"fase:{pub['id']}") == "publicar"

    # ---- conciliação (evita duplicar quando a resposta se perde) ------------------------------
    def _conciliar(self, pub, conteudo):
        if pub["rede"] == "instagram":
            if not pub.get("container_id"):
                return None
            estado = self.cliente.ig_status(pub["container_id"])
            if estado == "PUBLISHED":
                return self._conciliar_ig(pub, conteudo, pub["container_id"], ja_publicado=True)
            return None  # não publicou: segue o fluxo normal com o MESMO container
        legenda = (conteudo["legenda_fb"] or "").strip()
        if conteudo["formato"] == "stories" or not legenda:
            self.db.atualizar_publicacao(pub["id"], status="revisao_humana",
                                         erro="Story sem legenda: confira na Página antes de repetir")
            self.db.auditar("publicador", "revisao_humana", pub["id"], {"rede": "facebook"})
            return False
        for post in self.cliente.fb_recentes(self.config.fb_page_id):
            if (post.get("message") or "").strip() == legenda:
                self.db.auditar("publicador", "conciliado", pub["id"], {"rede": "facebook", "post": post["id"]})
                return self._concluir(pub, post["id"], conteudo)
        self.db.apagar_estado(f"fase:{pub['id']}")
        return None

    def _conciliar_ig(self, pub, conteudo, container, ja_publicado):
        legenda = (conteudo["legenda_ig"] or "").strip()
        midia = None
        for item in self.cliente.ig_recentes(self.config.ig_user_id):
            if legenda and (item.get("caption") or "").strip() == legenda:
                midia = item["id"]
                break
        self.db.auditar("publicador", "conciliado", pub["id"], {"rede": "instagram", "container": container})
        return self._concluir(pub, midia or f"container:{container}", conteudo)


def proximas(armazenamento, desde, horas=24):
    ate = iso(de_iso(desde) + timedelta(hours=horas))
    return armazenamento.publicacoes("agendado_para>=? AND agendado_para<?", (desde, ate))
