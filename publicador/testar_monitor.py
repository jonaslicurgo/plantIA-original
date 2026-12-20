#!/usr/bin/env python3
"""Testes offline do monitoramento/recuperação do publicador (cliente HTTP falso; NÃO chamam a Meta).
Usam cópias temporárias de fila/estado/registros. Uso: python3 publicador/testar_monitor.py"""
import datetime, json, os, pathlib, shutil, sys, tempfile, threading, time, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import publicar as P
import monitor as M

TZ = P.TZ
LEGENDA = ("Tire uma foto e o aplicativo PLANET-IA mostra a espécie e os cuidados. Experimente grátis!\n"
           "👉 Acesse pelo link na bio.")
LEGENDA_FB = LEGENDA.replace("👉 Acesse pelo link na bio.", f"👉 {P.LINK_VENDAS}")
AGORA = datetime.datetime(2026, 12, 20, 12, 0, tzinfo=TZ)


class Interrompido(BaseException):
    """Simula morte da execução (ex.: tarefa encerrada) no meio do fluxo."""


class Graph:
    """Meta falsa. 'plano' define falhas programadas por (método+caminho-final): lista de exceções/None consumidas em ordem."""
    def __init__(self):
        self.midias, self.criados, self.publicados, self.chamadas = [], [], [], []
        self.plano, self.efeito_antes_do_erro = {}, set()
        self.gancho = None

    def __call__(self, method, path, params=None, token=None, host=P.API, headers=None, tentativas=3):
        params = params or {}
        self.chamadas.append((method, path))
        if self.gancho:
            self.gancho(method, path)
        chave = f"{method} {path.split('/')[-1] if path.count('/') > 1 else path}"
        falha = self.plano.get(chave, [])
        erro = falha.pop(0) if falha else None
        if erro and chave not in self.efeito_antes_do_erro:
            raise erro
        r = self._resp(method, path, params)
        if erro:
            raise erro  # efeito colateral aconteceu (publicou), mas a resposta se perdeu (timeout)
        return r

    def _resp(self, method, path, params):
        if method == "POST" and path.endswith(f"/{P.IG_ID}/media"):
            cid = f"c{len(self.criados) + 1}"
            self.criados.append(cid)
            self.ultimo_caption = params.get("caption")
            self.captions = getattr(self, "captions", {}); self.captions[cid] = params.get("caption")
            return {"id": cid}
        if method == "POST" and path.endswith("/media_publish"):
            cid = params["creation_id"]
            if cid in self.publicados:
                raise P.ErroMeta("container já publicado", False)
            self.publicados.append(cid)
            self.midias.append({"id": f"m_{cid}", "caption": self.captions[cid], "permalink": "http://x/" + cid})
            return {"id": f"m_{cid}"}
        if method == "GET" and path.endswith(f"/{P.IG_ID}/media"):
            return {"data": list(self.midias)}
        if method == "GET" and path.endswith(f"/{P.IG_ID}/stories"):
            return {"data": []}
        if method == "GET" and path.startswith("/m_"):
            return {"permalink": "http://x/" + path[3:]}
        if method == "GET" and path.startswith("/c"):
            return {"status_code": "PUBLISHED" if path[1:] in self.publicados else "FINISHED"}
        if method == "GET" and path.endswith("/published_posts"):
            return {"data": [m for m in self.fb]} if hasattr(self, "fb") else {"data": []}
        if method == "POST" and path.endswith("/photos"):
            self.fb = getattr(self, "fb", []); self.fb.append({"id": f"fb{len(self.fb)}", "message": params.get("message")})
            self.fb_publicados = getattr(self, "fb_publicados", 0) + 1
            return {"id": f"fb{len(self.fb) - 1}"}
        if method == "GET":
            return {"permalink_url": "http://fb/x"}
        raise AssertionError(f"chamada inesperada {method} {path}")


