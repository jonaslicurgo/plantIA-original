# Marketing orgânico (Instagram @planetia.contato + Página Planet-ia)

Código: `marketing_organico/` (isolado do app, fora da imagem de produção). Leia `marketing_organico/LEIA-ME.md` e `ATIVACAO-E-REQUISITOS.md`.

## Agentes da central → etapas do módulo
| Agente da central | Etapa / quando acionar |
|---|---|
| pesquisador-mercado, pesquisador-tecnologias-ia | Ampliar o banco botânico revisado (novas espécies/fatos com fonte e licença) — o marketing herda |
| gestor-redes-sociais | Ajustar grade (`GRADE_PADRAO`), ângulos e ritmo (`PLANET_MKT_MAX_DIARIO`) |
| copywriter | Novos ganchos/afirmações em `redacao.py` (só fatos verificados) |
| designer-grafico | Layout dos cartões em `midia.py` (identidade do app; sem alterar peças aprovadas) |
| assistente-juridico-conformidade | Revisar mudanças em `revisao.py` e nos avisos |
| especialista-integracoes | Graph API (`meta_api.py`), versões e métricas |
| analista-campanhas | Leitura das métricas e da taxa por formato |
| engenheiro-qualidade-testes | `tests/test_marketing_organico.py` a cada mudança |

## Regras
- Só APIs oficiais da Meta; nunca login por navegador, nunca pedir senha/token no chat.
- Modo padrão `simulacao`. Publicação real só após `ativar` no terminal do proprietário — agentes NUNCA ativam.
- Sem anúncios, sem gastos, sem geração paga por IA, sem alterar o vídeo-mestre nem as peças de `campanha/`.
- Nada de alegação médica/consumo, preço, fornecedor/tecnologia, link fora dos domínios oficiais.
