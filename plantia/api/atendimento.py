"""Central de Atendimento: webhooks Meta, canal web e painel administrativo (/admin/atendimento)."""
import json
import logging
import os
import re
from time import time

from fastapi import APIRouter, Form, HTTPException, Query, Request
from starlette.background import BackgroundTasks
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response
from sqlalchemy import text

from plantia.central_atendimento import canais
from plantia.central_atendimento.nucleo import Entrada, mascarar
from plantia import atendimento_planet as planet
from plantia.api.commercial import _require
from plantia.database import get_engine

log = logging.getLogger("atendimento")
router = APIRouter()
CORPO_MAX = 256 * 1024


def _processar(entradas):
    atendente = planet.atendente()
    for entrada in entradas:
        try:
            resposta = atendente.responder(entrada)
            if resposta.texto and resposta.extra.get("mensagem"):
                conversa = atendente.armazem.conversa(entrada.canal, entrada.remetente)
                atendente.armazem.marcar_envio(resposta.extra["mensagem"],
                                               canais.enviar(entrada.canal, conversa["destino"], resposta.texto))
        except Exception as erro:  # uma mensagem com problema não pode derrubar o lote
            log.warning("atendimento: falha ao processar evento (%s)", type(erro).__name__)


def _verificar(request):
    desafio = canais.verificar_desafio(dict(request.query_params), os.getenv("ATD_META_VERIFY_TOKEN", ""))
    if desafio is None:
        return PlainTextResponse("Forbidden", 403)
    return PlainTextResponse(desafio)


async def _receber(request, extrator, tarefas):
    if (request.headers.get("content-length") or "0").isdigit() and int(request.headers["content-length"]) > CORPO_MAX:
        return PlainTextResponse("Too large", 413)
    corpo = await request.body()
    if len(corpo) > CORPO_MAX:
        return PlainTextResponse("Too large", 413)
    if not canais.assinatura_valida(corpo, request.headers.get("x-hub-signature-256", ""),
                                    os.getenv("ATD_META_APP_SECRET", "")):
        return PlainTextResponse("Forbidden", 403)
    try:
        entradas = extrator(json.loads(corpo))
    except (ValueError, AttributeError, TypeError):
        return PlainTextResponse("Bad request", 400)
    if entradas:
        tarefas.add_task(run_in_threadpool, _processar, entradas)
    return PlainTextResponse("EVENT_RECEIVED")


@router.get("/webhooks/meta")
@router.get("/webhooks/whatsapp")
def verificar(request: Request):
    return _verificar(request)


@router.post("/webhooks/meta")
async def meta(request: Request, tarefas: BackgroundTasks):
    return await _receber(request, canais.eventos_meta, tarefas)


@router.post("/webhooks/whatsapp")
async def whatsapp(request: Request, tarefas: BackgroundTasks):
    return await _receber(request, canais.eventos_whatsapp, tarefas)


@router.post("/api/atendimento/mensagem")
def web(request: Request, payload: dict):
    """Canal do aplicativo (conta logada) e do site (sessão anônima gerada pelo navegador).

    Não passa pelo medidor de consultas: conversar com o assistente não consome a franquia do cliente."""
    texto = str(payload.get("texto", ""))
    if not texto.strip() or len(texto) > 1000:
        raise HTTPException(400, "Invalid request")
    conta = request.state.account_id
    if conta:
        entrada = Entrada("app", f"conta:{conta}", texto, saudar=False)
    else:
        sessao = str(payload.get("sessao", ""))
        if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", sessao):
            raise HTTPException(400, "Invalid request")
        entrada = Entrada("web", sessao, texto)
    from plantia.i18n import locale_for
    resposta = planet.atendente(locale_for(request)).responder(entrada)
    return {"resposta": resposta.texto, "origem": resposta.origem,
            "humano": resposta.origem in ("escalado", "humano", "desligado")}


@router.get("/api/atendimento/historico")
def historico(request: Request):
    """Conversa do próprio cliente no app (somente a dele), com o texto já mascarado."""
    conta = request.state.account_id
    if not conta:
        raise HTTPException(401, "Sign in to continue")
    armazem = planet.armazem()
    contato = armazem.pseudonimo("app", f"conta:{conta}")
    with get_engine().connect() as db:
        linha = db.execute(text("SELECT id,estado FROM atd_conversas WHERE canal='app' AND contato=:c"),
                           {"c": contato}).first()
        mensagens = [] if not linha else db.execute(text("""SELECT id,autor,texto FROM (SELECT id,autor,texto
            FROM atd_mensagens WHERE conversa=:c ORDER BY id DESC LIMIT 40) ORDER BY id"""), {"c": linha[0]}).all()
    return {"estado": linha[1] if linha else "robo",
            "mensagens": [{"id": i, "autor": "cliente" if a == "cliente" else "equipe" if a == "equipe" else "assistente",
                           "texto": t} for i, a, t in mensagens]}


# ---------------- Painel administrativo ----------------

def _render(request, nome, **contexto):
    from plantia.api.routes import templates
    return templates.TemplateResponse(request, nome, contexto)