def t500():
    return P.ErroMeta("POST -> HTTP 503: indisponível", True)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.orig = {k: getattr(P, k) for k in ("RAIZ", "FILA", "ESTADO", "REG", "call", "agora", "token_pagina", "link_vendas_ok")}
        self.sleep = time.sleep
        P.RAIZ, P.FILA, P.ESTADO, P.REG = self.tmp, self.tmp / "fila", self.tmp / "estado", self.tmp / "registros"
        for d in (P.FILA, P.ESTADO, P.REG):
            d.mkdir()
        self.agora = AGORA
        P.agora = lambda: self.agora
        P.token_pagina = lambda: "pt"
        P.link_vendas_ok = lambda: True
        self.g = Graph()
        P.call = self.g
        P.time.sleep = lambda s: None
        P.ALERTAS.clear()
        self.criar_peca()

    def tearDown(self):
        for k, v in self.orig.items():
            setattr(P, k, v)
        P.time.sleep = self.sleep
        shutil.rmtree(self.tmp, ignore_errors=True)

    def criar_peca(self, hora="11:50", nome="1150_feed_teste", redes=("instagram",), data="2026-12-20"):
        pasta = P.FILA / data / nome
        pasta.mkdir(parents=True)
        png = b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR" + (1080).to_bytes(4, "big") + (1350).to_bytes(4, "big")
        (pasta / "arte.png").write_bytes(png)
        (pasta / "peca.json").write_text(json.dumps({
            "data": data, "hora": hora, "formato": "feed", "titulo": "Você conhece?", "legenda": LEGENDA,
            "legenda_facebook": LEGENDA_FB, "imagem": "arte.png", "redes": list(redes), "aprovada": True}))
        self.chave = f"{data}_{nome}"
        return pasta

    def estado(self):
        return json.loads((P.ESTADO / f"{self.chave}.json").read_text())

    def rodar(self):
        P.ALERTAS.clear()
        return P.pendentes(False)

    def eventos(self, tipo):
        out = []
        for arq in P.REG.glob("*.jsonl"):
            out += [json.loads(l) for l in arq.read_text().splitlines() if l]
        return [e for e in out if e["evento"] == tipo]


