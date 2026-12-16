"""Agente de pesquisa botânica: usa só fatos do banco botânico do app, cada um com fonte citada.

Nada é inventado: o texto vem das fichas revisadas (NC State Extension, NIH·NCCIH, ASPCA, Embrapa, Kew).
Campos de saúde, uso medicinal, consumo e cosmética ficam FORA do marketing, para que nenhuma publicação
sugira benefício terapêutico ou segurança para consumo.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]

CAMPOS_PROIBIDOS = frozenset({
    "medicinal", "essential_oils", "skin", "hair", "cosmetics", "fragrance", "edible", "plant_parts",
    "contraindications", "nutrition", "culinary", "tea", "dosage",
})
CAMPOS_SEGURANCA = frozenset({"toxic", "human_toxicity", "animal_toxicity", "toxic_parts", "exposure"})
CAMPOS_CUIDADO = frozenset({"light", "drainage", "watering", "indoors_outdoors", "balcony", "pests", "invasive"})
CAMPOS_IDENTIDADE = frozenset({"common_name", "scientific_name", "family", "lineage", "synonyms"})

LICENCAS_ACEITAS = ("public domain", "cc0", "cc by 2.0", "cc by 2.5", "cc by 3.0", "cc by 4.0",
                    "cc by-sa 2.0", "cc by-sa 2.5", "cc by-sa 3.0", "cc by-sa 4.0")


@dataclass(frozen=True)
class Fato:
    campo: str
    texto: str
    fonte: str
    url: str

    @property
    def grupo(self):
        if self.campo in CAMPOS_SEGURANCA:
            return "seguranca"
        if self.campo in CAMPOS_CUIDADO:
            return "cuidado"
        if self.campo in CAMPOS_IDENTIDADE:
            return "identidade"
        return "curiosidade"


@dataclass(frozen=True)
class Foto:
    arquivo: Path
    autor: str
    licenca: str
    licenca_url: str
    origem: str

    @property
    def aceita(self):
        texto = self.licenca.strip().lower()
        return self.arquivo.is_file() and texto in LICENCAS_ACEITAS and "nc" not in texto.split("-")

    @property
    def compartilha_igual(self):
        return "by-sa" in self.licenca.lower()

    def credito(self):
        autor = re.sub(r"^\(c\)\s*", "", self.autor.strip(), flags=re.I)
        autor = re.split(r",\s*some rights reserved|\s\(", autor)[0].strip().rstrip(",") or "autor não informado"
        alteracao = ", imagem adaptada" if self.licenca.lower() != "public domain" else ""
        return f"Foto: {autor} ({self.licenca}{alteracao}), via Wikimedia Commons"


@dataclass(frozen=True)
class Especie:
    id: str
    nome_popular: str
    nome_cientifico: str
    categorias: tuple
    fatos: tuple = field(default_factory=tuple)
    foto: Foto | None = None

    def fatos_do_grupo(self, grupo):
        return [f for f in self.fatos if f.grupo == grupo]

    @property
    def tem_foto(self):
        return bool(self.foto and self.foto.aceita)


def _tradutor():
    from plantia.i18n import catalog
    textos = catalog("pt-BR")
    return lambda chave: textos.get(chave, chave)


@lru_cache(maxsize=1)
def carregar_especies():
    """Lê as fichas revisadas do app (sem rede: enriquecimento externo desligado durante a leitura)."""
    anterior = os.environ.get("PLANET_BOTANICAL_ENRICHMENT")
    os.environ["PLANET_BOTANICAL_ENRICHMENT"] = "0"
    try:
        from plantia.services import botanical_catalog as catalogo
        tr = _tradutor()
        especies = []
        original = catalogo.favorite_ids
        catalogo.favorite_ids = lambda _dono: set()  # leitura de favoritos exige banco; irrelevante aqui
        try:
            for item in catalogo.CATALOG.values():
                ficha = catalogo.profile(item, None, "pt-BR", tr)
                fatos, vistos = [], set()
                for grupo in ficha["groups"]:
                    for linha in grupo["items"]:
                        fonte = linha.get("source") or {}
                        if not linha.get("value") or not fonte.get("url") or linha["key"] in CAMPOS_PROIBIDOS:
                            continue
                        if linha["key"] in vistos or not fonte["url"].startswith("https://"):
                            continue
                        vistos.add(linha["key"])
                        fatos.append(Fato(linha["key"], str(linha["value"]).strip(), fonte["label"], fonte["url"]))
                foto = None
                if item.get("photo"):
                    p = item["photo"]
                    foto = Foto(RAIZ / "plantia" / p["url"].lstrip("/"), p.get("author", ""), p.get("license", ""),
                                p.get("license_url", ""), p.get("source", ""))
                nome = catalogo.common_name(item, "pt-BR")
                especies.append(Especie(item["id"], nome, item["name"], tuple(item.get("categories", ())),
                                        tuple(fatos), foto))
        finally:
            catalogo.favorite_ids = original
    finally:
        if anterior is None:
            os.environ.pop("PLANET_BOTANICAL_ENRICHMENT", None)
        else:
            os.environ["PLANET_BOTANICAL_ENRICHMENT"] = anterior
    return tuple(especies)
