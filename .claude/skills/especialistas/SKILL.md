---
name: especialistas
description: Seleciona o especialista certo (arquitetura, backend, frontend, banco, APIs, segurança, testes, correção de erros, desempenho, DevOps, Git, publicação, UX, Android/iOS, automação, IA, documentação, auditoria, custos, i18n, pagamentos, privacidade, backup, gestão, pesquisa) e carrega só o checklist necessário para a tarefa.
---

# Especialistas sob demanda (claude-central)

Regra de economia: o agente principal executa a tarefa. Leia SOMENTE a(s) referência(s)
da tabela que correspondem à tarefa (normalmente 1, no máximo 2). Para cada referência
lida, leia também `.claude/especialistas-projeto/<mesmo-nome>.md` do projeto, se existir
(regras próprias do projeto têm prioridade). Delegue a subagente só para buscas amplas em
que apenas o resultado importa; paralelize só tarefas grandes e realmente independentes.

| Especialidades | Referência |
|---|---|
| 1 Arquiteto · 3 Backend · 4 Banco de dados · 5 APIs e integrações · 9 Desempenho | `referencias/backend.md` |
| 2 Frontend · 13 Design e UX · 14 Android e iOS · 20 Localização e internacionalização | `referencias/frontend.md` |
| 6 Segurança · 18 Auditoria de código · 22 Privacidade e conformidade | `referencias/seguranca.md` |
| 7 Testes automatizados · 8 Correção de erros | `referencias/qualidade.md` |
| 10 Infra e DevOps · 11 Git e GitHub · 12 Railway e publicação · 15 Automação · 23 Recuperação e backup | `referencias/publicacao.md` |
| 21 Integrações de pagamentos | `referencias/pagamentos.md` |
| 16 Inteligência artificial · 19 Redução de custos · 25 Pesquisa tecnológica | `referencias/ia-custos.md` |
| 17 Documentação · 24 Gerenciamento de projetos | `referencias/gestao.md` |

Sempre valem as regras do `CLAUDE.md` do projeto. Ao terminar: atualizar a seção "Agora"
de `.claude/memoria/ESTADO.md`.
