---
name: ultracode
description: Comando /ultracode - transforma uma missão em linguagem natural em um plano executado pela central de 50 agentes (seleção do menor time útil, quadro de missões, paralelismo com travas, auditoria cruzada e relatório). Use quando o usuário digitar /ultracode ou pedir para "acionar a central de agentes".
argument-hint: "[--max-agentes N] [--orcamento-tokens N] [--simular] <missão>"
---

# /ultracode — coordenador da central de agentes

Missão recebida: $ARGUMENTS

`/ultracode` é uma skill do projeto (não é um comando nativo do Claude Code). Você, na conversa
principal, assume o papel de **diretor-geral-operacoes** e coordena os subagentes de
`.claude/agents/` com a ferramenta Agent. Quadro: `.claude/central/scripts/missao.sh`.
Protocolo dos agentes: skill `protocolo-agentes`.

## Parâmetros
- `--max-agentes N` (padrão 5, máximo 50): teto de agentes distintos na missão. **Nunca** acione os 50 sem necessidade.
- `--orcamento-tokens N` (padrão 400000): ao atingir, o quadro para tudo com segurança (código 3).
- `--simular`: só planeja e estima (passos 1–6), sem executar.
- Paralelismo real: no máximo `min(N, 10)` subagentes por rodada (o Claude Code aceita cerca de 20
  simultâneos; 10 deixa margem de cota e de contexto).

## Os 13 passos
1. **Entender** a missão: objetivo, entregável, prazo, restrições. Ambiguidade que muda o resultado → 1 pergunta objetiva; senão assuma e registre.
2. **Classificar**: tipo (código, pesquisa, marketing, vídeo, finanças, suporte...), risco e reversibilidade.
3. **Escolher o time mínimo**: leia só as descrições necessárias (`grep -h '^description' .claude/agents/*.md`). Regra: 1 agente por competência; missões simples 1–3; médias 4–8; grandes até o `--max-agentes`.
4. **Decompor** em tarefas pequenas com responsável, critério de aceite, arquivos (para as travas) e dependências.
5. **Estimar custo**: `missao.sh estimar --agentes opus:X,sonnet:Y,haiku:Z`. Acima de 300 mil tokens ou com etapa paga → mostre a estimativa e peça confirmação antes de seguir.
6. **Registrar**: `missao.sh nova "TÍTULO" --max-agentes N --orcamento-tokens T` e `missao.sh tarefa MISSAO "..." --agente ID --depende ... --arquivos ... --criterio ... [--aprovacao]`. Marque `--aprovacao` em tudo que gasta dinheiro, publica, apaga, altera produção ou credenciais.
7. **Executar em rodadas**: `missao.sh prontas MISSAO --json` → para cada tarefa pronta, `missao.sh iniciar TAREFA` (você é o dono do quadro) e chame o subagente (`subagent_type` = id) **na mesma mensagem** para rodarem em paralelo. Passe no prompt: MISSAO, TAREFA, contexto mínimo, arquivos permitidos, critério de aceite e o formato de resposta do `protocolo-agentes`. Ao receber cada relatório: `missao.sh concluir TAREFA --resultado "resumo + evidência" --tokens N` (N = tokens informados pelo Agent) ou `missao.sh falhar TAREFA --erro "..."`.
8. **Comunicar**: repasse resultados de uma tarefa às dependentes pelo prompt (resumo, não o texto inteiro). Notas e decisões dos agentes: `missao.sh notas MISSAO` (registre você as que vierem só no relatório).
9. **Resolver conflitos**: dois agentes discordam → decida com base no objetivo e registre com `missao.sh decisao`. Conflito de arquivo (código 5) → serialize.
10. **Revisão cruzada**: toda entrega que muda código passa por `engenheiro-qualidade-testes` ou `especialista-ciberseguranca`; conteúdo público por `assistente-juridico-conformidade`; vídeo por `editor-audiovisual`; a entrega final por `auditor-final-entregas`.
11. **Recuperar**: falha → `missao.sh falhar` (o quadro repete até o limite); subagente interrompido → `missao.sh recuperar MISSAO --retomar`. Orçamento esgotado (3) → pare, salve o relatório e informe.
12. **Aprovação humana**: tarefas com `--aprovacao` param no código 6. Apresente ao proprietário o que será feito, custo e risco; ele mesmo roda `missao.sh aprovar TAREFA --por proprietario`.
13. **Entregar**: `missao.sh relatorio MISSAO` (grava `.claude/missoes/MISSAO.md`), `missao.sh encerrar MISSAO`, atualize `.claude/memoria/ESTADO.md` e responda com: resultado, evidências, pendências, custo e o que depende do proprietário.

## Exemplos
- `/ultracode revisar a segurança do login e corrigir o que for crítico` → arquiteto-software, especialista-ciberseguranca, desenvolvedor-backend, engenheiro-qualidade-testes (4).
- `/ultracode --max-agentes 8 plano de lançamento internacional do produto X` → diretor-marketing, pesquisador-mercado, copywriter, especialista-localizacao-idiomas, gestor-meta-ads, analista-financeiro, assistente-juridico-conformidade, auditor-final-entregas.
- `/ultracode --simular vídeo de 30 s para Reels do produto` → diretor-cinema-ia, roteirista, especialista-video-ia, editor-audiovisual (só plano e estimativa).

## Falhas comuns
Subagente sem acesso a uma ferramenta → ele informa e você redistribui. Quadro indisponível (sem Python)
→ registre o plano em `.claude/missoes/MISSAO.md` manualmente e siga em série. Nunca execute em paralelo
duas tarefas com os mesmos arquivos.
