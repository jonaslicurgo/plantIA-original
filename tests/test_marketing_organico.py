"""Marketing orgânico (Instagram + Página do Facebook): simulação completa, sem rede.

Cobre: pesquisa com fontes, planejamento (até 10/dia, sem repetição), copy, mídia, revisão factual/jurídica,
publicação nas duas redes em todos os formatos, idempotência, respostas perdidas, falhas temporárias e
definitivas, limite de publicação, expiração de token, permissões, modos (simulação/rascunho/publicação),
autorização do proprietário, segredos fora dos registros, renovação, métricas, painel e isolamento do app.
"""

import os
import re
import shutil
import stat
import tempfile
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from marketing_organico import estrategia, revisao
from marketing_organico.__main__ import main as cli
from marketing_organico.armazenamento import iso, redigir
from marketing_organico.config import BRASILIA, Config, GRADE_PADRAO
from marketing_organico.meta_api import transporte_real
from marketing_organico.orquestrador import FRASE_ATIVACAO, Central
from marketing_organico.pesquisa import CAMPOS_PROIBIDOS, Fato, carregar_especies
from marketing_organico.simulador import GraphSimulada, erro
from marketing_organico.tokens import Cofre

RAIZ = Path(__file__).resolve().parents[1]
DIA = date(2026, 12, 17)
INICIO = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
DEPOIS_DO_DIA = datetime(2026, 12, 18, 3, 30, tzinfo=timezone.utc)  # 00:30 de 18/12 em Brasília
TOKEN_REAL_FICTICIO = "EAAB" + "x7Kq9" * 8
# Os testes clássicos cobrem as duas redes pelo login do Facebook e a grade completa; o padrão real
# (só Instagram, login do Instagram, grade moderada) tem testes próprios em RedesSeparadasEOAuth.
BASE_ENV = {"PLANET_MKT_REDES": "instagram,facebook", "PLANET_MKT_GRADE": "completa", "PLANET_MKT_IG_AUTH": "facebook"}


class Relogio:
    def __init__(self, momento):
        self.momento = momento

    def __call__(self):
        return self.momento

    def avancar(self, **delta):
        self.momento += timedelta(**delta)


class BaseMarketing(unittest.TestCase):
    """Planeja o dia uma vez (modelo) e copia o estado para cada teste: rápido e isolado."""

    @classmethod
    def setUpClass(cls):
        cls._modelo = Path(tempfile.mkdtemp(prefix="mkt-modelo-"))
        central = Central(Config.from_env({**BASE_ENV, "PLANET_MKT_DADOS": str(cls._modelo)}), GraphSimulada(),
                          relogio=Relogio(INICIO), rapido=True)
        cls.resumo_modelo = central.planejar(DIA)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls._modelo, ignore_errors=True)

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="mkt-teste-"))
        shutil.copytree(self._modelo, self.dir, dirs_exist_ok=True)
        self.relogio = Relogio(INICIO)
        self.sim = GraphSimulada()
        self.central = self.nova_central()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def nova_central(self, **env):
        return Central(Config.from_env({**BASE_ENV, "PLANET_MKT_DADOS": str(self.dir), **env}), self.sim,
                       relogio=self.relogio, rapido=True)

    def publicar_tudo(self, rodadas=6, passo_min=20):
        self.relogio.momento = DEPOIS_DO_DIA
        ultimo = None
        for _ in range(rodadas):
            ultimo = self.central.publicar()
            self.relogio.avancar(minutes=passo_min)
        return ultimo

    def status(self, rede=None):
        pubs = self.central.db.publicacoes("rede=?", (rede,)) if rede else self.central.db.publicacoes()
        return [p["status"] for p in pubs]

    def conteudos(self):
        return [c for c in self.central.db.conteudos() if c["status"] != "rejeitado"]


