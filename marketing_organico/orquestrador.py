"""Coordenação dos agentes: pesquisa -> estratégia -> copy -> brief -> mídia -> revisão -> fila -> publicação -> métricas."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from datetime import timedelta

from . import estrategia, metricas, midia, painel, redacao, revisao, tokens
from .armazenamento import Armazenamento, agora as _agora, de_iso, iso
from .meta_api import ClienteMeta, transporte_real
from .pesquisa import carregar_especies
from .publicacao import Publicador
from .simulador import GraphSimulada, TOKEN_IG_SIMULADO, TOKEN_SIMULADO, TOKEN_SUAT_SIMULADO

FRASE_ATIVACAO = "AUTORIZO A PUBLICACAO REAL DO PLANET-IA"
URL_SIMULADA = "https://midia.simulacao.invalid"


class Central:
    def __init__(self, config, transporte=None, relogio=_agora, rapido=False, especies=None):
        self.relogio, self.rapido = relogio, rapido
        if config.modo == "simulacao":
            if transporte is transporte_real:
                raise RuntimeError("modo simulação nunca usa a rede")
            self.simulador = transporte if transporte is not None else GraphSimulada()
            transporte = self.simulador
            config = replace(config, ig_user_id=getattr(transporte, "ig_id", config.ig_user_id),
                             fb_page_id=getattr(transporte, "page_id", config.fb_page_id),
                             page_token=getattr(transporte, "token", TOKEN_SIMULADO),
                             ig_token=(getattr(transporte, "suat", TOKEN_SUAT_SIMULADO) if config.ig_auth == "unificado"
                                       else getattr(transporte, "ig_token", TOKEN_IG_SIMULADO)),
                             app_id="simulacao", app_secret="simulacao", midia_base_url=URL_SIMULADA)
        else:
            self.simulador = None
            transporte = transporte or transporte_real
            config = replace(config, page_token=tokens.token_de_pagina(config),
                             ig_token=tokens.token_do_instagram(config))
        self.db = Armazenamento(config.dados / "fila.db", config.segredos(), relogio)
        if not config.ig_user_id:  # login do Instagram: o ID vem do /me na verificação
            config = replace(config, ig_user_id=self.db.ler_estado("ig_user_id") or "")
        self.config = config
        self.cliente = ClienteMeta(config, transporte)
        self.especies = {e.id: e for e in (especies if especies is not None else carregar_especies())}
        self.dir_midia = config.dados / "midia"

    # ---- produção -----------------------------------------------------------------------
    def url_midia(self, nome):
        return f"{self.config.midia_base_url}/{nome}"

    def _legendas_recentes(self, dia):
        limite = (dia - timedelta(days=self.config.dias_sem_repetir)).isoformat()
        return [c["legenda_ig"] for c in self.db.conteudos("data>=? AND status!='rejeitado'", (limite,))
                if c["legenda_ig"]]

    def planejar(self, dia):
        historico = self.db.conteudos()
        plano = estrategia.planejar_dia(dia, list(self.especies.values()), historico, self.db.metricas_recentes(),
                                        self.config.max_diario, self.config.dias_sem_repetir, self.config.grade)
        resumo = {"dia": dia.isoformat(), "planejados": len(plano), "aprovados": 0, "revisados": 0, "rejeitados": 0}
        for item in plano:
            especie, fatos = item["especie"], item["fatos"]
            conteudo = {"id": item["id"], "formato": item["formato"], "angulo": item["angulo"]}
            b = midia.brief(conteudo, especie, fatos)
            ig, fb, _tags = redacao.escrever(conteudo, especie, fatos, b.get("credito"))
            conteudo.update(brief=b, legenda_ig=ig, legenda_fb=fb)
            try:
                conteudo["midias"] = midia.produzir(conteudo, especie, self.dir_midia / item["data"], self.rapido)
            except Exception as e:  # mídia que não pôde ser produzida reprova o conteúdo, sem derrubar o dia
                conteudo["midias"] = []
                self.db.auditar("midia", "falha_producao", item["id"], {"erro": f"{type(e).__name__}: {e}"})
            licenca = especie.foto.licenca if especie and especie.tem_foto and b.get("credito") else None
            ok, nota, motivos = revisao.revisar(conteudo, fatos, self._legendas_recentes(dia), licenca)
            status = "revisado" if ok else "rejeitado"
            self.db.inserir_conteudo({
                **conteudo, "criado_em": iso(self.relogio()), "data": item["data"], "horario": item["horario"],
                "especie_id": especie.id if especie else None, "chave_unica": item["chave"],
                "fontes": [{"campo": f.campo, "fonte": f.fonte, "url": f.url} for f in fatos],
                "licencas": [{"licenca": especie.foto.licenca, "autor": especie.foto.autor, "origem": especie.foto.origem}]
                if licenca else [], "qualidade": nota, "status": status, "motivos": motivos,
                "hash_texto": revisao.hash_texto(ig)})
            self.db.auditar("revisor", status, item["id"], {"nota": nota, "motivos": motivos})
            resumo["revisados" if ok else "rejeitados"] += 1
            if ok and self._aprova_sozinho():
                self.aprovar(item["id"], "simulacao" if self.config.modo == "simulacao" else "automatico")
                resumo["aprovados"] += 1
        return resumo

    def _aprova_sozinho(self):
        if self.config.modo == "simulacao":
            return True
        ativacao = self.db.ler_estado("ativacao") or {}
        return (self.config.modo == "publicacao" and self.config.autoaprovar and ativacao.get("autoaprovar")
                and not ativacao.get("revogada"))

    def aprovar(self, conteudo_id, por):
        c = self.db.conteudo(conteudo_id)
        if not c or c["status"] not in {"revisado", "aprovado"}:
            raise ValueError("só conteúdos revisados (sem reprovação) podem ser aprovados")
        self.db.atualizar_conteudo(conteudo_id, status="aprovado", aprovado_por=por)
        self.db.auditar(por, "aprovado", conteudo_id)
        for rede in self.config.redes:  # Facebook só entra na fila se estiver autorizado e ativo
            chave = hashlib.sha256(f"{conteudo_id}|{rede}|{c['hash_texto']}".encode()).hexdigest()
            self.db.enfileirar(conteudo_id, rede, c["horario"], chave)

    def rejeitar(self, conteudo_id, por, motivo):
        c = self.db.conteudo(conteudo_id)
        if not c:
            raise ValueError("conteúdo inexistente")
        self.db.atualizar_conteudo(conteudo_id, status="rejeitado", motivos=(c.get("motivos") or []) + [motivo])
        for p in self.db.publicacoes("conteudo_id=? AND status IN ('pendente','repetir')", (conteudo_id,)):
            self.db.atualizar_publicacao(p["id"], status="cancelado")
        self.db.auditar(por, "rejeitado", conteudo_id, {"motivo": motivo})

    # ---- operação -------------------------------------------------------------------------
    def publicar(self):
        if self.cliente.ig_unificado and "facebook" in self.config.redes and not self.cliente.token:
            # Página pelo login unificado: token da Página obtido na hora e mantido só na memória.
            tokens.monitorar(self.cliente, self.db, self.relogio, self.config, "facebook")
        if not self.config.fb_page_id and self.db.ler_estado("fb_page_id"):
            self.config = replace(self.config, fb_page_id=str(self.db.ler_estado("fb_page_id")))
        return Publicador(self.config, self.db, self.cliente, self.url_midia, self.relogio).processar()

    def verificar(self):
        relatorio = tokens.verificar(self.cliente, self.config, self.db, self.relogio)
        if not self.config.ig_user_id and self.db.ler_estado("ig_user_id"):
            self.config = replace(self.config, ig_user_id=self.db.ler_estado("ig_user_id"))
        if not self.config.fb_page_id and self.db.ler_estado("fb_page_id"):
            self.config = replace(self.config, fb_page_id=str(self.db.ler_estado("fb_page_id")))
        return relatorio

    def monitorar_token(self, rede=None):
        return tokens.monitorar(self.cliente, self.db, self.relogio, self.config, rede)

    def renovar_token(self, rede="instagram"):
        return tokens.renovar(self.cliente, self.config, self.db, self.relogio, rede)

    def rotina_tokens(self):
        """Diária: renova o token do Instagram quando perto de vencer e monitora as redes ativas."""
        renovacao = tokens.renovar_se_preciso(self.cliente, self.config, self.db, self.relogio)
        estados, alertas = tokens.monitorar(self.cliente, self.db, self.relogio, self.config)
        return {"renovacao": renovacao, "estados": estados, "alertas": alertas}

    def iniciar_oauth(self, rede):
        return tokens.iniciar_oauth(self.config, self.db, rede, self.relogio)

    def concluir_oauth(self, rede, codigo, estado):
        resultado = tokens.concluir_oauth(self.cliente, self.config, self.db, rede, codigo, estado, self.relogio)
        cofre = tokens.Cofre(self.config.cofre).ler()
        self.config = replace(self.config, ig_token=cofre.get("ig_token", self.config.ig_token),
                              page_token=cofre.get("page_token", self.config.page_token))
        self.cliente = ClienteMeta(self.config, self.cliente.transporte)
        self.db.segredos = self.config.segredos()
        return resultado

    def guardar_token(self, rede, token):
        """Token gerado no painel do app (Instagram com login do Instagram) -> só no cofre 0600; confere em seguida."""
        if rede != "instagram" or not token or len(token) < 20:
            raise ValueError("token do Instagram inválido")
        if not self.config.cofre:
            raise PermissionError("defina PLANET_MKT_COFRE (arquivo 0600 fora do repositório)")
        tokens.Cofre(self.config.cofre).gravar(ig_token=token)
        self.config = replace(self.config, ig_token=token)
        self.cliente = ClienteMeta(self.config, self.cliente.transporte)
        self.db.segredos = self.config.segredos()
        self.db.apagar_estado("token:instagram")
        self.db.auditar("tokens", "guardado", "instagram")
        estado, alertas = self.monitorar_token("instagram")
        return {"gravado_no_cofre": True, "valido": not estado.get("invalido"), "usuario": estado.get("usuario"),
                "alertas": alertas}

    def relatorio(self):
        return metricas.relatorio(self.db)

    def coletar_metricas(self):
        return metricas.coletar(self.cliente, self.db, self.relogio)

    def gerar_painel(self, destino=None):
        return painel.gerar(self.db, self.config, destino or self.config.dados / "painel.html")

    # ---- autorização do proprietário -------------------------------------------------------
    def ativar(self, por, frase, terminal_interativo, autoaprovar=False):
        """Libera a publicação real. Só no terminal do proprietário, com a frase exata e verificação recente."""
        if self.config.modo != "publicacao":
            raise PermissionError("defina PLANET_MKT_MODO=publicacao antes de ativar")
        if not terminal_interativo:
            raise PermissionError("a ativação só pode ser feita pelo proprietário em terminal interativo")
        if frase.strip() != FRASE_ATIVACAO:
            raise PermissionError("frase de autorização incorreta")
        if not por.strip():
            raise PermissionError("informe quem autoriza")
        verificacao = self.db.ler_estado("verificacao") or {}
        if not verificacao.get("ok") or self.relogio() - de_iso(verificacao["quando"]) > timedelta(hours=24):
            raise PermissionError("rode `verificar` com sucesso nas últimas 24 h antes de ativar")
        self.db.gravar_estado("ativacao", {"por": por.strip(), "quando": iso(self.relogio()),
                                           "autoaprovar": bool(autoaprovar), "revogada": False})
        self.db.auditar(por.strip(), "ativacao_publicacao_real", "", {"autoaprovar": bool(autoaprovar)})

    def desativar(self, por):
        atual = self.db.ler_estado("ativacao") or {}
        self.db.gravar_estado("ativacao", {**atual, "revogada": True, "revogada_por": por,
                                           "revogada_em": iso(self.relogio())})
        self.db.auditar(por, "desativacao_publicacao_real")
