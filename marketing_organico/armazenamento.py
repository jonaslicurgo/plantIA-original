"""Fila persistente (SQLite), auditoria e redação de segredos."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS conteudos (
    id TEXT PRIMARY KEY, criado_em TEXT NOT NULL, data TEXT NOT NULL, horario TEXT NOT NULL,
    formato TEXT NOT NULL, angulo TEXT NOT NULL, especie_id TEXT, chave_unica TEXT NOT NULL,
    legenda_ig TEXT, legenda_fb TEXT, brief TEXT, midias TEXT, fontes TEXT, licencas TEXT,
    qualidade INTEGER DEFAULT 0, status TEXT NOT NULL, motivos TEXT, aprovado_por TEXT, hash_texto TEXT
);
CREATE INDEX IF NOT EXISTS conteudos_data ON conteudos(data);
CREATE TABLE IF NOT EXISTS publicacoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, conteudo_id TEXT NOT NULL REFERENCES conteudos(id),
    rede TEXT NOT NULL, chave_idem TEXT NOT NULL UNIQUE, status TEXT NOT NULL,
    agendado_para TEXT NOT NULL, tentativas INTEGER NOT NULL DEFAULT 0, proxima_tentativa TEXT,
    container_id TEXT, filhos TEXT, midia_id TEXT, erro TEXT, atualizado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS publicacoes_fila ON publicacoes(status, agendado_para);
CREATE TABLE IF NOT EXISTS auditoria (
    id INTEGER PRIMARY KEY AUTOINCREMENT, quando TEXT NOT NULL, ator TEXT NOT NULL,
    acao TEXT NOT NULL, alvo TEXT, detalhes TEXT
);
CREATE TABLE IF NOT EXISTS metricas (
    id INTEGER PRIMARY KEY AUTOINCREMENT, publicacao_id INTEGER NOT NULL REFERENCES publicacoes(id),
    coletado_em TEXT NOT NULL, dados TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS estado (chave TEXT PRIMARY KEY, valor TEXT NOT NULL, atualizado_em TEXT NOT NULL);
"""

_PADROES_SEGREDO = (
    re.compile(r"EAA[A-Za-z0-9]{16,}"),  # formato dos tokens de acesso da Meta
    re.compile(r"(access_token|client_secret|appsecret_proof|fb_exchange_token|input_token)=([^&\s\"']+)", re.I),
    re.compile(r"(OAuth|Bearer)\s+[A-Za-z0-9._-]{12,}"),
)


def agora():
    return datetime.now(timezone.utc)


