"""Persistência do atendimento (tabelas com prefixo atd_). Compatível com SQLite."""
import hashlib
import hmac
import json
import os
from time import time

from sqlalchemy import text

PADRAO = {
    "ativo": True,               # robô responde automaticamente
    "ia_ativa": False,           # chamadas pagas à IA desligadas até o proprietário ligar
    "nome": "Assistente virtual oficial do PLANET-IA",
    "saudacao": ("Olá! Eu sou o assistente virtual oficial do PLANET-IA. "
                 "Posso ajudar com cadastro, instalação, planos e dúvidas sobre o aplicativo."),
    "escalonamento": ("Vou encaminhar sua mensagem para a nossa equipe de atendimento humano. "
                      "Você também pode escrever para {email}. Responderemos o quanto antes."),
    "fora_do_escopo": ("Não tenho certeza sobre isso e prefiro não arriscar uma resposta errada. "
                       "Encaminhei sua dúvida para a equipe humana; se preferir, escreva para {email}."),
    "instrucoes_extras": "",
    "limite_custo_dia_usd": 1.0,  # teto diário estimado da IA; acima disso só base de conhecimento
    "max_ia_conversa": 8,         # chamadas à IA por conversa por dia
    "max_msgs_minuto": 6,
    "max_msgs_dia": 80,
    "preco_entrada_milhao_usd": 0.30,   # estimativa editável no painel
    "preco_saida_milhao_usd": 2.50,
    # Integrações externas desligadas por padrão; o código fica pronto para uso futuro.
    "canais": {"messenger": False, "instagram": False, "whatsapp": False, "web": True, "app": True},
    "retencao_dias": 90,
    "retorno_robo_horas": 12,   # conversa com a equipe sem resposta volta ao robô (0 = nunca)
}

