---
name: protocolo-agentes
description: Protocolo obrigatório dos 50 agentes da central - como pegar, executar, registrar e entregar uma tarefa do quadro de missões (travas de arquivo, notas, decisões, custos, aprovação humana, isolamento entre projetos). Carregado por todos os agentes.
user-invocable: false
---

# Protocolo dos agentes (claude-central)

Quadro: `.claude/central/scripts/missao.sh` (SQLite em `.claude/missoes/quadro.db`, fora do git).
Códigos de saída: 0 ok · 3 orçamento esgotado · 4 limite de agentes simultâneos · 5 trava de arquivo
· 6 aguardando aprovação humana · 7 dependências pendentes.

## Ciclo de uma tarefa
O coordenador (`diretor-geral-operacoes`, via `/ultracode`) é o dono do quadro: ele cria a tarefa, executa
`missao.sh iniciar` antes de chamar você e `concluir`/`falhar` com o seu relatório. Assim o quadro fica correto
mesmo quando o subagente não tem permissão para rodar comandos.
1. **Receber**: o prompt traz `MISSAO`, `TAREFA`, objetivo, critério de aceite e **arquivos permitidos**.
   Se puder, leia o contexto com `missao.sh mostrar MISSAO`; não reexplore o repositório inteiro.
2. **Executar** só dentro do escopo e dos arquivos permitidos (as travas do quadro valem para eles).
   Precisa de outro arquivo ou de uma decisão? Pare e diga isso no relatório (o coordenador replaneja).
3. **Registrar** (se o `missao.sh` estiver disponível): decisões com `missao.sh decisao MISSAO "decisão + motivo" --por SEU_ID`
   e recados com `missao.sh nota MISSAO "texto" --de SEU_ID --para ID`. Sem acesso: coloque-os no relatório.
4. **Não** rode `iniciar`, `concluir`, `falhar` nem `aprovar`: isso é do coordenador (e `aprovar`, só do proprietário).

## Formato do resultado (sempre)
**Resultado** (1–3 linhas) · **Evidências** (comando executado e saída resumida, arquivo, link) ·
**Arquivos alterados** · **Pendências** · **Custo** (tokens estimados; dinheiro: sempre R$ 0 sem autorização).
Nunca declare algo "funcionando" sem evidência de execução; diga "configurado, não executado" quando for o caso.

## Proibido sem aprovação expressa do proprietário (a tarefa deve ter `--aprovacao`)
Gastar dinheiro, contratar serviço, comprar créditos, publicar anúncio pago, cobrar cliente, alterar preço
ou oferta, apagar dados, mudar produção, trocar credenciais, enviar mensagens a clientes, qualquer ação
externa irreversível. Agentes **nunca** executam `missao.sh aprovar` (só o proprietário).

## Segurança e isolamento
- Não leia nem copie `.env`, chaves, tokens ou dados de clientes; não cole segredos em notas ou relatórios.
- Cada projeto tem seu próprio quadro e memória: não leve dados de um projeto para outro.
- Não altere aplicativos em produção (ex.: sites publicados) para testar a central.
- Dois agentes nunca editam o mesmo arquivo ao mesmo tempo: as travas do quadro garantem isso.

## Economia
Grep antes de Read; leia trechos. Reaproveite pesquisas: `missao.sh cache ler CHAVE` antes de pesquisar,
`missao.sh cache guardar CHAVE "resumo com fontes" --dias 7` depois. Máximo de 2 tentativas por tarefa (padrão do quadro).

## Recuperação
Erro ou bloqueio: termine com **Resultado: FALHOU** ou **BLOQUEADO**, a causa e o que falta. O coordenador registra
(`falhar`, com nova tentativa até o limite) ou recupera tarefas interrompidas com `missao.sh recuperar MISSAO`.
