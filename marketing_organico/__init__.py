"""Marketing orgânico automatizado do PLANET-IA (Instagram e Página do Facebook).

Módulo isolado: não é importado pelo aplicativo e fica fora da imagem de produção
(o .dockerignore só inclui `plantia/`, `scripts/` e `ops/`). Só usa a biblioteca padrão e o Pillow,
que já está nas dependências do projeto. O modo padrão é SIMULAÇÃO: nenhuma chamada de rede.
Documentação: marketing_organico/LEIA-ME.md.
"""

__all__ = ["config"]
