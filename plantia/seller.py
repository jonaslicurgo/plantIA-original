"""Identificação do fornecedor (Decreto 7.962/2013, art. 2º, I e II; CDC art. 31).

Os dados empresariais NÃO ficam no repositório (público): vêm de variáveis de ambiente definidas pelo
proprietário no servidor. Sem as três variáveis válidas, nada é exibido (página idêntica à atual)."""
import os
import re

_CNPJ = re.compile(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}")


def identity():
    name = os.getenv("PLANET_SELLER_NAME", "").strip()[:160]
    cnpj = os.getenv("PLANET_SELLER_CNPJ", "").strip()
    address = os.getenv("PLANET_SELLER_ADDRESS", "").strip()[:240]
    if not (name and address and _CNPJ.fullmatch(cnpj)):
        return None
    return {"name": name, "cnpj": cnpj, "address": address}
