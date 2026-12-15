"""Conectores Meta (Messenger, Instagram Direct, WhatsApp Cloud API).

Envio real só com ATD_SEND_ENABLED=1 e token configurado; caso contrário a resposta
fica registrada como "rascunho" no painel e NADA sai do servidor.
"""
import hashlib
import hmac
import json
import logging
import os
import urllib.error
import urllib.request

log = logging.getLogger("atendimento")


def graph_version():
    return os.getenv("ATD_GRAPH_VERSION", "v26.0").strip() or "v26.0"


def verificar_desafio(params, token_esperado):
    """GET de verificação do webhook. Retorna o challenge ou None."""
    if (token_esperado and params.get("hub.mode") == "subscribe"
            and hmac.compare_digest(params.get("hub.verify_token", "").encode(), token_esperado.encode())):
        desafio = params.get("hub.challenge", "")
        return desafio if desafio.isascii() and desafio.isalnum() else None
    return None


def assinatura_valida(corpo: bytes, cabecalho: str, segredo: str) -> bool:
    if not segredo or not cabecalho or not cabecalho.startswith("sha256="):
        return False
    esperado = hmac.new(segredo.encode(), corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperado.encode(), cabecalho[7:].encode())


def eventos_meta(dados):
    """Extrai mensagens de texto de webhooks Messenger (object=page) e Instagram (object=instagram)."""
    from plantia.central_atendimento.nucleo import Entrada
    canal = {"page": "messenger", "instagram": "instagram"}.get(dados.get("object"))
    if not canal:
        return []
    saida = []
    for entrada in dados.get("entry") or []:
        for evento in entrada.get("messaging") or []:
            mensagem = evento.get("message") or {}
            remetente = (evento.get("sender") or {}).get("id")
            if not remetente or not mensagem or mensagem.get("is_echo"):
                continue  # ecos das nossas próprias mensagens, leituras e entregas
            texto = mensagem.get("text") or (mensagem.get("quick_reply") or {}).get("payload") or ""
            saida.append(Entrada(canal, str(remetente), texto, str(mensagem.get("mid") or "")))
        for evento in entrada.get("messaging") or []:
            postback = evento.get("postback")
            remetente = (evento.get("sender") or {}).get("id")
            if postback and remetente:
                saida.append(Entrada(canal, str(remetente), postback.get("title") or postback.get("payload") or "",
                                     str(postback.get("mid") or "")))
    return saida


def eventos_whatsapp(dados):
    from plantia.central_atendimento.nucleo import Entrada
    if dados.get("object") != "whatsapp_business_account":
        return []
    saida = []
    for entrada in dados.get("entry") or []:
        for mudanca in entrada.get("changes") or []:
            valor = mudanca.get("value") or {}
            for mensagem in valor.get("messages") or []:
                texto = ((mensagem.get("text") or {}).get("body")
                         or ((mensagem.get("button") or {}).get("text")) or "")
                if mensagem.get("from"):
                    saida.append(Entrada("whatsapp", str(mensagem["from"]), texto, str(mensagem.get("id") or "")))
    return saida


def envio_habilitado():
    return os.getenv("ATD_SEND_ENABLED", "0") == "1"


def _post(url, token, corpo):
    pedido = urllib.request.Request(url, json.dumps(corpo).encode(), method="POST", headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(pedido, timeout=10) as resposta:
            return "enviada" if 200 <= resposta.status < 300 else f"falha:{resposta.status}"
    except urllib.error.HTTPError as erro:
        log.warning("atendimento: envio recusado (%s)", erro.code)
        return f"falha:{erro.code}"
    except Exception as erro:
        log.warning("atendimento: envio indisponível (%s)", type(erro).__name__)
        return "falha:rede"


def enviar(canal, destino, texto):
    """Retorna o estado do envio: enviada | rascunho | sem-credencial | falha:<motivo>."""
    if canal in ("web", "app"):
        return "entregue"
    if not envio_habilitado():
        return "rascunho"
    texto = texto[:1900]
    if canal in ("messenger", "instagram"):
        token = os.getenv("ATD_META_PAGE_TOKEN", "")
        if not token:
            return "sem-credencial"
        return _post(f"https://graph.facebook.com/{graph_version()}/me/messages", token, {
            "recipient": {"id": destino}, "messaging_type": "RESPONSE", "message": {"text": texto}})
    if canal == "whatsapp":
        token, telefone = os.getenv("ATD_WHATSAPP_TOKEN", ""), os.getenv("ATD_WHATSAPP_PHONE_ID", "")
        if not token or not telefone:
            return "sem-credencial"
        return _post(f"https://graph.facebook.com/{graph_version()}/{telefone}/messages", token, {
            "messaging_product": "whatsapp", "to": destino, "type": "text", "text": {"body": texto}})
    return "canal-desconhecido"


def situacao():
    """Diagnóstico honesto para o painel (sem revelar segredos)."""
    meta = bool(os.getenv("ATD_META_APP_SECRET")) and bool(os.getenv("ATD_META_VERIFY_TOKEN"))
    return {
        "envio_real": envio_habilitado(),
        "messenger_instagram_webhook": meta,
        "messenger_instagram_envio": bool(os.getenv("ATD_META_PAGE_TOKEN")),
        "whatsapp_webhook": meta,
        "whatsapp_envio": bool(os.getenv("ATD_WHATSAPP_TOKEN")) and bool(os.getenv("ATD_WHATSAPP_PHONE_ID")),
        "versao_graph": graph_version(),
    }