class Publicacao(Base):
    def test_sucesso_e_nunca_republica(self):
        self.rodar()
        self.assertTrue(self.estado()["instagram"]["publicado"])
        self.assertEqual(len(self.g.publicados), 1)
        n = len(self.g.chamadas)
        self.rodar()
        self.assertEqual(len(self.g.chamadas), n, "peça já publicada não pode gerar nenhuma chamada")
        self.assertEqual(len(self.g.publicados), 1)

    def test_erro_5xx_backoff_e_retomada_do_mesmo_container(self):
        self.g.plano["POST media_publish"] = [t500()]
        self.rodar()
        r = self.estado()["instagram"]
        self.assertFalse(r.get("publicado"))
        self.assertEqual((r["rodadas"], r["container"]), (1, "c1"))
        self.assertIn("proxima_tentativa", r)
        self.assertEqual(P.ALERTAS, [], "falha transitória não alerta de imediato")
        n = len(self.g.chamadas)
        self.rodar()  # ainda em backoff
        self.assertEqual(len(self.g.chamadas), n)
        self.agora += datetime.timedelta(minutes=30)
        self.rodar()
        self.assertTrue(self.estado()["instagram"]["publicado"])
        self.assertEqual(self.g.criados, ["c1"], "retomada usa o container existente")
        self.assertEqual(len(self.g.publicados), 1)

    def test_timeout_com_publicacao_efetivada_nao_duplica(self):
        self.g.plano["POST media_publish"] = [P.ErroMeta("timeout", True)]
        self.g.efeito_antes_do_erro.add("POST media_publish")
        self.rodar()
        self.assertFalse(self.estado()["instagram"].get("publicado"))
        self.agora += datetime.timedelta(minutes=30)
        self.rodar()
        r = self.estado()["instagram"]
        self.assertTrue(r["publicado"])
        self.assertEqual(len(self.g.publicados), 1, "a mídia já existia: não pode publicar de novo")
        self.assertEqual(r["obs"], "já estava publicado")

    def test_erro_permanente_nao_repete_e_alerta(self):
        self.g.plano["POST media"] = [P.ErroMeta("HTTP 400: mídia inválida", False)]
        self.rodar()
        self.assertEqual(len(P.ALERTAS), 1)
        self.assertTrue(self.estado()["instagram"]["permanente"])
        n = len(self.g.chamadas)
        for _ in range(3):
            self.agora += datetime.timedelta(minutes=30)
            self.rodar()
        self.assertEqual(len(self.g.chamadas), n, "erro permanente nunca é repetido")
        self.assertEqual(self.g.criados, [])
        self.assertIn("permanente", [x["tipo"] for x in M.verificar(P.RAIZ, self.agora)])

    def test_erro_transitorio_esgota_rodadas_e_alerta(self):
        self.g.plano["POST media_publish"] = [t500() for _ in range(10)]
        for _ in range(P.MAX_RODADAS):
            self.agora += datetime.timedelta(hours=1)
            self.rodar()
        self.assertEqual(self.estado()["instagram"]["rodadas"], P.MAX_RODADAS)
        self.assertEqual(len(P.ALERTAS), 1)
        self.assertEqual(self.g.criados, ["c1"])

    def test_interrupcao_no_meio_retoma_container(self):
        def gancho(m, path):
            if m == "GET" and path == "/c1":
                raise Interrompido()
        self.g.gancho = gancho
        with self.assertRaises(Interrompido):
            self.rodar()
        self.assertEqual(self.estado()["instagram"]["container"], "c1")
        self.assertEqual(self.estado()["instagram"]["etapa"], "container_criado")
        self.g.gancho = None
        self.agora += datetime.timedelta(minutes=30)
        self.rodar()
        self.assertTrue(self.estado()["instagram"]["publicado"])
        self.assertEqual(self.g.criados, ["c1"])
        self.assertEqual(len(self.g.publicados), 1)
        self.assertEqual(len(self.eventos("retomada")), 1)

    def test_container_publicado_mas_nao_listado_nao_cria_outro(self):
        self.g.plano["POST media_publish"] = [P.ErroMeta("timeout", True)]
        self.g.efeito_antes_do_erro.add("POST media_publish")
        orig = self.g._resp
        escondido = {"on": True}
        def resp(method, path, params):
            r = orig(method, path, params)
            if escondido["on"] and method == "GET" and path.endswith(f"/{P.IG_ID}/media"):
                return {"data": []}  # consistência eventual: ainda não aparece na listagem
            return r
        self.g._resp = resp
        self.rodar()
        self.agora += datetime.timedelta(minutes=30)
        self.rodar()
        self.assertEqual(self.g.criados, ["c1"], "container já publicado nunca gera outro")
        self.assertEqual(len(self.g.publicados), 1)
        escondido["on"] = False
        self.agora += datetime.timedelta(hours=1)
        self.rodar()
        self.assertTrue(self.estado()["instagram"]["publicado"])
        self.assertEqual(len(self.g.publicados), 1)

    def test_fora_da_janela_vira_perdida_sem_publicar(self):
        self.agora = AGORA + datetime.timedelta(hours=7)
        self.rodar()
        self.assertEqual(self.g.chamadas, [])
        self.assertTrue(self.estado()["instagram"]["perdida"])
        self.assertEqual(len(P.ALERTAS), 1)
        self.rodar()
        self.assertEqual(P.ALERTAS, [], "alerta de perdida só uma vez")
        self.assertEqual(self.g.chamadas, [])
        self.assertIn("perdida", [x["tipo"] for x in M.verificar(P.RAIZ, self.agora)])

    def test_dentro_da_janela_peca_vencida_e_retomada(self):
        self.agora = AGORA + datetime.timedelta(hours=2)
        self.rodar()
        self.assertTrue(self.estado()["instagram"]["publicado"])

    def test_duas_redes_independentes(self):
        shutil.rmtree(P.FILA / "2026-12-20" / "1150_feed_teste")  # a dedupe por legenda trataria as duas como a mesma peça
        self.criar_peca(hora="11:55", nome="1155_feed_duas", redes=("instagram", "facebook"))
        self.g.plano["POST photos"] = [t500()]
        self.rodar()
        est = json.loads((P.ESTADO / "2026-12-20_1155_feed_duas.json").read_text())
        self.assertTrue(est["instagram"]["publicado"])
        self.assertFalse(est["facebook"].get("publicado"))
        self.agora += datetime.timedelta(minutes=30)
        self.rodar()
        est = json.loads((P.ESTADO / "2026-12-20_1155_feed_duas.json").read_text())
        self.assertTrue(est["facebook"]["publicado"])
        self.assertEqual(self.g.fb_publicados, 1)
        self.assertEqual(self.g.criados, ["c1"])


