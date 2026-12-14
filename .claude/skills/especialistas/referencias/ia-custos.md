# Inteligência artificial, redução de custos, pesquisa tecnológica
- Modelo de IA funcional de um app não se troca sem autorização.
- Custos: não contratar serviços nem usar créditos pagos sem autorização. Medir: `.claude/central/scripts/consumo.sh`.
- Economia: Grep antes de Read; ler trechos; testes filtrados; `resumir.sh` para saídas longas; não reler o que já está no contexto; subagentes só para buscas amplas.
- Tarefas simples (resumo, classificação, extração, tradução preliminar) podem usar modelo local: `.claude/central/scripts/ia-local.sh` (só 127.0.0.1, sem custo). Sempre revisar o resultado.
- Pesquisa de ferramentas: fontes oficiais; conferir se o pacote é o projeto certo (há homônimos maliciosos/irrelevantes); registrar na central (`docs/FERRAMENTAS.md`).