TABELAS = (
    """CREATE TABLE IF NOT EXISTS atd_config (id INTEGER PRIMARY KEY CHECK(id=1), dados TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS atd_conversas (
        id INTEGER PRIMARY KEY, canal TEXT NOT NULL, contato TEXT NOT NULL, destino TEXT NOT NULL,
        estado TEXT NOT NULL DEFAULT 'robo', criada INTEGER NOT NULL, atualizada INTEGER NOT NULL,
        nao_lidas INTEGER NOT NULL DEFAULT 0, UNIQUE(canal, contato))""",
    "CREATE INDEX IF NOT EXISTS atd_conversas_fila ON atd_conversas(estado, atualizada)",
    """CREATE TABLE IF NOT EXISTS atd_mensagens (
        id INTEGER PRIMARY KEY, conversa INTEGER NOT NULL REFERENCES atd_conversas(id) ON DELETE CASCADE,
        autor TEXT NOT NULL, texto TEXT NOT NULL, origem TEXT NOT NULL DEFAULT '', envio TEXT NOT NULL DEFAULT '',
        criada INTEGER NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS atd_mensagens_conversa ON atd_mensagens(conversa, id)",
    """CREATE TABLE IF NOT EXISTS atd_vistos (chave TEXT PRIMARY KEY, criada INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS atd_cache (chave TEXT PRIMARY KEY, resposta TEXT NOT NULL,
        usos INTEGER NOT NULL DEFAULT 0, criada INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS atd_uso (dia TEXT PRIMARY KEY, chamadas INTEGER NOT NULL DEFAULT 0,
        tokens_entrada INTEGER NOT NULL DEFAULT 0, tokens_saida INTEGER NOT NULL DEFAULT 0,
        custo_micro_usd INTEGER NOT NULL DEFAULT 0, respostas_kb INTEGER NOT NULL DEFAULT 0,
        respostas_cache INTEGER NOT NULL DEFAULT 0, escalonamentos INTEGER NOT NULL DEFAULT 0,
        bloqueios INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS atd_janela (chave TEXT PRIMARY KEY, inicio INTEGER NOT NULL, total INTEGER NOT NULL)""",
)


def dia(agora=None):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(agora or time(), timezone.utc).strftime("%Y-%m-%d")


class Armazem:
    def __init__(self, engine, segredo=None):
        self.engine = engine
        self._segredo = (segredo or os.getenv("ATD_HASH_SECRET") or os.getenv("PLANET_SECRET_KEY")
                         or "atendimento-local").encode()

    def iniciar(self):
        with self.engine.begin() as db:
            for comando in TABELAS:
                db.exec_driver_sql(comando)

    # Pseudonimização: o identificador externo nunca é a chave visível no painel.
    def pseudonimo(self, canal, externo):
        return hmac.new(self._segredo, f"{canal}:{externo}".encode(), hashlib.sha256).hexdigest()[:24]

    def config(self):
        with self.engine.connect() as db:
            bruto = db.exec_driver_sql("SELECT dados FROM atd_config WHERE id=1").scalar()
        dados = dict(PADRAO)
        if bruto:
            salvo = json.loads(bruto)
            dados.update({k: v for k, v in salvo.items() if k in PADRAO})
            dados["canais"] = {**PADRAO["canais"], **(salvo.get("canais") or {})}
        return dados

    def salvar_config(self, mudancas):
        atual = self.config()
        atual.update({k: v for k, v in mudancas.items() if k in PADRAO})
        with self.engine.begin() as db:
            db.execute(text("INSERT INTO atd_config(id,dados) VALUES (1,:d) ON CONFLICT(id) DO UPDATE SET dados=:d"),
                       {"d": json.dumps(atual, ensure_ascii=False)})
        return atual

    def primeira_vez(self, chave, agora=None):
        """Deduplicação de eventos (ex.: message.mid). Retorna False se já visto."""
        agora = int(agora or time())
        with self.engine.begin() as db:
            inserido = db.execute(text("INSERT INTO atd_vistos(chave,criada) VALUES (:c,:a) ON CONFLICT DO NOTHING"),
                                  {"c": chave[:200], "a": agora}).rowcount
        return bool(inserido)

    def contar(self, chave, janela, agora=None):
        agora = int(agora or time())
        with self.engine.begin() as db:
            linha = db.execute(text("SELECT inicio,total FROM atd_janela WHERE chave=:c"), {"c": chave}).first()
            if not linha or agora - linha[0] >= janela:
                db.execute(text("INSERT INTO atd_janela(chave,inicio,total) VALUES (:c,:a,1) "
                                "ON CONFLICT(chave) DO UPDATE SET inicio=:a,total=1"), {"c": chave, "a": agora})
                return 1
            db.execute(text("UPDATE atd_janela SET total=total+1 WHERE chave=:c"), {"c": chave})
            return linha[1] + 1

    def conversa(self, canal, externo, agora=None):
        agora = int(agora or time())
        contato = self.pseudonimo(canal, externo)
        with self.engine.begin() as db:
            db.execute(text("""INSERT INTO atd_conversas(canal,contato,destino,criada,atualizada)
                VALUES (:canal,:contato,:destino,:a,:a) ON CONFLICT(canal,contato) DO NOTHING"""),
                       {"canal": canal, "contato": contato, "destino": str(externo)[:200], "a": agora})
            return dict(db.execute(text("SELECT * FROM atd_conversas WHERE canal=:canal AND contato=:contato"),
                                   {"canal": canal, "contato": contato}).mappings().one())

    def registrar(self, conversa, autor, texto, origem="", envio="", agora=None):
        agora = int(agora or time())
        with self.engine.begin() as db:
            novo = db.execute(text("""INSERT INTO atd_mensagens(conversa,autor,texto,origem,envio,criada)
                VALUES (:c,:autor,:t,:o,:e,:a)"""), {"c": conversa, "autor": autor, "t": texto, "o": origem,
                                                     "e": envio, "a": agora}).lastrowid
            db.execute(text("UPDATE atd_conversas SET atualizada=:a, nao_lidas=nao_lidas+:n WHERE id=:c"),
                       {"a": agora, "c": conversa, "n": 1 if autor == "cliente" else 0})
        return novo

    def marcar_envio(self, mensagem, envio):
        with self.engine.begin() as db:
            db.execute(text("UPDATE atd_mensagens SET envio=:e WHERE id=:m"), {"e": envio, "m": mensagem})

    def estado(self, conversa, estado):
        with self.engine.begin() as db:
            db.execute(text("UPDATE atd_conversas SET estado=:e WHERE id=:c"), {"e": estado, "c": conversa})

    def ultima_resposta(self, conversa):
        with self.engine.connect() as db:
            return db.execute(text("""SELECT max(criada) FROM atd_mensagens
                WHERE conversa=:c AND autor IN ('robo','equipe')"""), {"c": conversa}).scalar() or 0

    def historico(self, conversa, limite=8):
        with self.engine.connect() as db:
            linhas = db.execute(text("""SELECT autor,texto FROM atd_mensagens WHERE conversa=:c
                ORDER BY id DESC LIMIT :l"""), {"c": conversa, "l": limite}).all()
        return [(a, t) for a, t in reversed(linhas)]

    def cache(self, chave):
        with self.engine.begin() as db:
            resposta = db.execute(text("SELECT resposta FROM atd_cache WHERE chave=:c"), {"c": chave}).scalar()
            if resposta:
                db.execute(text("UPDATE atd_cache SET usos=usos+1 WHERE chave=:c"), {"c": chave})
        return resposta

    def guardar_cache(self, chave, resposta, agora=None):
        with self.engine.begin() as db:
            db.execute(text("INSERT INTO atd_cache(chave,resposta,criada) VALUES (:c,:r,:a) ON CONFLICT DO NOTHING"),
                       {"c": chave, "r": resposta, "a": int(agora or time())})

    def uso(self, agora=None, **incrementos):
        d = dia(agora)
        colunas = {"chamadas", "tokens_entrada", "tokens_saida", "custo_micro_usd", "respostas_kb",
                   "respostas_cache", "escalonamentos", "bloqueios"}
        with self.engine.begin() as db:
            db.execute(text("INSERT INTO atd_uso(dia) VALUES (:d) ON CONFLICT DO NOTHING"), {"d": d})
            for coluna, valor in incrementos.items():
                if coluna in colunas and valor:
                    db.execute(text(f"UPDATE atd_uso SET {coluna}={coluna}+:v WHERE dia=:d"), {"v": int(valor), "d": d})

    def uso_dia(self, agora=None):
        with self.engine.connect() as db:
            linha = db.execute(text("SELECT * FROM atd_uso WHERE dia=:d"), {"d": dia(agora)}).mappings().first()
        return dict(linha) if linha else {}

    def expurgar(self, dias, agora=None):
        """Retenção: apaga mensagens e conversas sem atividade há mais de `dias`."""
        limite = int(agora or time()) - int(dias) * 86400
        with self.engine.begin() as db:
            db.execute(text("DELETE FROM atd_mensagens WHERE criada<:l"), {"l": limite})
            db.execute(text("DELETE FROM atd_conversas WHERE atualizada<:l"), {"l": limite})
            db.execute(text("DELETE FROM atd_vistos WHERE criada<:l"), {"l": int(agora or time()) - 7 * 86400})
            db.execute(text("DELETE FROM atd_janela WHERE inicio<:l"), {"l": int(agora or time()) - 2 * 86400})