class ReelFacebook(Base):
    def test_reel_interrompido_nao_cria_outro_video(self):
        pasta = self.criar_peca(hora="11:57", nome="1157_reel_x", redes=("facebook",))
        shutil.rmtree(P.FILA / "2026-12-20" / "1150_feed_teste")
        (pasta / "reel.mp4").write_bytes(b"x")
        pj = json.loads((pasta / "peca.json").read_text()); pj.update(formato="reel", video="reel.mp4", imagem="arte.png")
        (pasta / "peca.json").write_text(json.dumps(pj))
        # a capa do Reel é 1080x1920
        (pasta / "arte.png").write_bytes(b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR" + (1080).to_bytes(4, "big") + (1920).to_bytes(4, "big"))
        estado = {"inicios": 0, "finish": 0, "morrer": True, "pronto": False}
        def call(method, path, params=None, token=None, host=P.API, headers=None, tentativas=3):
            params = params or {}
            if path.endswith("/published_posts") or path.endswith("/video_reels") and method == "GET":
                return {"data": []}
            if path.endswith("/video_reels") and params.get("upload_phase") == "start":
                estado["inicios"] += 1
                return {"video_id": f"v{estado['inicios']}"}
            if path.startswith("/video-upload"):
                return {"success": True}
            if path.endswith("/video_reels") and params.get("upload_phase") == "finish":
                estado["finish"] += 1
                if estado["morrer"]:
                    estado["morrer"] = False
                    raise Interrompido()  # processo morre logo após enviar o "finish"
                return {}
            if method == "GET" and "status" in params.get("fields", ""):
                return {"status": {"video_status": "ready" if estado["pronto"] else "processing"}}
            return {"permalink_url": "http://fb/r"}
        P.call = call
        with self.assertRaises(Interrompido):
            self.rodar()
        r = json.loads((P.ESTADO / "2026-12-20_1157_reel_x.json").read_text())["facebook"]
        self.assertEqual((r["etapa"], r["video_id"]), ("reel_finalizando", "v1"))
        estado["pronto"] = True
        self.agora += datetime.timedelta(minutes=30)
        self.rodar()
        r = json.loads((P.ESTADO / "2026-12-20_1157_reel_x.json").read_text())["facebook"]
        self.assertTrue(r["publicado"])
        self.assertEqual((estado["inicios"], estado["finish"]), (1, 1), "retomada não reenvia nem recria o vídeo")


class Concorrencia(Base):
    def test_trava_impede_segunda_execucao(self):
        tok = P.adquirir_lock()
        self.assertIsNotNone(tok)
        self.assertIsNone(P.adquirir_lock())
        sys.argv = ["publicar.py", "--pendentes"]
        self.assertEqual(P.main(), 0)
        self.assertEqual(self.g.chamadas, [])
        self.assertEqual(len(self.eventos("execucao_ignorada")), 1)
        P.liberar_lock(tok)
        self.assertIsNotNone(P.adquirir_lock())

    def test_trava_expirada_e_desfeita(self):
        P.adquirir_lock()
        velho = time.time() - 3600
        os.utime(P.caminho_lock(), (velho, velho))
        d = json.loads(P.caminho_lock().read_text())
        d["desde"] = (datetime.datetime.now(TZ) - datetime.timedelta(seconds=3600)).isoformat(timespec="seconds")
        P.caminho_lock().write_text(json.dumps(d))
        self.assertIsNotNone(P.adquirir_lock())
        self.assertEqual(len(self.eventos("lock_expirado")), 1)

    def test_trava_commitada_no_git_nao_bloqueia_para_sempre(self):
        # clone novo: mtime recente, mas o horário gravado na trava é antigo → trava velha, é desfeita
        P.adquirir_lock()
        d = json.loads(P.caminho_lock().read_text())
        d["desde"] = (datetime.datetime.now(TZ) - datetime.timedelta(hours=5)).isoformat(timespec="seconds")
        P.caminho_lock().write_text(json.dumps(d))
        self.assertIsNotNone(P.adquirir_lock())

    def test_duas_execucoes_simultaneas_publicam_uma_vez(self):
        dentro, solta = threading.Event(), threading.Event()
        def gancho(m, path):
            if m == "POST" and path.endswith("/media") and not dentro.is_set():
                dentro.set()
                solta.wait(5)
        self.g.gancho = gancho
        sys.argv = ["publicar.py", "--pendentes"]
        res = {}
        a = threading.Thread(target=lambda: res.setdefault("a", P.main()))
        a.start()
        self.assertTrue(dentro.wait(5))
        res["b"] = P.main()  # chega enquanto a primeira ainda está criando o container
        solta.set(); a.join(10)
        self.assertEqual((res["a"], res["b"]), (0, 0))
        self.assertEqual(self.g.criados, ["c1"])
        self.assertEqual(len(self.g.publicados), 1)
        self.assertFalse(P.caminho_lock().exists(), "trava liberada ao final")

    def test_trava_liberada_mesmo_com_interrupcao(self):
        self.g.gancho = lambda m, p: (_ for _ in ()).throw(Interrompido()) if p.endswith("/media") and m == "POST" else None
        sys.argv = ["publicar.py", "--pendentes"]
        with self.assertRaises(Interrompido):
            P.main()
        self.assertFalse(P.caminho_lock().exists())


class Alertas(Base):
    """Fila vazia, peças não aprovadas e links quebrados (checagem de URL falsa: sem rede)."""
    def tipos(self, checar=lambda u: True):
        return [x["tipo"] for x in M.alertas(P.RAIZ, AGORA, checar=checar)]

    def test_fila_do_dia_seguinte_vazia_alerta(self):
        self.assertIn("fila_vazia", self.tipos())

    def test_dia_seguinte_abaixo_da_meta_alerta(self):
        self.criar_peca(hora="08:00", nome="0800_feed_a", data="2026-12-21")
        t = M.alertas(P.RAIZ, AGORA, checar=lambda u: True)
        self.assertTrue(any(x["tipo"] == "fila_vazia" and "abaixo da meta" in x["detalhe"] for x in t))

    def test_dia_seguinte_completo_sem_alerta_de_fila(self):
        for i in range(10):
            self.criar_peca(hora=f"{8 + i:02d}:00", nome=f"{8 + i:02d}00_feed_{i}", data="2026-12-21")
        self.assertNotIn("fila_vazia", self.tipos())

    def test_dia_parcial_na_janela_conta_o_dia_inteiro(self):
        for i in range(10):
            self.criar_peca(hora=f"{8 + i:02d}:00", nome=f"{8 + i:02d}00_feed_{i}", data="2026-12-21")
            self.criar_peca(hora=f"{8 + i:02d}:00", nome=f"{8 + i:02d}00_feed_{i}", data="2026-12-22")
        self.assertNotIn("fila_vazia", self.tipos())

    def test_peca_nao_aprovada_alerta(self):
        pasta = self.criar_peca(hora="09:00", nome="0900_feed_x", data="2026-12-21")
        p = json.loads((pasta / "peca.json").read_text()); p["aprovada"] = False
        (pasta / "peca.json").write_text(json.dumps(p))
        self.assertIn("nao_aprovada", self.tipos())

    def test_link_quebrado_e_arquivo_ausente(self):
        pasta = self.criar_peca(hora="09:00", nome="0900_feed_y", data="2026-12-21")
        (pasta / "arte.png").unlink()
        t = M.alertas(P.RAIZ, AGORA, checar=lambda u: "planet.meuqi" not in u)
        detalhes = " ".join(x["detalhe"] for x in t if x["tipo"] == "link_quebrado")
        self.assertIn("não existe na fila", detalhes)
        self.assertIn("página de vendas", detalhes)

    def test_links_conferidos_uma_vez_cada(self):
        vistos = []
        M.alertas(P.RAIZ, AGORA, checar=lambda u: vistos.append(u) or True)
        self.assertEqual(len(vistos), len(set(vistos)))


class Monitor(Base):
    def test_saudavel(self):
        self.rodar()
        self.assertEqual(M.verificar(P.RAIZ, self.agora), [])

    def test_atrasada_falha_travada_duplicidade(self):
        # atrasada: aprovada, vencida há 1 h, sem nada no estado
        tipos = lambda: sorted(x["tipo"] for x in M.verificar(P.RAIZ, AGORA + datetime.timedelta(hours=1)))
        self.assertEqual(tipos(), ["atrasada"])
        # falha + travada
        (P.ESTADO / f"{self.chave}.json").write_text(json.dumps({
            "atualizado_em": AGORA.isoformat(), "instagram": {"erro": "x", "rodadas": 2, "etapa": "container_criado", "container": "c9"}}))
        self.assertEqual(tipos(), ["falha", "travada"])
        # duplicidade: duas ids no registro
        with open(P.REG / "2026-12.jsonl", "w") as f:
            for i in ("111", "222", "111"):
                f.write(json.dumps({"em": AGORA.isoformat(), "evento": "publicado", "chave": self.chave, "rede": "instagram", "id": i}) + "\n")
        self.assertIn("duplicidade", tipos())

    def test_mesma_id_repetida_nao_e_duplicidade(self):
        with open(P.REG / "2026-12.jsonl", "w") as f:
            for _ in range(2):
                f.write(json.dumps({"em": AGORA.isoformat(), "evento": "publicado", "chave": self.chave, "rede": "instagram", "id": "111"}) + "\n")
        self.assertEqual(M.duplicidades(P.RAIZ), {})

    def test_codigo_de_saida_e_cli(self):
        self.assertEqual(M.main(["--verificar"]), 0 if not M.verificar() else 1)
        orig = M.verificar
        M.verificar = lambda *a, **k: [{"tipo": "atrasada", "chave": "k", "rede": "instagram", "detalhe": "d"}]
        try:
            self.assertEqual(M.main(["--verificar"]), 1)
        finally:
            M.verificar = orig

    def test_trava_velha(self):
        P.adquirir_lock()
        velho = time.time() - 7200
        os.utime(P.caminho_lock(), (velho, velho))
        d = json.loads(P.caminho_lock().read_text())
        d["desde"] = (datetime.datetime.now(TZ) - datetime.timedelta(seconds=7200)).isoformat(timespec="seconds")
        P.caminho_lock().write_text(json.dumps(d))
        self.assertIn("trava_velha", [x["tipo"] for x in M.verificar(P.RAIZ, datetime.datetime.now(TZ))])

    def test_relatorio_integra(self):
        import relatorio as R
        R.RAIZ = P.RAIZ
        self.rodar()
        txt = R.relatorio(AGORA.date(), AGORA.date(), "t", AGORA)
        self.assertIn("## Monitoramento", txt)
        self.assertIn("Verificação de saúde agora: OK", txt)


if __name__ == "__main__":
    unittest.main(verbosity=1)
