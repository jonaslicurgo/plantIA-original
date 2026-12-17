"""Banco de fotografias licenciadas para as campanhas (uso interno da Central de Marketing).

Fornecedor: API oficial e gratuita do Unsplash (https://unsplash.com/developers).
- Licença das fotos: Unsplash License (https://unsplash.com/license): uso comercial gratuito, sem
  obrigação de crédito; não permite revender a foto sem alteração nem montar um banco concorrente.
- Fotos "Unsplash+" (premium, pagas) são DESCARTADAS automaticamente.
- Limites: modo demonstração 50 requisições/hora; produção (após aprovação do Unsplash) 5.000/hora.
  Só as chamadas JSON a api.unsplash.com contam; o arquivo da imagem (images.unsplash.com) não conta.
- Regras da API cumpridas aqui: chamar `download_location` sempre que uma foto é escolhida e baixada,
  e registrar o crédito do fotógrafo e do Unsplash com links de referência (utm) no manifesto.

Sem raspagem e sem navegador: só HTTPS para api.unsplash.com e images.unsplash.com.
A chave de acesso vem do ambiente (PLANET_MKT_FOTOS_CHAVE) ou é injetada pelo cofre de rede do
ambiente (PLANET_MKT_FOTOS_PROXY=1, cabeçalho "Authorization: Client-ID ..."); nunca é registrada.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

API = "https://api.unsplash.com"
HOSTS = frozenset({"api.unsplash.com", "images.unsplash.com"})
UTM = {"utm_source": "planet_ia_marketing", "utm_medium": "referral"}
LICENCA = {"nome": "Unsplash License", "url": "https://unsplash.com/license"}
CACHE_SEGUNDOS = 24 * 3600
LIMITE_ARQUIVO = 40 * 1024 * 1024
MARCADOR_PROXY = "injetada-pelo-proxy"


class ErroFotos(Exception):
    """tipo: configuracao, chave, limite, temporario, definitivo, rede."""

    def __init__(self, tipo, mensagem, status=None):
        super().__init__(mensagem)
        self.tipo, self.status = tipo, status


def _com_utm(url):
    if not url:
        return ""
    partes = urllib.parse.urlsplit(url)
    consulta = dict(urllib.parse.parse_qsl(partes.query))
    consulta.update(UTM)
    return urllib.parse.urlunsplit(partes._replace(query=urllib.parse.urlencode(consulta)))


def transporte_real(url, cabecalhos, timeout=60):
    """GET HTTPS restrito aos hosts do banco. Devolve (status, cabecalhos, corpo)."""
    alvo = urllib.parse.urlsplit(url)
    if alvo.scheme != "https" or alvo.hostname not in HOSTS:
        raise ErroFotos("definitivo", "destino fora do banco de imagens autorizado")
    pedido = urllib.request.Request(url, headers={"User-Agent": "planet-ia-marketing/1.0", **cabecalhos})
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as resp:
            final = urllib.parse.urlsplit(resp.geturl())
            if final.scheme != "https" or final.hostname not in HOSTS:
                raise ErroFotos("definitivo", "redirecionamento para fora do banco de imagens")
            return resp.status, dict(resp.headers), resp.read(LIMITE_ARQUIVO + 1)
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read(65536)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ErroFotos("rede", f"falha de rede: {type(e).__name__}") from None


@dataclass(frozen=True)
class Foto:
    id: str
    descricao: str
    autor: str
    autor_usuario: str
    autor_url: str
    pagina: str
    largura: int
    altura: int
    cor: str
    url_raw: str
    url_regular: str
    download_location: str
    premium: bool = False

    @property
    def credito(self):
        return f"Foto: {self.autor} / Unsplash"

    @classmethod
    def da_api(cls, d):
        usuario = d.get("user") or {}
        links, urls = d.get("links") or {}, d.get("urls") or {}
        raw = urls.get("raw") or ""
        premium = bool(d.get("premium") or d.get("plus")) or "plus.unsplash.com" in raw
        return cls(
            id=str(d.get("id") or ""),
            descricao=str(d.get("alt_description") or d.get("description") or "")[:300],
            autor=str(usuario.get("name") or usuario.get("username") or ""),
            autor_usuario=str(usuario.get("username") or ""),
            autor_url=_com_utm((usuario.get("links") or {}).get("html") or ""),
            pagina=_com_utm(links.get("html") or ""),
            largura=int(d.get("width") or 0), altura=int(d.get("height") or 0),
            cor=str(d.get("color") or ""),
            url_raw=raw, url_regular=urls.get("regular") or "",
            download_location=links.get("download_location") or "",
            premium=premium,
        )


@dataclass
class BancoFotos:
    chave: str = field(default="", repr=False)
    proxy: bool = False
    cache: Path | None = None
    transporte: object = transporte_real
    relogio: object = time.time
    limite_restante: int | None = None

    @classmethod
    def from_env(cls, env=None, **kw):
        env = os.environ if env is None else env
        proxy = env.get("PLANET_MKT_FOTOS_PROXY", "").strip() == "1"
        dados = Path(env.get("PLANET_MKT_DADOS") or Path(__file__).with_name("dados"))
        return cls(chave=MARCADOR_PROXY if proxy else env.get("PLANET_MKT_FOTOS_CHAVE", "").strip(),
                   proxy=proxy, cache=dados / "banco_imagens", **kw)

    @property
    def configurado(self):
        return bool(self.chave)

    def segredos(self):
        return (self.chave,) if self.chave and not self.proxy else ()

    # ---- chamadas à API -------------------------------------------------------------------------
    def _api(self, caminho, parametros=None):
        if not self.configurado:
            raise ErroFotos("configuracao", "chave de acesso do banco de imagens não configurada "
                                            "(PLANET_MKT_FOTOS_CHAVE ou PLANET_MKT_FOTOS_PROXY=1)")
        url = caminho if caminho.startswith("https://") else f"{API}/{caminho.lstrip('/')}"
        if urllib.parse.urlsplit(url).hostname != "api.unsplash.com":
            raise ErroFotos("definitivo", "chamada de API fora de api.unsplash.com")
        if parametros:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(parametros)
        cab = {"Accept-Version": "v1"}
        if not self.proxy:
            cab["Authorization"] = f"Client-ID {self.chave}"
        status, cabecalhos, corpo = self.transporte(url, cab)
        restante = {k.lower(): v for k, v in (cabecalhos or {}).items()}.get("x-ratelimit-remaining")
        if restante is not None and str(restante).isdigit():
            self.limite_restante = int(restante)
        if status == 401:
            raise ErroFotos("chave", "chave de acesso recusada pelo banco de imagens", status)
        if status == 429 or (status == 403 and self.limite_restante == 0):
            raise ErroFotos("limite", "limite de requisições por hora atingido; tente na próxima hora", status)
        if status >= 500:
            raise ErroFotos("temporario", f"banco de imagens indisponível (HTTP {status})", status)
        if status >= 400:
            raise ErroFotos("definitivo", f"pedido recusado (HTTP {status})", status)
        try:
            return json.loads(corpo or b"{}")
        except ValueError:
            raise ErroFotos("definitivo", "resposta inválida do banco de imagens") from None

    def _cache_ler(self, chave):
        if not self.cache:
            return None
        arq = self.cache / "buscas" / f"{hashlib.sha256(chave.encode()).hexdigest()[:24]}.json"
        try:
            dados = json.loads(arq.read_text())
        except (OSError, ValueError):
            return None
        return dados["resultado"] if self.relogio() - dados.get("em", 0) < CACHE_SEGUNDOS else None

    def _cache_gravar(self, chave, resultado):
        if not self.cache:
            return
        pasta = self.cache / "buscas"
        pasta.mkdir(parents=True, exist_ok=True)
        arq = pasta / f"{hashlib.sha256(chave.encode()).hexdigest()[:24]}.json"
        arq.write_text(json.dumps({"em": self.relogio(), "resultado": resultado}, ensure_ascii=False))

    def buscar(self, consulta, orientacao="portrait", cor=None, quantidade=20, pagina=1, ordem="relevant"):
        """Busca fotos gratuitas. orientacao: landscape|portrait|squarish; cor: green, white, ...

        Resultados ficam em cache por 24 h para poupar o limite por hora. Fotos premium são descartadas.
        """
        parametros = {"query": consulta, "per_page": max(1, min(30, int(quantidade))), "page": max(1, int(pagina)),
                      "order_by": ordem if ordem in {"relevant", "latest"} else "relevant",
                      "content_filter": "high"}
        if orientacao in {"landscape", "portrait", "squarish"}:
            parametros["orientation"] = orientacao
        if cor:
            parametros["color"] = cor
        chave_cache = json.dumps(parametros, sort_keys=True)
        resultado = self._cache_ler(chave_cache)
        if resultado is None:
            resultado = self._api("search/photos", parametros).get("results") or []
            self._cache_gravar(chave_cache, resultado)
        fotos = [Foto.da_api(d) for d in resultado]
        return [f for f in fotos if f.id and not f.premium]

    def foto(self, foto_id):
        f = Foto.da_api(self._api(f"photos/{urllib.parse.quote(foto_id, safe='')}"))
        if f.premium:
            raise ErroFotos("definitivo", "foto premium (licença paga): não utilizável")
        return f

    def baixar(self, foto, destino, largura=2160, qualidade=88):
        """Registra o download (obrigatório pelas regras da API), baixa o arquivo e grava o manifesto."""
        if isinstance(foto, str):
            foto = self.foto(foto)
        if foto.premium:
            raise ErroFotos("definitivo", "foto premium (licença paga): não utilizável")
        if not foto.download_location or not foto.url_raw:
            raise ErroFotos("definitivo", "foto sem endereço de download")
        self._api(foto.download_location)  # registro do download exigido pelo Unsplash
        partes = urllib.parse.urlsplit(foto.url_raw)
        consulta = dict(urllib.parse.parse_qsl(partes.query))
        consulta.update({"w": str(int(largura)), "q": str(int(qualidade)), "fm": "jpg", "fit": "max"})
        url = urllib.parse.urlunsplit(partes._replace(query=urllib.parse.urlencode(consulta)))
        if urllib.parse.urlsplit(url).hostname != "images.unsplash.com":
            raise ErroFotos("definitivo", "arquivo fora de images.unsplash.com")
        status, _, corpo = self.transporte(url, {})
        if status != 200 or not corpo:
            raise ErroFotos("temporario" if status >= 500 else "definitivo", f"falha ao baixar a foto (HTTP {status})", status)
        if len(corpo) > LIMITE_ARQUIVO or not corpo[:3] == b"\xff\xd8\xff":
            raise ErroFotos("definitivo", "arquivo recebido não é um JPEG válido")
        destino = Path(destino)
        destino.mkdir(parents=True, exist_ok=True)
        arquivo = destino / f"unsplash-{foto.id}.jpg"
        arquivo.write_bytes(corpo)
        self._registrar(destino, foto, arquivo, hashlib.sha256(corpo).hexdigest())
        return arquivo

    @staticmethod
    def _registrar(destino, foto, arquivo, sha256):
        manifesto = destino / "LICENCAS-FOTOS.json"
        try:
            itens = json.loads(manifesto.read_text())
        except (OSError, ValueError):
            itens = []
        itens = [i for i in itens if i.get("id") != foto.id]
        itens.append({**{k: v for k, v in asdict(foto).items() if k not in {"url_raw", "url_regular", "download_location"}},
                      "arquivo": arquivo.name, "sha256": sha256, "credito": foto.credito,
                      "licenca": LICENCA, "fornecedor": "Unsplash (API oficial)",
                      "baixado_em": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        manifesto.write_text(json.dumps(itens, ensure_ascii=False, indent=2))
