"""Central de Atendimento Inteligente: núcleo reutilizável e independente do produto.

Cada aplicativo fornece: um engine SQLAlchemy, uma base de conhecimento (JSON),
os valores dos marcadores (preços, endereços, e-mail) e, opcionalmente, uma
função de IA ``llm(sistema, historico, texto) -> (resposta, tokens_entrada, tokens_saida)``.
"""
from plantia.central_atendimento.nucleo import Atendente, Entrada, Resposta  # noqa: F401
from plantia.central_atendimento.armazenamento import Armazem  # noqa: F401
