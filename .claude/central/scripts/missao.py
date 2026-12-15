#!/usr/bin/env python3
"""Quadro de missões da central de agentes (coordenação entre os 50 agentes).

Guarda, por projeto, em .claude/missoes/quadro.db (SQLite, fora do git):
fila de tarefas, responsáveis, dependências, estados, travas de arquivos, tentativas,
consumo de tokens, notas entre agentes, decisões e cache de pesquisas.
Relatórios em Markdown (versionáveis) vão para .claude/missoes/<missao>.md.

Só biblioteca padrão. Uso: missao.py <comando> --help
Códigos de saída: 0 ok · 1 erro de uso · 3 limite de orçamento · 4 limite de agentes simultâneos
5 conflito de trava de arquivo · 6 aguardando aprovação humana · 7 dependências não concluídas
"""
import argparse, datetime as dt, json, os, re, sqlite3, sys, unicodedata

ESTADOS = ("pendente", "aguardando_aprovacao", "em_execucao", "concluida", "falhou", "bloqueada", "cancelada")
TERMINAIS = ("concluida", "falhou", "cancelada")
# Estimativa grosseira de tokens por tarefa (entrada + saída), usada só para prever consumo antes de missões.
TOKENS_POR_TAREFA = {"haiku": 15000, "sonnet": 40000, "opus": 60000, "inherit": 40000}


def raiz_projeto():
    r = os.environ.get("CLAUDE_PROJECT_DIR") or os.environ.get("CENTRAL_PROJETO")
    if r:
        return os.path.abspath(r)
    d = os.getcwd()
    while True:
        if os.path.isdir(os.path.join(d, ".git")) or os.path.isdir(os.path.join(d, ".claude")):
            return d
        pai = os.path.dirname(d)
        if pai == d:
            return os.getcwd()
        d = pai


RAIZ = raiz_projeto()
DIR = os.environ.get("CENTRAL_MISSOES_DIR") or os.path.join(RAIZ, ".claude", "missoes")


