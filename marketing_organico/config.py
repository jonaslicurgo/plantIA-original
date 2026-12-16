"""Configuração lida só de variáveis de ambiente. Segredos nunca ficam em arquivos do repositório."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import timedelta, timezone
from pathlib import Path

MODOS = ("simulacao", "rascunho", "publicacao")
REDES = ("instagram", "facebook")
FORMATOS = ("feed", "carrossel", "reels", "stories")

# Brasília não tem horário de verão desde 2019: deslocamento fixo, sem depender do pacote tzdata.
BRASILIA = timezone(timedelta(hours=-3), "BRT")

# Endereços oficiais verificados (200 em 16/12/2026). Nenhum outro link é aceito pelo revisor.
URL_PAGINA_VENDAS = "https://planet.meuqi.ia.br"
URL_APLICATIVO = "https://app-planet.meuqi.ia.br"
HOSTS_PERMITIDOS = frozenset({"planet.meuqi.ia.br", "app-planet.meuqi.ia.br"})
EMAIL_OFICIAL = "planetia.contato@gmail.com"

# Contas-alvo informadas pelo proprietário; o `verificar` confere se o token aponta para elas.
INSTAGRAM_USUARIO_ESPERADO = "planetia.contato"
PAGINA_FACEBOOK_ESPERADA = "Planet-ia"

# Grade diária padrão (horário de Brasília). Até 10 conteúdos; o planejador reduz quando falta
# material inédito ou de qualidade, e reordena os formatos conforme o desempenho medido.
GRADE_PADRAO = (
    ("07:30", "stories"), ("09:00", "feed"), ("11:30", "stories"), ("12:30", "carrossel"),
    ("15:00", "reels"), ("17:30", "stories"), ("18:30", "carrossel"), ("20:00", "reels"),
    ("21:00", "feed"), ("21:30", "stories"),
)

# Permissões exigidas pelo token de Página (login do Facebook para o Instagram profissional).
PERMISSOES_NECESSARIAS = (
    "pages_show_list", "pages_read_engagement", "pages_manage_posts",
    "instagram_basic", "instagram_content_publish", "instagram_manage_insights", "read_insights",
    "business_management",
)


def _int(env, nome, padrao):
    try:
        return int(env.get(nome, padrao))
    except (TypeError, ValueError):
        return padrao


@dataclass(frozen=True)
class Config:
    modo: str = "simulacao"
    dados: Path = Path(__file__).with_name("dados")
    graph_versao: str = "v26.0"
    ig_user_id: str = ""
    fb_page_id: str = ""
    # Segredos: lidos do ambiente ou do cofre (arquivo 0600 fora do repositório). Nunca registrados.
    page_token: str = field(default="", repr=False)
    user_token: str = field(default="", repr=False)
    app_id: str = ""
    app_secret: str = field(default="", repr=False)
    cofre: str = ""
    midia_base_url: str = ""
    max_diario: int = 10
    max_tentativas: int = 4
    limite_ig_24h: int = 50
    pausa: bool = False
    autoaprovar: bool = False
    dias_sem_repetir: int = 45

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        modo = env.get("PLANET_MKT_MODO", "simulacao").strip().lower()
        if modo not in MODOS:
            modo = "simulacao"
        return cls(
            modo=modo,
            dados=Path(env.get("PLANET_MKT_DADOS") or Path(__file__).with_name("dados")),
            graph_versao=env.get("PLANET_MKT_GRAPH_VERSAO", "v26.0"),
            ig_user_id=env.get("PLANET_MKT_IG_USER_ID", "").strip(),
            fb_page_id=env.get("PLANET_MKT_FB_PAGE_ID", "").strip(),
            page_token=env.get("PLANET_MKT_META_PAGE_TOKEN", "").strip(),
            user_token=env.get("PLANET_MKT_META_USER_TOKEN", "").strip(),
            app_id=env.get("PLANET_MKT_META_APP_ID", "").strip(),
            app_secret=env.get("PLANET_MKT_META_APP_SECRET", "").strip(),
            cofre=env.get("PLANET_MKT_COFRE", "").strip(),
            midia_base_url=env.get("PLANET_MKT_MIDIA_BASE_URL", "").strip().rstrip("/"),
            max_diario=max(0, min(10, _int(env, "PLANET_MKT_MAX_DIARIO", 10))),
            max_tentativas=max(1, min(8, _int(env, "PLANET_MKT_MAX_TENTATIVAS", 4))),
            limite_ig_24h=max(1, _int(env, "PLANET_MKT_LIMITE_IG_24H", 50)),
            pausa=env.get("PLANET_MKT_PAUSA", "0") == "1",
            autoaprovar=env.get("PLANET_MKT_AUTOAPROVAR", "0") == "1",
            dias_sem_repetir=max(7, _int(env, "PLANET_MKT_DIAS_SEM_REPETIR", 45)),
        )

    def segredos(self):
        """Valores que nunca podem aparecer em logs, auditoria, banco ou painel."""
        return tuple(s for s in (self.page_token, self.user_token, self.app_secret) if s)