def iso(momento):
    return momento.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def de_iso(texto):
    return datetime.strptime(texto, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _redigir_estrutura(valor, segredos):
    if isinstance(valor, dict):
        return {k: _redigir_estrutura(v, segredos) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_redigir_estrutura(v, segredos) for v in valor]
    if isinstance(valor, str):
        return redigir(valor, segredos)
    return valor


def redigir(valor, segredos=()):
    """Remove tokens e segredos antes de registrar. Estruturas são redigidas campo a campo (JSON continua válido)."""
    if not isinstance(valor, str):
        return json.dumps(_redigir_estrutura(valor, segredos), ensure_ascii=False, default=str)
    texto = valor
    for segredo in segredos:
        if segredo and len(segredo) >= 8:  # valores curtos demais não são segredos reais e corromperiam o texto
            texto = texto.replace(segredo, "[REDIGIDO]")
    texto = _PADROES_SEGREDO[0].sub("[REDIGIDO]", texto)
    texto = _PADROES_SEGREDO[1].sub(lambda m: f"{m.group(1)}=[REDIGIDO]", texto)
    return _PADROES_SEGREDO[2].sub(lambda m: f"{m.group(1)} [REDIGIDO]", texto)


class Armazenamento:
    def __init__(self, caminho, segredos=(), relogio=agora):
        self.caminho = Path(caminho)
        self.caminho.parent.mkdir(parents=True, exist_ok=True)
        self.segredos = tuple(segredos)
        self.relogio = relogio
        with self.conexao() as db:
            db.executescript(ESQUEMA)

    @contextmanager
    def conexao(self):
        db = sqlite3.connect(self.caminho, timeout=30, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
        finally:
            db.close()

    @contextmanager
    def transacao(self):
        with self.conexao() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise

    # ---- auditoria ---------------------------------------------------------------
    def auditar(self, ator, acao, alvo="", detalhes=None, db=None):
        linha = (iso(self.relogio()), ator, acao, str(alvo), redigir(detalhes or {}, self.segredos))
        sql = "INSERT INTO auditoria(quando, ator, acao, alvo, detalhes) VALUES (?,?,?,?,?)"
        if db is not None:
            db.execute(sql, linha)
        else:
            with self.conexao() as conn:
                conn.execute(sql, linha)

    def auditoria(self, limite=200):
        with self.conexao() as db:
            return [dict(r) for r in db.execute("SELECT * FROM auditoria ORDER BY id DESC LIMIT ?", (limite,))]

    # ---- estado chave/valor (token, ativação, verificação, pesos) -------------------
    def gravar_estado(self, chave, valor):
        with self.conexao() as db:
            db.execute("INSERT INTO estado(chave, valor, atualizado_em) VALUES (?,?,?) "
                       "ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor, atualizado_em=excluded.atualizado_em",
                       (chave, redigir(valor, self.segredos), iso(self.relogio())))

    def ler_estado(self, chave, padrao=None):
        with self.conexao() as db:
            linha = db.execute("SELECT valor FROM estado WHERE chave=?", (chave,)).fetchone()
        return json.loads(linha["valor"]) if linha else padrao

    def apagar_estado(self, chave):
        with self.conexao() as db:
            db.execute("DELETE FROM estado WHERE chave=?", (chave,))

    # ---- conteúdos -----------------------------------------------------------------
    def inserir_conteudo(self, c):
        campos = ("id", "criado_em", "data", "horario", "formato", "angulo", "especie_id", "chave_unica",
                  "legenda_ig", "legenda_fb", "brief", "midias", "fontes", "licencas", "qualidade", "status",
                  "motivos", "aprovado_por", "hash_texto")
        valores = [json.dumps(c.get(k), ensure_ascii=False) if isinstance(c.get(k), (list, dict)) else c.get(k)
                   for k in campos]
        with self.conexao() as db:
            db.execute(f"INSERT OR IGNORE INTO conteudos({','.join(campos)}) VALUES ({','.join('?' * len(campos))})",
                       valores)

    def atualizar_conteudo(self, conteudo_id, **campos):
        sets = ", ".join(f"{k}=?" for k in campos)
        valores = [json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for v in campos.values()]
        with self.conexao() as db:
            db.execute(f"UPDATE conteudos SET {sets} WHERE id=?", (*valores, conteudo_id))

    def conteudo(self, conteudo_id):
        with self.conexao() as db:
            linha = db.execute("SELECT * FROM conteudos WHERE id=?", (conteudo_id,)).fetchone()
        return _decodificar(linha)

    def conteudos(self, onde="1=1", parametros=()):
        with self.conexao() as db:
            return [_decodificar(r) for r in db.execute(f"SELECT * FROM conteudos WHERE {onde} ORDER BY horario",
                                                        parametros)]

    # ---- publicações (fila) ---------------------------------------------------------
    def enfileirar(self, conteudo_id, rede, agendado_para, chave_idem):
        """Idempotente: a mesma chave nunca gera uma segunda publicação."""
        with self.conexao() as db:
            cursor = db.execute(
                "INSERT OR IGNORE INTO publicacoes(conteudo_id, rede, chave_idem, status, agendado_para, atualizado_em) "
                "VALUES (?,?,?,?,?,?)", (conteudo_id, rede, chave_idem, "pendente", agendado_para, iso(self.relogio())))
            return cursor.rowcount == 1

    def publicacoes(self, onde="1=1", parametros=()):
        with self.conexao() as db:
            return [_decodificar(r) for r in db.execute(
                f"SELECT * FROM publicacoes WHERE {onde} ORDER BY agendado_para, id", parametros)]

    def publicacao(self, pub_id):
        with self.conexao() as db:
            return _decodificar(db.execute("SELECT * FROM publicacoes WHERE id=?", (pub_id,)).fetchone())

    def atualizar_publicacao(self, pub_id, **campos):
        campos["atualizado_em"] = iso(self.relogio())
        if "erro" in campos and campos["erro"]:
            campos["erro"] = redigir(campos["erro"], self.segredos)[:1000]
        sets = ", ".join(f"{k}=?" for k in campos)
        valores = [json.dumps(v) if isinstance(v, (list, dict)) else v for v in campos.values()]
        with self.conexao() as db:
            db.execute(f"UPDATE publicacoes SET {sets} WHERE id=?", (*valores, pub_id))

    def reservar(self, pub_id, de_status, para_status):
        """Troca de estado atômica: impede dois processos de publicarem o mesmo item."""
        with self.conexao() as db:
            cursor = db.execute("UPDATE publicacoes SET status=?, atualizado_em=? WHERE id=? AND status=?",
                                (para_status, iso(self.relogio()), pub_id, de_status))
            return cursor.rowcount == 1

    # ---- métricas -------------------------------------------------------------------
    def gravar_metricas(self, pub_id, dados):
        with self.conexao() as db:
            db.execute("INSERT INTO metricas(publicacao_id, coletado_em, dados) VALUES (?,?,?)",
                       (pub_id, iso(self.relogio()), json.dumps(dados)))

    def metricas_recentes(self):
        with self.conexao() as db:
            linhas = db.execute(
                "SELECT m.publicacao_id, m.dados, p.rede, c.formato, c.angulo FROM metricas m "
                "JOIN publicacoes p ON p.id=m.publicacao_id JOIN conteudos c ON c.id=p.conteudo_id "
                "WHERE m.id IN (SELECT MAX(id) FROM metricas GROUP BY publicacao_id)").fetchall()
        return [{**dict(r), "dados": json.loads(r["dados"])} for r in linhas]


def _decodificar(linha):
    if linha is None:
        return None
    item = dict(linha)
    for chave in ("brief", "midias", "fontes", "licencas", "motivos", "filhos"):
        if item.get(chave):
            try:
                item[chave] = json.loads(item[chave])
            except (TypeError, ValueError):
                pass
    return item