def agora():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def conectar():
    os.makedirs(DIR, exist_ok=True)
    gi = os.path.join(DIR, ".gitignore")
    if not os.path.exists(gi):
        with open(gi, "w", encoding="utf-8") as f:
            f.write("quadro.db*\n")
    db = sqlite3.connect(os.path.join(DIR, "quadro.db"), timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS missoes (id TEXT PRIMARY KEY, titulo TEXT NOT NULL, projeto TEXT NOT NULL, estado TEXT NOT NULL DEFAULT 'ativa',
      max_agentes INTEGER NOT NULL, orcamento_tokens INTEGER NOT NULL, max_tentativas INTEGER NOT NULL, criada TEXT NOT NULL, atualizada TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS tarefas (id INTEGER PRIMARY KEY AUTOINCREMENT, missao TEXT NOT NULL REFERENCES missoes(id), titulo TEXT NOT NULL,
      chave TEXT NOT NULL, agente TEXT NOT NULL, estado TEXT NOT NULL, requer_aprovacao INTEGER NOT NULL DEFAULT 0, aprovado_por TEXT,
      criterio TEXT, arquivos TEXT NOT NULL DEFAULT '[]', tentativas INTEGER NOT NULL DEFAULT 0, estimativa_tokens INTEGER NOT NULL DEFAULT 0,
      tokens_usados INTEGER NOT NULL DEFAULT 0, resultado TEXT, erro TEXT, lease_ate TEXT, inicio TEXT, fim TEXT, criada TEXT NOT NULL,
      UNIQUE (missao, agente, chave));
    CREATE TABLE IF NOT EXISTS dependencias (tarefa INTEGER NOT NULL REFERENCES tarefas(id), depende_de INTEGER NOT NULL REFERENCES tarefas(id), PRIMARY KEY (tarefa, depende_de));
    CREATE TABLE IF NOT EXISTS travas (caminho TEXT PRIMARY KEY, tarefa INTEGER NOT NULL REFERENCES tarefas(id), missao TEXT NOT NULL, desde TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS eventos (id INTEGER PRIMARY KEY AUTOINCREMENT, missao TEXT NOT NULL, tarefa INTEGER, tipo TEXT NOT NULL,
      autor TEXT NOT NULL, para TEXT, texto TEXT NOT NULL, criado TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS cache (chave TEXT PRIMARY KEY, valor TEXT NOT NULL, criado TEXT NOT NULL, expira TEXT NOT NULL);
    """)
    return db


def falha(msg, rc=1):
    print(f"ERRO: {msg}", file=sys.stderr)
    sys.exit(rc)


def normalizar(texto):
    t = unicodedata.normalize("NFKD", texto.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def caminho_relativo(p):
    """Trava só caminhos dentro do projeto, normalizados (evita duas grafias do mesmo arquivo)."""
    absoluto = os.path.realpath(os.path.join(RAIZ, p))
    raiz = os.path.realpath(RAIZ)
    if absoluto != raiz and not absoluto.startswith(raiz + os.sep):
        falha(f"arquivo fora do projeto não pode ser travado: {p}")
    return os.path.relpath(absoluto, raiz).replace(os.sep, "/")


def evento(db, missao, tipo, autor, texto, tarefa=None, para=None):
    db.execute("INSERT INTO eventos (missao, tarefa, tipo, autor, para, texto, criado) VALUES (?,?,?,?,?,?,?)",
               (missao, tarefa, tipo, autor, para, texto, agora()))
    db.execute("UPDATE missoes SET atualizada=? WHERE id=?", (agora(), missao))


def missao_de(db, mid):
    m = db.execute("SELECT * FROM missoes WHERE id=?", (mid,)).fetchone()
    if not m:
        falha(f"missão não encontrada: {mid}")
    return m


def tarefa_de(db, tid):
    t = db.execute("SELECT * FROM tarefas WHERE id=?", (int(str(tid).lstrip("Tt-")),)).fetchone()
    if not t:
        falha(f"tarefa não encontrada: {tid}")
    return t


def agentes_disponiveis():
    d = os.path.join(RAIZ, ".claude", "agents")
    return {f[:-3] for f in os.listdir(d) if f.endswith(".md")} if os.path.isdir(d) else set()


def consumo(db, mid):
    r = db.execute("SELECT COALESCE(SUM(tokens_usados),0) u, COALESCE(SUM(CASE WHEN estado='em_execucao' THEN estimativa_tokens ELSE 0 END),0) r FROM tarefas WHERE missao=?", (mid,)).fetchone()
    return r["u"], r["r"]


def deps_concluidas(db, tid):
    return db.execute("SELECT COUNT(*) FROM dependencias d JOIN tarefas t ON t.id=d.depende_de WHERE d.tarefa=? AND t.estado!='concluida'", (tid,)).fetchone()[0] == 0


def bloquear_dependentes(db, tid, missao, motivo):
    fila = [tid]
    while fila:
        atual = fila.pop()
        for r in db.execute("SELECT t.id FROM dependencias d JOIN tarefas t ON t.id=d.tarefa WHERE d.depende_de=? AND t.estado IN ('pendente','aguardando_aprovacao')", (atual,)).fetchall():
            db.execute("UPDATE tarefas SET estado='bloqueada', erro=? WHERE id=?", (motivo, r["id"]))
            evento(db, missao, "bloqueio", "quadro", motivo, tarefa=r["id"])
            fila.append(r["id"])


def soltar_travas(db, tid):
    db.execute("DELETE FROM travas WHERE tarefa=?", (tid,))


def linha(t):
    return f"T{t['id']:<4} {t['estado']:<21} {t['agente']:<36} {t['titulo']}"


# ---------------------------------------------------------------- comandos
def c_nova(db, a):
    if a.max_agentes < 1 or a.max_agentes > 50:
        falha("--max-agentes deve ficar entre 1 e 50")
    mid = f"M-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}-{os.urandom(2).hex()}"
    db.execute("INSERT INTO missoes VALUES (?,?,?,?,?,?,?,?,?)",
               (mid, a.titulo, a.projeto or os.path.basename(RAIZ), "ativa", a.max_agentes, a.orcamento_tokens, a.max_tentativas, agora(), agora()))
    evento(db, mid, "criacao", a.por, f"Missão criada: {a.titulo} (até {a.max_agentes} agentes simultâneos, orçamento {a.orcamento_tokens} tokens)")
    print(mid)


def c_tarefa(db, a):
    m = missao_de(db, a.missao)
    if m["estado"] != "ativa":
        falha(f"missão {m['id']} está {m['estado']}")
    conhecidos = agentes_disponiveis()
    if not a.sem_validar_agente and a.agente not in conhecidos:
        falha(f"agente desconhecido: {a.agente} (não existe .claude/agents/{a.agente}.md)")
    chave = normalizar(a.titulo)
    existente = db.execute("SELECT * FROM tarefas WHERE missao=? AND agente=? AND chave=?", (m["id"], a.agente, chave)).fetchone()
    if existente:
        print(f"T{existente['id']} (já existia: tarefa duplicada não foi criada)")
        return
    deps = [tarefa_de(db, d) for d in (a.depende.split(",") if a.depende else []) if d.strip()]
    for d in deps:
        if d["missao"] != m["id"]:
            falha(f"dependência T{d['id']} é de outra missão")
    arquivos = sorted({caminho_relativo(p.strip()) for p in (a.arquivos.split(",") if a.arquivos else []) if p.strip()})
    db.execute("BEGIN IMMEDIATE")
    cur = db.execute("INSERT INTO tarefas (missao, titulo, chave, agente, estado, requer_aprovacao, criterio, arquivos, estimativa_tokens, criada) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (m["id"], a.titulo, chave, a.agente, "aguardando_aprovacao" if a.aprovacao else "pendente", int(a.aprovacao), a.criterio,
                      json.dumps(arquivos, ensure_ascii=False), a.estimativa, agora()))
    tid = cur.lastrowid
    for d in deps:
        db.execute("INSERT INTO dependencias VALUES (?,?)", (tid, d["id"]))
    evento(db, m["id"], "tarefa", a.por, f"T{tid} → {a.agente}: {a.titulo}", tarefa=tid)
    db.execute("COMMIT")
    print(f"T{tid}")


def c_prontas(db, a):
    m = missao_de(db, a.missao)
    rodando = db.execute("SELECT COUNT(*) FROM tarefas WHERE missao=? AND estado='em_execucao'", (m["id"],)).fetchone()[0]
    vagas = max(0, m["max_agentes"] - rodando)
    prontas = [t for t in db.execute("SELECT * FROM tarefas WHERE missao=? AND estado='pendente' ORDER BY id", (m["id"],)).fetchall() if deps_concluidas(db, t["id"])]
    ocupados = {r["caminho"] for r in db.execute("SELECT caminho FROM travas").fetchall()}
    sel, reservados = [], set()
    for t in prontas:
        arq = set(json.loads(t["arquivos"]))
        if arq & (ocupados | reservados):
            continue  # mesmo arquivo de outra tarefa: espera (sem edição simultânea)
        sel.append(t)
        reservados |= arq
        if len(sel) >= vagas:
            break
    if a.json:
        print(json.dumps([{"tarefa": f"T{t['id']}", "agente": t["agente"], "titulo": t["titulo"], "arquivos": json.loads(t["arquivos"])} for t in sel], ensure_ascii=False))
        return
    print(f"vagas: {vagas} de {m['max_agentes']} · em execução: {rodando}")
    for t in sel:
        print(linha(t))
    aguard = db.execute("SELECT * FROM tarefas WHERE missao=? AND estado='aguardando_aprovacao'", (m["id"],)).fetchall()
    for t in aguard:
        print(linha(t) + "  ← precisa de aprovação humana")


def c_iniciar(db, a):
    db.execute("BEGIN IMMEDIATE")
    t = tarefa_de(db, a.tarefa)
    m = missao_de(db, t["missao"])
    def sair(msg, rc):
        db.execute("ROLLBACK")
        falha(msg, rc)
    if m["estado"] == "limite":
        sair(f"missão {m['id']} parada por limite de orçamento (peça ao proprietário para ampliar)", 3)
    if m["estado"] != "ativa":
        sair(f"missão {m['id']} está {m['estado']}", 1)
    if t["estado"] not in ("pendente", "aguardando_aprovacao"):
        sair(f"T{t['id']} está {t['estado']}", 1)
    if not deps_concluidas(db, t["id"]):
        sair(f"T{t['id']} tem dependências não concluídas", 7)
    if t["estado"] == "aguardando_aprovacao":
        sair(f"T{t['id']} aguarda aprovação humana", 6)
    usados, reservados = consumo(db, m["id"])
    if usados + reservados + t["estimativa_tokens"] > m["orcamento_tokens"]:
        db.execute("UPDATE missoes SET estado='limite' WHERE id=?", (m["id"],))
        evento(db, m["id"], "limite", "quadro", f"Orçamento de {m['orcamento_tokens']} tokens atingido (usados {usados}, reservados {reservados}, pedido {t['estimativa_tokens']}). Missão parada com segurança.")
        db.execute("COMMIT")
        falha("orçamento de tokens da missão atingido: missão parada (peça ao proprietário para ampliar)", 3)
    rodando = db.execute("SELECT COUNT(*) FROM tarefas WHERE missao=? AND estado='em_execucao'", (m["id"],)).fetchone()[0]
    if rodando >= m["max_agentes"]:
        sair(f"limite de {m['max_agentes']} agentes simultâneos atingido", 4)
    for p in json.loads(t["arquivos"]):
        dono = db.execute("SELECT tarefa FROM travas WHERE caminho=?", (p,)).fetchone()
        if dono and dono["tarefa"] != t["id"]:
            sair(f"{p} está travado pela tarefa T{dono['tarefa']}", 5)
    for p in json.loads(t["arquivos"]):
        db.execute("INSERT OR REPLACE INTO travas VALUES (?,?,?,?)", (p, t["id"], m["id"], agora()))
    lease = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=a.lease_min)).replace(microsecond=0).isoformat()
    db.execute("UPDATE tarefas SET estado='em_execucao', tentativas=tentativas+1, inicio=?, lease_ate=?, erro=NULL WHERE id=?", (agora(), lease, t["id"]))
    evento(db, m["id"], "inicio", t["agente"], f"T{t['id']} iniciada (tentativa {t['tentativas'] + 1})", tarefa=t["id"])
    db.execute("COMMIT")
    print(f"T{t['id']} em execução por {t['agente']} até {lease}")


def c_concluir(db, a):
    db.execute("BEGIN IMMEDIATE")
    t = tarefa_de(db, a.tarefa)
    if t["estado"] != "em_execucao":
        db.execute("ROLLBACK")
        falha(f"T{t['id']} não está em execução ({t['estado']})")
    resultado = a.resultado if not a.arquivo_resultado else open(a.arquivo_resultado, encoding="utf-8").read()
    db.execute("UPDATE tarefas SET estado='concluida', resultado=?, tokens_usados=tokens_usados+?, fim=?, lease_ate=NULL WHERE id=?", (resultado, a.tokens, agora(), t["id"]))
    soltar_travas(db, t["id"])
    evento(db, t["missao"], "conclusao", t["agente"], f"T{t['id']} concluída ({a.tokens} tokens)", tarefa=t["id"])
    db.execute("COMMIT")
    print(f"T{t['id']} concluída")


def c_falhar(db, a):
    db.execute("BEGIN IMMEDIATE")
    t = tarefa_de(db, a.tarefa)
    m = missao_de(db, t["missao"])
    if t["estado"] != "em_execucao":
        db.execute("ROLLBACK")
        falha(f"T{t['id']} não está em execução ({t['estado']})")
    soltar_travas(db, t["id"])
    novo = "pendente" if (not a.definitivo and t["tentativas"] < m["max_tentativas"]) else "falhou"
    db.execute("UPDATE tarefas SET estado=?, erro=?, tokens_usados=tokens_usados+?, lease_ate=NULL, fim=? WHERE id=?",
               (novo, a.erro, a.tokens, agora() if novo == "falhou" else None, t["id"]))
    evento(db, m["id"], "falha", t["agente"], f"T{t['id']} falhou (tentativa {t['tentativas']}/{m['max_tentativas']}): {a.erro}", tarefa=t["id"])
    if novo == "falhou":
        bloquear_dependentes(db, t["id"], m["id"], f"depende de T{t['id']}, que falhou")
    db.execute("COMMIT")
    print(f"T{t['id']} → {novo}")


def c_aprovar(db, a):
    t = tarefa_de(db, a.tarefa)
    if t["estado"] != "aguardando_aprovacao":
        falha(f"T{t['id']} não aguarda aprovação ({t['estado']})")
    # Defesa em profundidade: aprovação só num terminal interativo, com o número da tarefa digitado.
    # Agentes rodam comandos sem terminal (sem TTY). CENTRAL_APROVACAO_SEM_TTY=1 existe só para os testes automatizados.
    if os.environ.get("CENTRAL_APROVACAO_SEM_TTY") != "1":
        if not sys.stdin.isatty():
            falha("a aprovação só pode ser feita pelo proprietário, num terminal interativo")
        print(f"T{t['id']}: {t['titulo']} (agente {t['agente']})")
        if input(f"Digite {t['id']} para aprovar: ").strip() != str(t["id"]):
            falha("aprovação cancelada")
    db.execute("UPDATE tarefas SET estado='pendente', aprovado_por=? WHERE id=?", (a.por, t["id"]))
    evento(db, t["missao"], "aprovacao", a.por, f"T{t['id']} aprovada por {a.por}", tarefa=t["id"])
    print(f"T{t['id']} aprovada")


def c_cancelar(db, a):
    t = tarefa_de(db, a.tarefa)
    if t["estado"] in TERMINAIS:
        falha(f"T{t['id']} já está {t['estado']}")
    soltar_travas(db, t["id"])
    db.execute("UPDATE tarefas SET estado='cancelada', erro=?, fim=? WHERE id=?", (a.motivo, agora(), t["id"]))
    evento(db, t["missao"], "cancelamento", a.por, f"T{t['id']} cancelada: {a.motivo}", tarefa=t["id"])
    bloquear_dependentes(db, t["id"], t["missao"], f"depende de T{t['id']}, cancelada")
    print(f"T{t['id']} cancelada")


def c_recuperar(db, a):
    m = missao_de(db, a.missao)
    db.execute("BEGIN IMMEDIATE")
    n = 0
    for t in db.execute("SELECT * FROM tarefas WHERE missao=? AND estado='em_execucao' AND lease_ate <= ?", (m["id"], agora())).fetchall():
        soltar_travas(db, t["id"])
        db.execute("UPDATE tarefas SET estado='pendente', lease_ate=NULL, erro='interrompida: prazo de execução vencido' WHERE id=?", (t["id"],))
        evento(db, m["id"], "recuperacao", "quadro", f"T{t['id']} interrompida (prazo vencido) voltou para a fila", tarefa=t["id"])
        n += 1
    if a.retomar and m["estado"] in ("limite", "interrompida"):
        db.execute("UPDATE missoes SET estado='ativa' WHERE id=?", (m["id"],))
        evento(db, m["id"], "retomada", a.por, "Missão retomada")
    db.execute("COMMIT")
    print(f"{n} tarefa(s) recuperada(s)")


def c_nota(db, a):
    missao_de(db, a.missao)
    evento(db, a.missao, "nota", a.de, a.texto, para=a.para)
    print("nota registrada")


def c_decisao(db, a):
    missao_de(db, a.missao)
    evento(db, a.missao, "decisao", a.por, a.texto)
    print("decisão registrada")


def c_notas(db, a):
    missao_de(db, a.missao)
    q = "SELECT * FROM eventos WHERE missao=? AND tipo IN ('nota','decisao')"
    args = [a.missao]
    if a.para:
        q += " AND (para IS NULL OR para=?)"
        args.append(a.para)
    for e in db.execute(q + " ORDER BY id", args).fetchall():
        print(f"[{e['criado']}] {e['tipo']} {e['autor']}{' → ' + e['para'] if e['para'] else ''}: {e['texto']}")


def c_mostrar(db, a):
    t = tarefa_de(db, a.tarefa)
    deps = [f"T{r['depende_de']}" for r in db.execute("SELECT depende_de FROM dependencias WHERE tarefa=?", (t["id"],))]
    d = {k: t[k] for k in t.keys() if k not in ("chave",)}
    d["arquivos"] = json.loads(t["arquivos"])
    d["dependencias"] = deps
    print(json.dumps(d, ensure_ascii=False, indent=1))


def resumo(db, mid):
    m = missao_de(db, mid)
    ts = db.execute("SELECT * FROM tarefas WHERE missao=? ORDER BY id", (mid,)).fetchall()
    usados, reservados = consumo(db, mid)
    cont = {e: sum(1 for t in ts if t["estado"] == e) for e in ESTADOS}
    return m, ts, usados, reservados, cont


def c_estado(db, a):
    m, ts, usados, reservados, cont = resumo(db, a.missao)
    if a.json:
        print(json.dumps({"missao": dict(m), "contagem": cont, "tokens_usados": usados, "tokens_reservados": reservados,
                          "tarefas": [{"id": f"T{t['id']}", "agente": t["agente"], "estado": t["estado"], "titulo": t["titulo"]} for t in ts]}, ensure_ascii=False))
        return
    print(f"{m['id']} · {m['titulo']} · projeto {m['projeto']} · {m['estado']}")
    print(f"tokens: {usados} usados + {reservados} reservados de {m['orcamento_tokens']} · agentes simultâneos até {m['max_agentes']}")
    print(" · ".join(f"{k}: {v}" for k, v in cont.items() if v))
    for t in ts:
        print(linha(t))


def c_relatorio(db, a):
    m, ts, usados, reservados, cont = resumo(db, a.missao)
    ev = db.execute("SELECT * FROM eventos WHERE missao=? ORDER BY id", (m["id"],)).fetchall()
    agentes = sorted({t["agente"] for t in ts})
    out = [f"# Missão {m['id']} — {m['titulo']}", "", f"- Projeto: {m['projeto']} · Estado: **{m['estado']}** · Criada: {m['criada']}",
           f"- Agentes envolvidos ({len(agentes)}): {', '.join(agentes) or '—'}",
           f"- Tokens: {usados} usados de {m['orcamento_tokens']} (registrados pelos agentes; estimativa, não fatura)",
           f"- Tarefas: " + " · ".join(f"{k} {v}" for k, v in cont.items() if v), "", "## Tarefas", "",
           "| Tarefa | Agente | Estado | Tentativas | Tokens | Título |", "|---|---|---|---|---|---|"]
    out += [f"| T{t['id']} | {t['agente']} | {t['estado']} | {t['tentativas']} | {t['tokens_usados']} | {t['titulo']} |" for t in ts]
    out += ["", "## Resultados", ""]
    for t in ts:
        if t["resultado"] or t["erro"]:
            out += [f"### T{t['id']} · {t['agente']}", "", (t["resultado"] or f"Erro: {t['erro']}").strip(), ""]
    out += ["## Decisões e notas", ""]
    out += [f"- {e['criado']} · {e['tipo']} · {e['autor']}{' → ' + e['para'] if e['para'] else ''}: {e['texto']}" for e in ev if e["tipo"] in ("nota", "decisao", "aprovacao", "limite", "retomada")]
    out += ["", "## Histórico completo", ""] + [f"- {e['criado']} · {e['tipo']} · {e['texto']}" for e in ev]
    caminho = os.path.join(DIR, f"{m['id']}.md")
    with open(caminho, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    print(os.path.relpath(caminho, RAIZ))


def c_listar(db, a):
    for m in db.execute("SELECT * FROM missoes ORDER BY criada DESC LIMIT ?", (a.limite,)).fetchall():
        print(f"{m['id']}  {m['estado']:<11} {m['titulo']}")


def c_encerrar(db, a):
    m = missao_de(db, a.missao)
    abertas = db.execute("SELECT COUNT(*) FROM tarefas WHERE missao=? AND estado='em_execucao'", (m["id"],)).fetchone()[0]
    if abertas and a.estado == "concluida":
        falha(f"{abertas} tarefa(s) ainda em execução")
    db.execute("DELETE FROM travas WHERE missao=?", (m["id"],))
    db.execute("UPDATE missoes SET estado=? WHERE id=?", (a.estado, m["id"]))
    evento(db, m["id"], "encerramento", a.por, f"Missão {a.estado}")
    print(f"{m['id']} {a.estado}")


def c_travas(db, a):
    for r in db.execute("SELECT * FROM travas ORDER BY caminho").fetchall():
        print(f"{r['caminho']}  ← T{r['tarefa']} ({r['missao']})")


def c_cache(db, a):
    if a.acao == "guardar":
        exp = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=a.dias)).replace(microsecond=0).isoformat()
        db.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?,?)", (normalizar(a.chave), a.valor or "", agora(), exp))
        print("guardado")
        return
    r = db.execute("SELECT * FROM cache WHERE chave=? AND expira > ?", (normalizar(a.chave), agora())).fetchone()
    if not r:
        sys.exit(2)  # sem cache válido
    print(r["valor"])


def c_estimar(db, a):
    """Prevê consumo de tokens antes de uma missão extensa (estimativa grosseira, não fatura)."""
    modelos = {}
    for item in a.agentes.split(","):
        item = item.strip()
        if not item:
            continue
        nome, _, qtd = item.partition(":")
        modelos[nome] = modelos.get(nome, 0) + int(qtd or 1)
    total = sum(TOKENS_POR_TAREFA.get(k, 40000) * v for k, v in modelos.items())
    print(json.dumps({"tarefas_por_modelo": modelos, "tokens_estimados": total,
                      "observacao": "média por tarefa: haiku 15 mil, sonnet 40 mil, opus 60 mil tokens; ajuste pelo consumo real registrado"}, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser(prog="missao", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    x = s.add_parser("nova", help="cria uma missão"); x.add_argument("titulo"); x.add_argument("--projeto"); x.add_argument("--max-agentes", type=int, default=5)
    x.add_argument("--orcamento-tokens", type=int, default=400000); x.add_argument("--max-tentativas", type=int, default=2); x.add_argument("--por", default="diretor-geral-operacoes"); x.set_defaults(f=c_nova)
    x = s.add_parser("tarefa", help="adiciona tarefa"); x.add_argument("missao"); x.add_argument("titulo"); x.add_argument("--agente", required=True)
    x.add_argument("--depende", default=""); x.add_argument("--arquivos", default=""); x.add_argument("--estimativa", type=int, default=40000)
    x.add_argument("--criterio", default=""); x.add_argument("--aprovacao", action="store_true", help="exige aprovação humana antes de iniciar")
    x.add_argument("--sem-validar-agente", action="store_true"); x.add_argument("--por", default="diretor-geral-operacoes"); x.set_defaults(f=c_tarefa)
    x = s.add_parser("prontas", help="tarefas que podem começar agora"); x.add_argument("missao"); x.add_argument("--json", action="store_true"); x.set_defaults(f=c_prontas)
    x = s.add_parser("iniciar"); x.add_argument("tarefa"); x.add_argument("--lease-min", type=int, default=90); x.set_defaults(f=c_iniciar)
    x = s.add_parser("concluir"); x.add_argument("tarefa"); x.add_argument("--resultado", default=""); x.add_argument("--arquivo-resultado"); x.add_argument("--tokens", type=int, default=0); x.set_defaults(f=c_concluir)
    x = s.add_parser("falhar"); x.add_argument("tarefa"); x.add_argument("--erro", required=True); x.add_argument("--tokens", type=int, default=0); x.add_argument("--definitivo", action="store_true"); x.set_defaults(f=c_falhar)
    x = s.add_parser("aprovar", help="SÓ O PROPRIETÁRIO: libera tarefa que exige aprovação"); x.add_argument("tarefa"); x.add_argument("--por", required=True); x.set_defaults(f=c_aprovar)
    x = s.add_parser("cancelar"); x.add_argument("tarefa"); x.add_argument("--motivo", required=True); x.add_argument("--por", default="diretor-geral-operacoes"); x.set_defaults(f=c_cancelar)
    x = s.add_parser("recuperar", help="devolve à fila tarefas interrompidas"); x.add_argument("missao"); x.add_argument("--retomar", action="store_true"); x.add_argument("--por", default="diretor-geral-operacoes"); x.set_defaults(f=c_recuperar)
    x = s.add_parser("nota"); x.add_argument("missao"); x.add_argument("texto"); x.add_argument("--de", required=True); x.add_argument("--para"); x.set_defaults(f=c_nota)
    x = s.add_parser("decisao"); x.add_argument("missao"); x.add_argument("texto"); x.add_argument("--por", required=True); x.set_defaults(f=c_decisao)
    x = s.add_parser("notas"); x.add_argument("missao"); x.add_argument("--para"); x.set_defaults(f=c_notas)
    x = s.add_parser("mostrar"); x.add_argument("tarefa"); x.set_defaults(f=c_mostrar)
    x = s.add_parser("estado"); x.add_argument("missao"); x.add_argument("--json", action="store_true"); x.set_defaults(f=c_estado)
    x = s.add_parser("relatorio"); x.add_argument("missao"); x.set_defaults(f=c_relatorio)
    x = s.add_parser("listar"); x.add_argument("--limite", type=int, default=20); x.set_defaults(f=c_listar)
    x = s.add_parser("encerrar"); x.add_argument("missao"); x.add_argument("--estado", choices=["concluida", "interrompida"], default="concluida"); x.add_argument("--por", default="diretor-geral-operacoes"); x.set_defaults(f=c_encerrar)
    x = s.add_parser("travas"); x.set_defaults(f=c_travas)
    x = s.add_parser("cache"); x.add_argument("acao", choices=["ler", "guardar"]); x.add_argument("chave"); x.add_argument("valor", nargs="?"); x.add_argument("--dias", type=int, default=7); x.set_defaults(f=c_cache)
    x = s.add_parser("estimar", help="prevê tokens: --agentes opus:2,sonnet:5"); x.add_argument("--agentes", required=True); x.set_defaults(f=c_estimar)
    a = p.parse_args()
    a.f(conectar(), a)


if __name__ == "__main__":
    main()
