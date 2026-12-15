"""Ligação do núcleo reutilizável `atendimento` com o PLANET-IA (dados oficiais, preços e IA existente)."""
import os
from functools import lru_cache
from pathlib import Path

from plantia.central_atendimento import Armazem, Atendente
from plantia.central_atendimento.nucleo import BaseConhecimento
from plantia import support
from plantia.database import get_engine

DADOS = Path(__file__).parent / "data"
KB = DADOS / "atendimento_kb.pt-BR.json"


def idiomas():
    """Idiomas com base de conhecimento publicada (pt-BR primeiro; os demais entram ao criar o arquivo)."""
    return {caminho.stem.split(".", 1)[1] for caminho in DADOS.glob("atendimento_kb.*.json")}
NOMES = {"plus_monthly": "Plus mensal", "plus_annual": "Plus anual",
         "monthly": "Premium mensal", "annual": "Premium anual"}


def _precos():
    from plantia import markets
    try:
        with get_engine().connect() as db:
            linhas = markets.prices(db, "BR")
    except Exception:
        linhas = []
    itens = ["• Gratuito: R$ 0, sem cartão"]
    for linha in linhas:
        valor = f"{linha['amount'] / 100:.2f}".replace(".", ",")
        itens.append(f"• {NOMES.get(linha['plan'], linha['plan'])}: R$ {valor}")
    return "\n".join(itens) + "\n(Condições promocionais vigentes, quando houver, aparecem na tela de planos do app.)"


def marcadores():
    app = os.getenv("PLANET_PUBLIC_ORIGIN", "https://app-planet.meuqi.ia.br").strip().rstrip("/")
    return {"app_url": app, "vendas_url": os.getenv("PLANET_SALES_URL", "https://planet.meuqi.ia.br"),
            "email": support.contact_email(), "precos": _precos()}


def _llm(sistema, historico, texto):
    """Usa a mesma chave e o mesmo modelo de IA já configurados no app (sem novo fornecedor)."""
    from google.genai import types
    from plantia.config import get_gemini_model
    from plantia.services.gemini_service import GeminiService
    conversa = "\n".join(f"{'Cliente' if a == 'cliente' else 'Assistente'}: {t}" for a, t in historico[-6:])
    cliente = GeminiService._get_client()
    try:
        resposta = cliente.models.generate_content(
            model=get_gemini_model(),
            contents=f"{conversa}\nCliente: {texto}\nAssistente:",
            config=types.GenerateContentConfig(system_instruction=sistema, temperature=0.3, max_output_tokens=350))
    finally:
        cliente.close()
    meta = getattr(resposta, "usage_metadata", None)
    return (resposta.text or "", getattr(meta, "prompt_token_count", 0) or 0,
            getattr(meta, "candidates_token_count", 0) or 0)


@lru_cache(maxsize=12)
def base(idioma="pt-BR"):
    return BaseConhecimento.arquivo(DADOS / f"atendimento_kb.{idioma if idioma in idiomas() else 'pt-BR'}.json")


def disponivel_no_app(locale):
    """O botão aparece só com base no idioma da pessoa e com o canal do app ligado no painel."""
    if locale not in idiomas():
        return False
    try:
        cfg = armazem().config()
    except Exception:
        return False
    return bool(cfg["canais"].get("app"))  # robô desligado: mensagens vão para a equipe


def armazem():
    return Armazem(get_engine())


def atendente(idioma="pt-BR"):
    llm = _llm if os.getenv("GEMINI_API_KEY") else None
    return Atendente(armazem(), base(idioma), marcadores, llm=llm)


def init():
    armazem().iniciar()