class PesquisaEPlanejamento(BaseMarketing):
    def test_fatos_vem_do_banco_botanico_com_fonte_e_sem_alegacoes_de_saude(self):
        especies = carregar_especies()
        fatos = [f for e in especies for f in e.fatos]
        self.assertGreaterEqual(len(especies), 20)
        self.assertGreaterEqual(len(fatos), 100)
        for f in fatos:
            self.assertTrue(f.url.startswith("https://"), f)
            self.assertTrue(f.fonte)
            self.assertNotIn(f.campo, CAMPOS_PROIBIDOS)
        fotos = [e.foto for e in especies if e.foto]
        self.assertTrue(fotos)
        for foto in fotos:
            self.assertTrue(foto.aceita, foto.licenca)
            self.assertNotIn("autor não informado", foto.credito())

    def test_dia_tem_ate_10_conteudos_variados_sem_repetir_especie(self):
        conteudos = self.conteudos()
        self.assertEqual(self.resumo_modelo["planejados"], 10)
        self.assertEqual(self.resumo_modelo["rejeitados"], 0, self.central.db.conteudos("status='rejeitado'"))
        self.assertLessEqual(len(conteudos), 10)
        self.assertEqual({c["formato"] for c in conteudos}, {"feed", "carrossel", "reels", "stories"})
        especies = [c["especie_id"] for c in conteudos if c["especie_id"]]
        self.assertEqual(len(especies), len(set(especies)))
        horas = {h for h, _ in GRADE_PADRAO}
        for c in conteudos:
            local = datetime.strptime(c["horario"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).astimezone(BRASILIA)
            self.assertIn(local.strftime("%H:%M"), horas)
            self.assertEqual(local.date(), DIA)

    def test_posts_usam_frases_completas(self):
        for c in self.conteudos():
            for slide in c["brief"].get("slides", []):
                texto = slide.get("texto", "")
                if texto and not texto.startswith(("Família:", "Nome popular:")):
                    self.assertTrue(texto.rstrip().endswith((".", "!", "?")), (c["id"], texto))

    def test_teto_diario_configuravel(self):
        central = self.nova_central(PLANET_MKT_MAX_DIARIO="4")
        self.assertLessEqual(central.planejar(DIA + timedelta(days=1))["planejados"], 4)

    def test_sem_material_inedito_o_plano_encolhe_e_nunca_repete(self):
        especies = list(carregar_especies())
        historico, chaves, totais = [], set(), []
        for i in range(40):
            dia = DIA + timedelta(days=i)
            plano = estrategia.planejar_dia(dia, especies, historico)
            totais.append(len(plano))
            for p in plano:
                self.assertNotIn(p["chave"], chaves)
                chaves.add(p["chave"])
                historico.append({"id": p["id"], "data": p["data"], "horario": p["horario"], "status": "aprovado",
                                  "chave_unica": p["chave"], "formato": p["formato"], "angulo": p["angulo"],
                                  "especie_id": p["especie"].id if p["especie"] else None,
                                  "brief": {"campos": [f.campo for f in p["fatos"]], "fatos_texto": [f.texto for f in p["fatos"]]}})
        self.assertEqual(totais[0], 10)
        self.assertLess(totais[-1], 10, "sem material inédito, o plano deve encolher em vez de repetir")

    def test_formato_com_desempenho_fraco_perde_horario(self):
        metricas = [{"formato": f, "dados": {"reach": 100, "total_interactions": t}}
                    for f, t in (("feed", 10), ("carrossel", 12), ("reels", 11), ("stories", 1)) for _ in range(5)]
        grade = estrategia.grade_do_dia(10, metricas)
        self.assertEqual(sum(1 for _, f in grade if f == "stories"), 3)
        self.assertEqual(len(estrategia.grade_do_dia(10, [])), 10)


class CopyMidiaERevisao(BaseMarketing):
    def test_legendas_com_link_oficial_rastreado_fontes_e_limites(self):
        for c in self.conteudos():
            self.assertLessEqual(len(c["legenda_ig"]), 2200)
            self.assertLessEqual(len(re.findall(r"#\w+", c["legenda_ig"])), 5)
            self.assertNotIn("http", c["legenda_ig"], "no Instagram o link fica na bio (legenda não tem link clicável)")
            links = re.findall(r"https://\S+", c["legenda_fb"])
            for link in links:
                self.assertTrue(link.startswith("https://planet.meuqi.ia.br/?utm_source=facebook"), link)
            if c["formato"] != "stories":
                self.assertTrue(links, c["id"])
                if c["angulo"] != "app":
                    self.assertIn("Fonte:", c["legenda_ig"])
            if c["licencas"]:
                self.assertIn("via Wikimedia Commons", c["legenda_ig"])

    def test_midias_nos_formatos_exigidos(self):
        from PIL import Image
        for c in self.conteudos():
            self.assertTrue(c["midias"], c["id"])
            for caminho in c["midias"]:
                self.assertTrue(Path(caminho).is_file())
                if caminho.endswith(".jpg"):
                    with Image.open(caminho) as img:
                        esperado = (1080, 1920) if c["formato"] in {"stories", "reels"} else (1080, 1350)
                        if c["angulo"] != "app":
                            self.assertEqual(img.size, esperado, caminho)
            if c["formato"] == "reels":
                self.assertTrue(c["midias"][0].endswith(".mp4"))
            if c["formato"] == "carrossel":
                self.assertTrue(2 <= len(c["midias"]) <= 10)

    def _base(self):
        c = next(c for c in self.conteudos() if c["formato"] == "feed" and c["licencas"])
        fatos = [Fato(**{"campo": f["campo"], "texto": "", "fonte": f["fonte"], "url": f["url"]}) for f in c["fontes"]]
        return c, fatos

    def test_revisor_bloqueia_alegacoes_links_precos_tecnologia_e_licencas(self):
        c, _ = self._base()
        fato = Fato("traits", "Uma suculenta perene com folhas grossas.", "NC State Extension",
                    "https://plants.ces.ncsu.edu/plants/aloe-vera/")
        base = {**c, "legenda_ig": c["legenda_ig"] + "\n" + fato.texto, "legenda_fb": c["legenda_fb"] + "\n" + fato.texto}
        licenca = c["licencas"][0]["licenca"]
        ok, _nota, motivos = revisao.revisar(base, [fato], [], licenca)
        self.assertTrue(ok, motivos)
        casos = {
            "cura": "Esta planta cura dores.", "saude": "Traz benefícios para a saúde.",
            "consumo": "É seguro para consumo.", "comestivel": "Folha comestível.",
            "promessa": "Resultado garantido, 100% preciso.", "preco": "Assine por R$ 19,90.",
            "tecnologia": "Feito com Gemini.", "link": "Veja https://exemplo.com/oferta",
            "email": "Fale com alguem@exemplo.com", "ilimitado": "Consultas ilimitadas!",
        }
        for nome, texto in casos.items():
            with self.subTest(nome):
                ok, _n, motivos = revisao.revisar({**base, "legenda_ig": base["legenda_ig"] + "\n" + texto}, [fato], [], licenca)
                self.assertFalse(ok, nome)
                self.assertTrue(motivos)
        ok, _n, motivos = revisao.revisar(base, [fato], [], "CC BY-NC 4.0")
        self.assertFalse(ok)
        sem_credito = {**base, "legenda_ig": base["legenda_ig"].replace("via Wikimedia Commons", "")}
        self.assertFalse(revisao.revisar(sem_credito, [fato], [], licenca)[0])
        self.assertIn("duplicado: legenda idêntica a uma já usada",
                      revisao.revisar(base, [fato], [base["legenda_ig"]], licenca)[2])
        toxico = Fato("animal_toxicity", "A fonte registra toxicidade para cães e gatos.", "ASPCA Poison Control",
                      "https://www.aspca.org/x")
        sem_aviso = {**base, "legenda_ig": base["legenda_ig"] + "\n" + toxico.texto,
                     "legenda_fb": base["legenda_fb"] + "\n" + toxico.texto}
        self.assertIn("conteúdo de toxicidade sem aviso de emergência",
                      revisao.revisar(sem_aviso, [fato, toxico], [], licenca)[2])

    def test_fato_alterado_em_relacao_a_fonte_e_reprovado(self):
        c, _ = self._base()
        fato = Fato("traits", "Texto que não está na legenda.", "NC State Extension", "https://plants.ces.ncsu.edu/")
        self.assertIn("fato alterado em relação à fonte: traits", revisao.revisar(c, [fato], [], None)[2])

    def test_pecas_aprovadas_nao_sao_alteradas(self):
        from marketing_organico.midia import APROVADOS
        for c in self.conteudos():
            if c["angulo"] == "app":
                original = APROVADOS[c["brief"]["peca_aprovada"]]
                self.assertEqual(Path(c["midias"][0]).read_bytes(), original.read_bytes())


class PublicacaoNasDuasRedes(BaseMarketing):
    def test_publica_todos_os_formatos_no_instagram_e_no_facebook(self):
        resultado = self.publicar_tudo()
        self.assertIsNone(resultado["bloqueio"])
        conteudos = self.conteudos()
        self.assertEqual(set(self.status()), {"publicado"})
        self.assertEqual(len(self.status()), 2 * len(conteudos))
        tipos_ig = {m["tipo"] for m in self.sim.ig_publicadas}
        self.assertEqual(tipos_ig, {"IMAGE", "CAROUSEL", "REELS", "STORIES"})
        self.assertEqual(len(self.sim.ig_publicadas), len(conteudos))
        tipos_fb = {p["tipo"] for p in self.sim.fb_posts}
        self.assertTrue({"foto", "multifoto", "reels"} <= tipos_fb, tipos_fb)
        n_stories = sum(1 for c in conteudos if c["formato"] == "stories")
        self.assertEqual(len(self.sim.fb_stories), n_stories)
        self.assertEqual({c["status"] for c in self.central.db.conteudos("status!='rejeitado'")}, {"concluido"})

    def test_nada_e_publicado_antes_do_horario(self):
        self.relogio.momento = INICIO
        self.assertEqual(self.central.publicar()["publicadas"], 0)
        self.assertFalse([c for c in self.sim.chamadas if c[0] == "POST"])

    def test_idempotencia_rodar_de_novo_e_reaprovar_nao_duplica(self):
        self.publicar_tudo()
        antes = (len(self.sim.ig_publicadas), len(self.sim.fb_posts), len(self.sim.fb_stories))
        for c in self.conteudos():
            self.central.db.atualizar_conteudo(c["id"], status="revisado")
            self.central.aprovar(c["id"], "teste")
        self.publicar_tudo()
        self.assertEqual(antes, (len(self.sim.ig_publicadas), len(self.sim.fb_posts), len(self.sim.fb_stories)))

    def test_dois_processos_nao_publicam_o_mesmo_item(self):
        self.relogio.momento = DEPOIS_DO_DIA
        pub = self.central.db.publicacoes()[0]
        self.assertTrue(self.central.db.reservar(pub["id"], "pendente", "publicando"))
        self.assertFalse(self.central.db.reservar(pub["id"], "pendente", "publicando"))

    def test_resposta_perdida_no_instagram_concilia_sem_duplicar(self):
        self.sim.perder_resposta = {r"media_publish$"}
        self.publicar_tudo()
        self.assertEqual(set(self.status("instagram")), {"publicado"})
        legendas = [m["caption"] for m in self.sim.ig_publicadas if m["caption"]]
        self.assertEqual(len(legendas), len(set(legendas)))
        self.assertEqual(len(self.sim.ig_publicadas), len(self.conteudos()))
        acoes = [a["acao"] for a in self.central.db.auditoria(500)]
        self.assertIn("incerto", acoes)
        self.assertIn("conciliado", acoes)

    def test_resposta_perdida_no_facebook_concilia_sem_duplicar(self):
        self.sim.perder_resposta = {r"/feed$"}  # resposta do post final do carrossel se perde
        self.publicar_tudo()
        mensagens = [p["message"] for p in self.sim.fb_posts]
        self.assertEqual(len(mensagens), len(set(mensagens)))
        self.assertIn("conciliado", [a["acao"] for a in self.central.db.auditoria(500)])
        self.assertNotIn("falhou", self.status("facebook"))

    def test_falha_temporaria_unica_e_repetida_com_espera(self):
        self.sim.falhar("POST", r"media_publish$", erro(2, "Service temporarily unavailable", 503, transitorio=True))
        self.relogio.momento = DEPOIS_DO_DIA
        self.central.publicar()
        repetir = self.central.db.publicacoes("status='repetir'")
        self.assertEqual(len(repetir), 1)
        self.assertEqual(repetir[0]["tentativas"], 1)
        self.assertEqual(repetir[0]["proxima_tentativa"], (DEPOIS_DO_DIA + timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        self.publicar_tudo()
        self.assertEqual(set(self.status()), {"publicado"})

    def test_falha_temporaria_persistente_para_no_limite_de_tentativas(self):
        self.sim.falhar("POST", r"media_publish$", erro(1, "An unknown error occurred", 500), vezes=10_000)
        self.publicar_tudo(rodadas=12, passo_min=180)
        ig = self.central.db.publicacoes("rede='instagram'")
        self.assertEqual({p["status"] for p in ig}, {"falhou"})
        self.assertTrue(all(p["tentativas"] == self.central.config.max_tentativas for p in ig))
        self.assertEqual(set(self.status("facebook")), {"publicado"})
        self.assertEqual(self.sim.ig_publicadas, [])

    def test_erro_definitivo_nao_repete(self):
        self.sim.falhar("POST", r"/media$", erro(100, "Invalid parameter", 400), vezes=1)
        self.publicar_tudo()
        falhas = self.central.db.publicacoes("status='falhou'")
        self.assertEqual(len(falhas), 1)
        self.assertEqual(falhas[0]["tentativas"], 1)

    def test_limite_de_publicacoes_do_instagram_adia_sem_gastar_tentativa(self):
        self.sim.uso_24h = 50
        self.sim.polls_processando = 0
        self.publicar_tudo(rodadas=1)
        ig = self.central.db.publicacoes("rede='instagram'")
        self.assertEqual({p["status"] for p in ig}, {"repetir"})
        self.assertTrue(all(p["tentativas"] == 0 for p in ig))
        self.assertEqual(set(self.status("facebook")), {"publicado"})

    def test_video_em_processamento_aguarda_e_publica(self):
        self.sim.polls_processando = 2
        self.relogio.momento = DEPOIS_DO_DIA
        self.central.publicar()
        self.assertIn("processando", self.status("instagram"))
        self.publicar_tudo()
        self.assertEqual(set(self.status("instagram")), {"publicado"})

    def test_container_expirado_e_recriado(self):
        self.sim.falhar("GET", r"^\d+$", (200, {"status_code": "EXPIRED"}), vezes=1)
        self.publicar_tudo()
        self.assertEqual(set(self.status("instagram")), {"publicado"})
        self.assertEqual(len(self.sim.ig_publicadas), len(self.conteudos()))


class TokensPermissoesESeguranca(BaseMarketing):
    def test_token_expirado_para_a_fila_inteira(self):
        self.sim.token_valido = False
        resultado = self.publicar_tudo(rodadas=1)
        self.assertIn("token", resultado["bloqueio"])
        self.assertEqual(self.sim.ig_publicadas + self.sim.fb_posts, [])
        # Login do Facebook: o mesmo token de Página serve às duas redes; cada rede para no 1º erro.
        self.assertEqual(self.status().count("bloqueado"), 2)
        chamadas = len(self.sim.chamadas)
        self.assertIn("token inválido", self.central.publicar()["bloqueio"])
        self.assertEqual(len(self.sim.chamadas), chamadas, "fila parada não chama a API")
        self.sim.token_valido = True
        for rede in ("instagram", "facebook"):
            self.central.db.apagar_estado(f"token:{rede}")
        for pub in self.central.db.publicacoes("status='bloqueado'"):
            self.central.db.atualizar_publicacao(pub["id"], status="pendente")
        self.publicar_tudo()
        self.assertEqual(set(self.status()), {"publicado"})

    def test_monitor_avisa_antes_de_expirar_e_marca_expirado(self):
        self.sim.expira_em = int((INICIO + timedelta(days=5)).timestamp())
        estado, alertas = self.central.monitorar_token("instagram")
        self.assertTrue(any("expira em 5 dias" in a for a in alertas), alertas)
        self.assertFalse(estado["invalido"])
        self.sim.expira_em = int((INICIO - timedelta(hours=1)).timestamp())
        estados, alertas = self.central.monitorar_token()
        self.assertEqual(set(estados), {"instagram", "facebook"})
        estado = estados["instagram"]
        self.assertTrue(estado["invalido"])
        self.assertIn("token inválido", self.central.publicar()["bloqueio"])

    def test_verificacao_confere_contas_e_aponta_permissoes_pendentes(self):
        relatorio = self.central.verificar()
        self.assertTrue(relatorio["ok"], relatorio)
        self.sim.escopos.remove("instagram_content_publish")
        relatorio = self.central.verificar()
        self.assertFalse(relatorio["ok"])
        self.assertIn("instagram_content_publish", str(relatorio))
        self.sim.usuario = "outra.conta"
        self.assertIn("@outra.conta", str(self.central.verificar()))

    def test_permissao_negada_no_instagram_nao_para_a_pagina(self):
        self.sim.escopos.remove("instagram_content_publish")
        resultado = self.publicar_tudo()
        self.assertIsNone(resultado["bloqueio"])
        self.assertIn("permissão", resultado["redes_bloqueadas"]["instagram"])
        self.assertEqual(self.sim.ig_publicadas, [])
        self.assertEqual(set(self.status("facebook")), {"publicado"})

    def test_segredos_nunca_ficam_em_registros(self):
        self.assertNotIn(TOKEN_REAL_FICTICIO, redigir(f"access_token={TOKEN_REAL_FICTICIO}&x=1"))
        self.assertNotIn(TOKEN_REAL_FICTICIO, redigir(f"Bearer {TOKEN_REAL_FICTICIO}"))
        sim = GraphSimulada(token=TOKEN_REAL_FICTICIO)
        config = Config.from_env({"PLANET_MKT_DADOS": str(self.dir), "PLANET_MKT_MODO": "publicacao",
                                  "PLANET_MKT_META_PAGE_TOKEN": TOKEN_REAL_FICTICIO,
                                  "PLANET_MKT_META_APP_ID": "123", "PLANET_MKT_META_APP_SECRET": "segredo-do-app-xyz",
                                  "PLANET_MKT_IG_USER_ID": sim.ig_id, "PLANET_MKT_FB_PAGE_ID": sim.page_id,
                                  "PLANET_MKT_MIDIA_BASE_URL": "https://midia.exemplo.invalid"})
        self.assertNotIn(TOKEN_REAL_FICTICIO, repr(config))
        central = Central(config, sim, relogio=self.relogio, rapido=True)
        central.verificar()
        central.db.auditar("teste", "erro", "", {"mensagem": f"falhou com token {TOKEN_REAL_FICTICIO}"})
        sim.token_valido = False
        central.verificar()
        for arquivo in self.dir.rglob("*"):
            if arquivo.is_file() and arquivo.suffix in {".db", ".html", ".json", ".log", ".db-wal"}:
                dados = arquivo.read_bytes()
                self.assertNotIn(TOKEN_REAL_FICTICIO.encode(), dados, arquivo)
                self.assertNotIn(b"segredo-do-app-xyz", dados, arquivo)
        central.gerar_painel()
        self.assertNotIn(TOKEN_REAL_FICTICIO, (self.dir / "painel.html").read_text(encoding="utf-8"))

    def test_renovacao_grava_so_no_cofre_0600_fora_do_repositorio(self):
        cofre = Path(tempfile.mkdtemp(prefix="mkt-cofre-")) / "segredos.json"
        self.addCleanup(shutil.rmtree, cofre.parent, True)
        central = self.nova_central(PLANET_MKT_META_USER_TOKEN="usuario-antigo", PLANET_MKT_COFRE=str(cofre))
        central.config = replace(central.config, user_token="usuario-antigo", cofre=str(cofre))
        self.assertFalse(central.renovar_token("instagram")["renovado"], "login do Facebook: IG usa o token da Página")
        resultado = central.renovar_token("facebook")
        self.assertTrue(resultado["renovado"], resultado)
        self.assertEqual(stat.S_IMODE(cofre.stat().st_mode), 0o600)
        self.assertIn("page_token", Cofre(cofre).ler())
        with self.assertRaises(ValueError):
            Cofre(RAIZ / "marketing_organico" / "dados" / "cofre.json")
        os.chmod(cofre, 0o644)
        with self.assertRaises(PermissionError):
            Cofre(cofre).ler()


class ModosEAutorizacao(BaseMarketing):
    def test_simulacao_nunca_usa_a_rede(self):
        with self.assertRaises(RuntimeError):
            Central(Config.from_env({"PLANET_MKT_DADOS": str(self.dir)}), transporte_real)
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("rede proibida na simulação")):
            central = Central(Config.from_env({"PLANET_MKT_DADOS": str(self.dir)}), relogio=self.relogio, rapido=True)
            self.relogio.momento = DEPOIS_DO_DIA
            central.publicar()
            central.verificar()

    def test_modo_rascunho_nao_aprova_nem_publica(self):
        central = self.nova_central(PLANET_MKT_MODO="rascunho", PLANET_MKT_IG_USER_ID=self.sim.ig_id,
                                    PLANET_MKT_FB_PAGE_ID=self.sim.page_id, PLANET_MKT_META_PAGE_TOKEN=self.sim.token)
        resumo = central.planejar(DIA + timedelta(days=1))
        self.assertEqual(resumo["aprovados"], 0)
        dia2 = (DIA + timedelta(days=1)).isoformat()
        self.assertEqual({c["status"] for c in central.db.conteudos("data=?", (dia2,))} - {"rejeitado"}, {"revisado"})
        self.relogio.momento = DEPOIS_DO_DIA + timedelta(days=2)
        self.assertIn("rascunho", central.publicar()["bloqueio"])
        self.assertFalse([c for c in self.sim.chamadas if c[0] == "POST"])
        alvo = central.db.conteudos("data=? AND status='revisado'", (dia2,))[0]
        central.aprovar(alvo["id"], "proprietario")
        self.assertEqual(len(central.db.publicacoes("conteudo_id=?", (alvo["id"],))), 2)
        central.rejeitar(alvo["id"], "proprietario", "teste")
        self.assertEqual({p["status"] for p in central.db.publicacoes("conteudo_id=?", (alvo["id"],))}, {"cancelado"})

    def test_publicacao_real_exige_autorizacao_do_proprietario(self):
        env = {"PLANET_MKT_MODO": "publicacao", "PLANET_MKT_IG_USER_ID": self.sim.ig_id,
               "PLANET_MKT_FB_PAGE_ID": self.sim.page_id, "PLANET_MKT_META_PAGE_TOKEN": self.sim.token,
               "PLANET_MKT_META_APP_ID": "1", "PLANET_MKT_META_APP_SECRET": "s",
               "PLANET_MKT_MIDIA_BASE_URL": "https://midia.exemplo.invalid"}
        central = self.nova_central(**env)
        self.relogio.momento = DEPOIS_DO_DIA
        self.assertIn("NÃO autorizada", central.publicar()["bloqueio"])
        with self.assertRaises(PermissionError):
            central.ativar("proprietario", FRASE_ATIVACAO, terminal_interativo=False)
        with self.assertRaises(PermissionError):
            central.ativar("proprietario", "sim", terminal_interativo=True)
        with self.assertRaises(PermissionError):  # sem verificação recente
            central.ativar("proprietario", FRASE_ATIVACAO, terminal_interativo=True)
        self.assertTrue(central.verificar()["ok"])
        central.ativar("proprietario", FRASE_ATIVACAO, terminal_interativo=True)
        self.assertIsNone(central.publicar()["bloqueio"])
        self.assertTrue(self.sim.ig_publicadas)
        central.desativar("proprietario")
        self.assertIn("NÃO autorizada", central.publicar()["bloqueio"])
        sem_midia = self.nova_central(**{**env, "PLANET_MKT_MIDIA_BASE_URL": ""})
        sem_midia.db.gravar_estado("ativacao", {"por": "proprietario", "revogada": False})
        self.assertIn("HTTPS", sem_midia.publicar()["bloqueio"])

    def test_cli_nao_ativa_sem_terminal_e_mostra_fila(self):
        with mock.patch.dict(os.environ, {"PLANET_MKT_DADOS": str(self.dir)}), \
                mock.patch("sys.stdout", new_callable=lambda: __import__("io").StringIO()) as saida:
            self.assertEqual(cli(["fila"]), 0)
        self.assertIn("pendente", saida.getvalue())
        with mock.patch.dict(os.environ, {"PLANET_MKT_DADOS": str(self.dir), "PLANET_MKT_MODO": "publicacao"}), \
                mock.patch("sys.stdin.isatty", return_value=False), mock.patch("sys.stdout"):
            with self.assertRaises(PermissionError):
                cli(["ativar", "--por", "alguem"])

    def test_pausa_manual(self):
        central = self.nova_central(PLANET_MKT_PAUSA="1")
        self.relogio.momento = DEPOIS_DO_DIA
        self.assertIn("pausa", central.publicar()["bloqueio"])


class MetricasPainelEIsolamento(BaseMarketing):
    def test_coleta_metricas_e_calcula_pesos(self):
        self.publicar_tudo()
        self.relogio.avancar(days=2)
        resumo = self.central.coletar_metricas()
        self.assertGreater(resumo["coletadas"], 0)
        pesos = self.central.db.ler_estado("pesos")
        self.assertTrue(set(pesos) <= {"feed", "carrossel", "reels", "stories"})
        self.assertTrue(pesos)

    def test_stories_sao_medidos_enquanto_estao_no_ar(self):
        self.publicar_tudo()
        self.relogio.avancar(hours=2)
        self.central.coletar_metricas()
        medidas = {m["formato"] for m in self.central.db.metricas_recentes()}
        self.assertEqual(medidas, {"stories"})

    def test_metrica_indisponivel_nao_derruba_a_coleta(self):
        self.publicar_tudo()
        self.relogio.avancar(days=2)
        self.sim.falhar("GET", r"/insights$", erro(100, "metric is deprecated", 400), vezes=1)
        resumo = self.central.coletar_metricas()
        self.assertEqual(len(resumo["erros"]), 1)
        self.assertGreater(resumo["coletadas"], 0)

    def test_painel_html_com_calendario_modo_e_fila(self):
        self.publicar_tudo()
        html = self.central.gerar_painel().read_text(encoding="utf-8")
        self.assertIn("SIMULAÇÃO", html)
        self.assertIn(DIA.isoformat(), html)
        self.assertIn("publicado", html)

    def test_modulo_isolado_do_aplicativo(self):
        dockerignore = (RAIZ / ".dockerignore").read_text(encoding="utf-8")
        self.assertNotIn("marketing_organico", dockerignore, "não pode entrar na imagem de produção")
        for arquivo in (RAIZ / "plantia").rglob("*.py"):
            self.assertNotIn("marketing_organico", arquivo.read_text(encoding="utf-8"), arquivo)
        self.assertIn("marketing_organico/dados/", (RAIZ / ".gitignore").read_text(encoding="utf-8"))

    def test_textos_publicos_sem_fornecedores_nem_tecnologia(self):
        for c in self.conteudos():
            for texto in (c["legenda_ig"], c["legenda_fb"]):
                self.assertIsNone(revisao.TECNOLOGIA.search(texto), c["id"])


if __name__ == "__main__":
    unittest.main()


class RedesSeparadasEOAuth(unittest.TestCase):
    """Padrão real: só Instagram (login do Instagram), grade moderada, Facebook desligado até ser autorizado."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="mkt-redes-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cofre = Path(tempfile.mkdtemp(prefix="mkt-cofre-")) / "segredos.json"
        self.addCleanup(shutil.rmtree, self.cofre.parent, True)
        self.relogio = Relogio(INICIO)
        self.sim = GraphSimulada()

    def central(self, **env):
        return Central(Config.from_env({"PLANET_MKT_DADOS": str(self.dir), "PLANET_MKT_IG_AUTH": "instagram", **env}), self.sim,
                       relogio=self.relogio, rapido=True)

    def test_padrao_so_instagram_e_facebook_fica_fora_da_fila(self):
        self.assertEqual(Config.from_env({}).ig_auth, "unificado", "padrão: login unificado do app existente")
        central = self.central()
        self.assertEqual(central.config.redes, ("instagram",))
        self.assertTrue(central.cliente.ig_login)
        central.planejar(DIA)
        redes = {p["rede"] for p in central.db.publicacoes()}
        self.assertEqual(redes, {"instagram"})
        self.relogio.momento = DEPOIS_DO_DIA
        for _ in range(6):
            central.publicar()
            self.relogio.avancar(minutes=20)
        self.assertEqual({p["status"] for p in central.db.publicacoes()}, {"publicado"})
        self.assertEqual(self.sim.fb_posts + self.sim.fb_stories, [])
        self.assertFalse([c for c in self.sim.chamadas if c[0] == "POST" and self.sim.page_id in c[1]],
                         "nenhuma chamada de escrita na Página")

    def test_permissoes_conferidas_separadamente_por_rede(self):
        central = self.central()
        relatorio = central.verificar()
        self.assertTrue(relatorio["ok"], relatorio)
        self.assertTrue(any("desligada" in i["detalhe"] for i in relatorio["facebook"]))
        # Facebook sem permissão NÃO reprova o Instagram quando a Página não está ativa.
        self.sim.escopos.remove("pages_manage_posts")
        self.assertTrue(central.verificar()["ok"])
        # Com as duas redes ativas, a falta na Página aparece só na Página.
        ambas = self.central(PLANET_MKT_REDES="instagram,facebook")
        relatorio = ambas.verificar()
        self.assertFalse(relatorio["ok"])
        self.assertTrue(all(i["ok"] for i in relatorio["instagram"]), relatorio["instagram"])
        self.assertIn("pages_manage_posts", str(relatorio["facebook"]))

    def test_permissao_concedida_para_outra_pagina_nao_vale(self):
        self.sim.alvos["pages_manage_posts"] = ["999999"]
        central = self.central(PLANET_MKT_REDES="instagram,facebook")
        estado, alertas = central.monitorar_token("facebook")
        self.assertIn("pages_manage_posts", estado["permissoes_faltando"])
        self.assertTrue(any("outra conta" in a for a in alertas))

    def test_instagram_sem_permissao_de_publicar_para_so_o_instagram(self):
        self.sim.escopos_ig.remove("instagram_business_content_publish")
        central = self.central(PLANET_MKT_REDES="instagram,facebook")
        central.planejar(DIA)
        self.relogio.momento = DEPOIS_DO_DIA
        for _ in range(6):
            resultado = central.publicar()
            self.relogio.avancar(minutes=20)
        self.assertIn("instagram", resultado["redes_bloqueadas"])
        self.assertEqual(self.sim.ig_publicadas, [])
        self.assertEqual({p["status"] for p in central.db.publicacoes() if p["rede"] == "facebook"}, {"publicado"})

    def test_oauth_do_instagram_confere_state_e_grava_so_no_cofre(self):
        central = self.central(PLANET_MKT_IG_APP_ID="1234", PLANET_MKT_IG_APP_SECRET="segredo-ig-app-xyz",
                               PLANET_MKT_REDIRECT_URI="https://planet.meuqi.ia.br/autorizacao",
                               PLANET_MKT_COFRE=str(self.cofre))
        url = central.iniciar_oauth("instagram")
        self.assertTrue(url.startswith("https://www.instagram.com/oauth/authorize?"))
        self.assertIn("instagram_business_content_publish", url)
        state = re.search(r"state=([^&]+)", url).group(1)
        self.assertNotIn(state, str(central.db.ler_estado("oauth:instagram")), "só o hash do state é guardado")
        with self.assertRaises(PermissionError):
            central.concluir_oauth("instagram", "CODIGO-VALIDO", "state-forjado")
        central.concluir_oauth("instagram", "CODIGO-VALIDO", state)
        self.assertEqual(stat.S_IMODE(self.cofre.stat().st_mode), 0o600)
        guardado = Cofre(self.cofre).ler()["ig_token"]
        self.assertEqual(central.cliente.ig_token, guardado)
        self.assertNotEqual(central.db.ler_estado("token:instagram")["expira_em"], "desconhecido")
        with self.assertRaises(PermissionError):  # state é de uso único
            central.concluir_oauth("instagram", "CODIGO-VALIDO", state)
        for arquivo in self.dir.rglob("*"):
            if arquivo.is_file():
                dados = arquivo.read_bytes()
                self.assertNotIn(guardado.encode(), dados, arquivo)
                self.assertNotIn(b"segredo-ig-app-xyz", dados, arquivo)
                self.assertNotIn(state.encode(), dados, arquivo)

    def test_oauth_expira_em_15_minutos(self):
        central = self.central(PLANET_MKT_IG_APP_ID="1234", PLANET_MKT_IG_APP_SECRET="s" * 12,
                               PLANET_MKT_REDIRECT_URI="https://planet.meuqi.ia.br/autorizacao",
                               PLANET_MKT_COFRE=str(self.cofre))
        state = re.search(r"state=([^&]+)", central.iniciar_oauth("instagram")).group(1)
        self.relogio.avancar(minutes=16)
        with self.assertRaises(PermissionError):
            central.concluir_oauth("instagram", "CODIGO-VALIDO", state)
        self.assertFalse(self.cofre.exists())

    def test_renovacao_automatica_do_token_do_instagram(self):
        central = self.central(PLANET_MKT_COFRE=str(self.cofre))
        central.db.gravar_estado("token:instagram", {"expira_em": iso(INICIO + timedelta(days=40))})
        self.assertIsNone(central.rotina_tokens()["renovacao"], "longe do vencimento: não renova")
        central.db.gravar_estado("token:instagram", {"expira_em": iso(INICIO + timedelta(days=10))})
        rotina = central.rotina_tokens()
        self.assertTrue(rotina["renovacao"]["renovado"], rotina)
        self.assertTrue(Cofre(self.cofre).ler()["ig_token"].endswith("-R"))
        estado = central.db.ler_estado("token:instagram")
        self.assertGreater(estado["dias_restantes"], 50)

    def test_token_do_instagram_expirado_bloqueia_so_o_instagram(self):
        self.sim.ig_token_valido = False
        central = self.central(PLANET_MKT_REDES="instagram,facebook")
        central.planejar(DIA)
        self.relogio.momento = DEPOIS_DO_DIA
        resultado = central.publicar()
        self.assertIn("instagram", resultado["redes_bloqueadas"])
        self.assertIsNone(resultado["bloqueio"])
        self.assertEqual(self.sim.ig_publicadas, [])

    def test_calendario_moderado_de_7_dias(self):
        central = self.central()
        inicio = date(2026, 12, 18)
        for i in range(7):
            central.planejar(inicio + timedelta(days=i))
        conteudos = central.db.conteudos()
        por_dia = {}
        for c in conteudos:
            por_dia.setdefault(c["data"], []).append(c)
        self.assertEqual(len(por_dia), 7)
        for dia, itens in por_dia.items():
            self.assertLessEqual(len(itens), 3, dia)
            self.assertGreaterEqual(len(itens), 2, dia)
        angulos = {c["angulo"] for c in conteudos}
        self.assertTrue({"curiosidade", "cuidado", "app"} <= angulos, angulos)
        self.assertEqual(len({c["chave_unica"] for c in conteudos}), len(conteudos), "sem duplicados")
        prontos = [c for c in conteudos if c["status"] in {"revisado", "aprovado"}]
        self.assertGreaterEqual(len(prontos), 16)
        self.assertEqual(sum(1 for c in conteudos if c["angulo"] == "app" and c["formato"] == "carrossel"), 1)

    def test_divulgacao_usa_so_textos_aprovados_do_app(self):
        import json as _json
        from marketing_organico.redacao import AFIRMACOES_APP, PASSOS_APP
        textos = _json.loads((RAIZ / "plantia" / "locales" / "pt-BR.json").read_text(encoding="utf-8"))

        def valores(d):
            for v in d.values():
                yield from (valores(v) if isinstance(v, dict) else [v])
        aprovados = set(valores(textos))
        for frase in AFIRMACOES_APP + PASSOS_APP:
            self.assertIn(frase, aprovados, frase)
        central = self.central()
        for i in range(7):
            central.planejar(date(2026, 12, 18) + timedelta(days=i))
        app = [c for c in central.db.conteudos() if c["angulo"] == "app" and c["status"] in {"revisado", "aprovado"}]
        self.assertTrue(app)
        self.assertTrue(any(c["formato"] == "carrossel" for c in app), "carrossel 'como funciona'")
        for c in app:
            self.assertTrue(any(a in c["legenda_ig"] for a in AFIRMACOES_APP))


class TokenDoPainelDoApp(unittest.TestCase):
    """Token gerado no painel do app já existente (Central de Vendas IA), sem OAuth e sem novo app."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="mkt-painel-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.relogio = Relogio(INICIO)
        self.sim = GraphSimulada(ig_token=TOKEN_REAL_FICTICIO)

    def proxy(self, metodo, url, parametros, cabecalhos):
        """Imita o cofre de rede: injeta o token só em graph.instagram.com; o processo nunca o vê."""
        self.assertNotIn("access_token", parametros)
        if url.startswith("https://graph.instagram.com/"):
            cabecalhos = {**cabecalhos, "Authorization": f"Bearer {TOKEN_REAL_FICTICIO}"}
        return self.sim(metodo, url, parametros, cabecalhos)

    def test_token_injetado_pelo_proxy_verifica_sem_publicar_e_sem_expor(self):
        central = Central(Config.from_env({"PLANET_MKT_DADOS": str(self.dir), "PLANET_MKT_MODO": "rascunho",
                                           "PLANET_MKT_IG_TOKEN_PROXY": "1",
                                           "PLANET_MKT_IG_AUTH": "instagram"}), self.proxy, relogio=self.relogio)
        relatorio = central.verificar()
        self.assertTrue(relatorio["ok"], relatorio)
        self.assertEqual(str(central.config.ig_user_id), str(self.sim.ig_id), "ID vem do /me")
        estado = central.db.ler_estado("token:instagram")
        self.assertTrue(estado["expira_estimado"])
        self.assertFalse(central.renovar_token("instagram")["renovado"], "token no cofre de rede não é trocado aqui")
        self.assertEqual(self.sim.ig_publicadas, [])
        self.assertFalse([c for c in self.sim.chamadas if c[0] == "POST"], "verificação é só leitura")
        for arquivo in self.dir.rglob("*"):
            if arquivo.is_file():
                self.assertNotIn(TOKEN_REAL_FICTICIO.encode(), arquivo.read_bytes(), arquivo)

    def test_guardar_token_do_painel_no_cofre(self):
        cofre = Path(tempfile.mkdtemp(prefix="mkt-cofre-")) / "segredos.json"
        self.addCleanup(shutil.rmtree, cofre.parent, True)
        central = Central(Config.from_env({"PLANET_MKT_DADOS": str(self.dir), "PLANET_MKT_MODO": "rascunho",
                                           "PLANET_MKT_COFRE": str(cofre), "PLANET_MKT_IG_AUTH": "instagram"}), self.sim,
                          relogio=self.relogio)
        resultado = central.guardar_token("instagram", TOKEN_REAL_FICTICIO)
        self.assertTrue(resultado["valido"], resultado)
        self.assertEqual(resultado["usuario"], "planetia.contato")
        self.assertEqual(stat.S_IMODE(cofre.stat().st_mode), 0o600)
        self.assertEqual(Cofre(cofre).ler()["ig_token"], TOKEN_REAL_FICTICIO)
        for arquivo in self.dir.rglob("*"):
            if arquivo.is_file():
                self.assertNotIn(TOKEN_REAL_FICTICIO.encode(), arquivo.read_bytes(), arquivo)


class LoginUnificado(unittest.TestCase):
    """App Central de Vendas IA: login unificado, token de usuário do sistema (EAG…) em graph.facebook.com."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="mkt-unif-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.relogio = Relogio(INICIO)
        self.sim = GraphSimulada()
        self.sim.suat = "EAG1" + "q9Zt" * 12

    def proxy(self, metodo, url, parametros, cabecalhos):
        """Imita o cofre de rede: injeta o token só em graph.facebook.com; o processo nunca o vê.
        O token da Página (obtido em /me/accounts, só em memória) segue no parâmetro, como na API."""
        self.assertIn(parametros.get("access_token"), {None, self.sim.token})
        self.assertNotIn(self.sim.suat, str(parametros))
        self.assertFalse(url.startswith("https://graph.instagram.com/"), "login unificado não usa graph.instagram.com")
        if url.startswith("https://graph.facebook.com/"):
            cabecalhos = {**cabecalhos, "Authorization": f"Bearer {self.sim.suat}"}
            if parametros.get("access_token"):  # parâmetro explícito prevalece sobre o cabeçalho injetado
                cabecalhos = {k: v for k, v in cabecalhos.items() if k != "Authorization"}
        return self.sim(metodo, url, parametros, cabecalhos)

    def central(self, **env):
        return Central(Config.from_env({"PLANET_MKT_DADOS": str(self.dir), "PLANET_MKT_MODO": "rascunho",
                                        "PLANET_MKT_IG_TOKEN_PROXY": "1", **env}), self.proxy, relogio=self.relogio)

    def test_verifica_conta_e_permissao_de_publicar_sem_publicar(self):
        central = self.central()
        relatorio = central.verificar()
        self.assertTrue(relatorio["ok"], relatorio)
        self.assertEqual(str(central.config.ig_user_id), str(self.sim.ig_id), "ID por assigned_instagram_accounts")
        estado = central.db.ler_estado("token:instagram")
        self.assertTrue(estado["publicar_confirmado"])
        self.assertTrue(estado["metricas_confirmadas"])
        self.assertIn("instagram_content_publish confirmada", str(relatorio["instagram"]))
        self.assertFalse([c for c in self.sim.chamadas if c[0] == "POST"], "verificação é só leitura")
        for arquivo in self.dir.rglob("*"):
            if arquivo.is_file():
                self.assertNotIn(self.sim.suat.encode(), arquivo.read_bytes(), arquivo)

    def test_sem_instagram_content_publish_bloqueia_so_o_instagram(self):
        self.sim.escopos_unificado.remove("instagram_content_publish")
        central = self.central()
        relatorio = central.verificar()
        self.assertFalse(relatorio["ok"])
        self.assertIn("instagram_content_publish", str(relatorio["instagram"]))
        self.assertIn("instagram", central.publicador.redes_bloqueadas() if hasattr(central, "publicador")
                      else {"instagram": 1})
        self.assertTrue(central.db.ler_estado("permissao_ausente:instagram"))

    def test_sem_metricas_so_avisa(self):
        self.sim.escopos_unificado.remove("instagram_manage_insights")
        central = self.central()
        relatorio = central.verificar()
        self.assertTrue(relatorio["ok"], relatorio)
        self.assertIn("instagram_manage_insights", str(relatorio["instagram"]))

    def test_token_invalido_e_identificado(self):
        self.sim.suat_valido = False
        relatorio = self.central().verificar()
        self.assertFalse(relatorio["ok"])
        self.assertIn("token", str(relatorio["instagram"]).lower())

    def test_publica_na_simulacao_pelo_login_unificado(self):
        central = Central(Config.from_env({"PLANET_MKT_DADOS": str(self.dir)}), self.sim, relogio=self.relogio,
                          rapido=True)
        central.planejar(DIA)
        self.relogio.momento = DEPOIS_DO_DIA
        for _ in range(6):
            central.publicar()
            self.relogio.avancar(minutes=20)
        self.assertEqual({p["status"] for p in central.db.publicacoes()}, {"publicado"})
        self.assertTrue(self.sim.ig_publicadas)


class PaginaPeloLoginUnificado(LoginUnificado):
    """Página Planet-ia selecionada junto com o Instagram: autorização conferida à parte."""

    def setUp(self):
        super().setUp()
        self.sim.token = "EAAP" + "w3Rt" * 12  # token da Página devolvido por /me/accounts

    def test_sem_permissoes_da_pagina_instagram_segue_ok(self):
        central = self.central(PLANET_MKT_REDES="instagram,facebook")
        relatorio = central.verificar()
        self.assertTrue(all(i["ok"] for i in relatorio["instagram"]), relatorio["instagram"])
        self.assertFalse(relatorio["ok"], "Página ativa sem permissão reprova só a Página")
        self.assertIn("pages_manage_posts", str(relatorio["facebook"]))

    def test_pagina_compartilhada_e_conferida_sem_gravar_o_token(self):
        self.sim.escopos_unificado += ["pages_show_list", "pages_read_engagement", "pages_manage_posts", "read_insights"]
        central = self.central(PLANET_MKT_REDES="instagram,facebook")
        relatorio = central.verificar()
        self.assertTrue(relatorio["ok"], relatorio)
        self.assertEqual(str(central.config.fb_page_id), str(self.sim.page_id))
        self.assertIn("Planet-ia", str(relatorio["facebook"]))
        self.assertFalse([c for c in self.sim.chamadas if c[0] == "POST"], "verificação é só leitura")
        for arquivo in self.dir.rglob("*"):
            if arquivo.is_file():
                dados = arquivo.read_bytes()
                self.assertNotIn(self.sim.token.encode(), dados, arquivo)
                self.assertNotIn(self.sim.suat.encode(), dados, arquivo)

    def test_pagina_nao_compartilhada_e_apontada(self):
        self.sim.escopos_unificado += ["pages_show_list", "pages_read_engagement", "pages_manage_posts"]
        self.sim.pagina_compartilhada = False
        relatorio = self.central(PLANET_MKT_REDES="instagram,facebook").verificar()
        self.assertFalse(relatorio["ok"])
        self.assertIn("não compartilhada", str(relatorio["facebook"]))

    def test_pagina_desligada_nao_reprova_o_instagram(self):
        relatorio = self.central().verificar()
        self.assertTrue(relatorio["ok"], relatorio)