@router.get("/admin/atendimento")
def painel(request: Request, estado: str = "", pagina: int = Query(1, ge=1, le=500)):
    if estado not in ("", "robo", "humano", "resolvida"):
        raise HTTPException(400, "Invalid request")
    with get_engine().connect() as db:
        _, papel = _require(db, request)
        conversas = db.execute(text("""SELECT c.id,c.canal,c.contato,c.estado,c.atualizada,c.nao_lidas,
            (SELECT texto FROM atd_mensagens m WHERE m.conversa=c.id ORDER BY m.id DESC LIMIT 1) ultima
            FROM atd_conversas c WHERE (:e='' OR c.estado=:e) ORDER BY c.atualizada DESC LIMIT 41 OFFSET :o"""),
            {"e": estado, "o": (pagina - 1) * 40}).mappings().all()
        totais = dict(db.execute(text("SELECT estado,count(*) FROM atd_conversas GROUP BY estado")).all())
        uso = db.execute(text("SELECT * FROM atd_uso ORDER BY dia DESC LIMIT 14")).mappings().all()
    return _render(request, "atendimento_painel.html", editavel=papel == "admin", cfg=planet.armazem().config(),
                   conversas=conversas[:40], mais=len(conversas) > 40, pagina=pagina, estado=estado, totais=totais,
                   uso=uso, situacao=canais.situacao(), ia_disponivel=bool(os.getenv("GEMINI_API_KEY")),
                   itens_kb=len(planet.base().itens))


@router.post("/admin/atendimento/config")
def salvar(request: Request, ativo: bool = Form(False), ia_ativa: bool = Form(False),
           saudacao: str = Form(..., max_length=600), escalonamento: str = Form(..., max_length=600),
           fora_do_escopo: str = Form(..., max_length=600), instrucoes_extras: str = Form("", max_length=1500),
           limite_custo_dia_usd: float = Form(..., ge=0, le=50), max_ia_conversa: int = Form(..., ge=0, le=50),
           max_msgs_minuto: int = Form(..., ge=1, le=60), max_msgs_dia: int = Form(..., ge=1, le=1000),
           retencao_dias: int = Form(..., ge=7, le=730), retorno_robo_horas: int = Form(12, ge=0, le=720),
           messenger: bool = Form(False), instagram: bool = Form(False), whatsapp: bool = Form(False),
           web: bool = Form(False), app: bool = Form(False)):
    with get_engine().connect() as db:
        _require(db, request, write=True)
    planet.armazem().salvar_config(dict(
        ativo=ativo, ia_ativa=ia_ativa, saudacao=saudacao.strip(), escalonamento=escalonamento.strip(),
        fora_do_escopo=fora_do_escopo.strip(), instrucoes_extras=instrucoes_extras.strip(),
        limite_custo_dia_usd=limite_custo_dia_usd, max_ia_conversa=max_ia_conversa,
        max_msgs_minuto=max_msgs_minuto, max_msgs_dia=max_msgs_dia, retencao_dias=retencao_dias, retorno_robo_horas=retorno_robo_horas,
        canais={"messenger": messenger, "instagram": instagram, "whatsapp": whatsapp, "web": web, "app": app}))
    return RedirectResponse("/admin/atendimento", 303)


@router.get("/admin/atendimento/conversa/{cid}")
def conversa(request: Request, cid: int):
    with get_engine().begin() as db:
        _, papel = _require(db, request)
        linha = db.execute(text("SELECT id,canal,contato,estado,criada FROM atd_conversas WHERE id=:c"),
                           {"c": cid}).mappings().first()
        if not linha:
            raise HTTPException(404, "Not found")
        mensagens = db.execute(text("SELECT autor,texto,origem,envio,criada FROM atd_mensagens WHERE conversa=:c "
                                    "ORDER BY id DESC LIMIT 200"), {"c": cid}).mappings().all()
        db.execute(text("UPDATE atd_conversas SET nao_lidas=0 WHERE id=:c"), {"c": cid})
    return _render(request, "atendimento_conversa.html", conversa=linha, mensagens=list(reversed(mensagens)),
                   editavel=papel == "admin")


@router.post("/admin/atendimento/conversa/{cid}")
def agir(request: Request, cid: int, acao: str = Form(..., pattern="^(responder|robo|humano|resolvida)$"),
         texto: str = Form("", max_length=1900)):
    with get_engine().connect() as db:
        _require(db, request, write=True)
        linha = db.execute(text("SELECT canal,destino FROM atd_conversas WHERE id=:c"), {"c": cid}).first()
    if not linha:
        raise HTTPException(404, "Not found")
    armazem = planet.armazem()
    if acao == "responder":
        if not texto.strip():
            raise HTTPException(400, "Invalid request")
        envio = canais.enviar(linha[0], linha[1], texto.strip())
        armazem.registrar(cid, "equipe", mascarar(texto.strip()), "humano", envio)
        armazem.estado(cid, "humano")
    else:
        armazem.estado(cid, acao)
    return RedirectResponse(f"/admin/atendimento/conversa/{cid}", 303)


@router.post("/admin/atendimento/simular")
def simular(request: Request, texto: str = Form(..., min_length=1, max_length=1000)):
    """Simulador do painel: conversa real com o robô, sem enviar nada para redes sociais."""
    with get_engine().connect() as db:
        actor, _ = _require(db, request)
    resposta = planet.atendente().responder(Entrada("web", f"painel-{actor}-{int(time()) // 1800}", texto))
    return JSONResponse({"resposta": resposta.texto, "origem": resposta.origem})


@router.post("/admin/atendimento/expurgar")
def expurgar(request: Request):
    with get_engine().connect() as db:
        _require(db, request, write=True)
    armazem = planet.armazem()
    armazem.expurgar(armazem.config()["retencao_dias"])
    return Response(status_code=303, headers={"Location": "/admin/atendimento"})
