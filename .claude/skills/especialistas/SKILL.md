---
name: especialistas
description: Seleciona o especialista certo (arquitetura, backend, frontend, banco, APIs, segurança, testes, correção de erros, desempenho, DevOps, Git, Railway, UX, Android/iOS, automação, IA, documentação, auditoria, custos, i18n, pagamentos, privacidade, backup, gestão, pesquisa) e carrega só o checklist necessário para a tarefa do PLANET-IA.
---

# Especialistas sob demanda

Regra de economia: o agente principal executa a tarefa. Leia SOMENTE o(s) arquivo(s)
de referência da tabela que correspondem à tarefa (normalmente 1, no máximo 2).
Delegue a subagente apenas quando a busca for ampla e só o resultado importar;
paralelize apenas tarefas realmente independentes e grandes.

| Especialidades | Referência |
|---|---|
| 1 Arquiteto · 3 Backend · 4 Banco de dados · 5 APIs e integrações · 9 Desempenho | `referencias/backend.md` |
| 2 Frontend · 13 Design e UX · 14 Android e iOS · 20 Localização (12 idiomas) | `referencias/frontend.md` |
| 6 Segurança · 18 Auditoria de código · 22 Privacidade e conformidade | `referencias/seguranca.md` |
| 7 Testes automatizados · 8 Correção de erros | `referencias/qualidade.md` |
| 10 Infra/DevOps · 11 Git/GitHub · 12 Railway e publicação · 23 Backup · 15 Automação | `referencias/publicacao.md` |
| 21 Pagamentos | `referencias/pagamentos.md` |
| 16 Inteligência artificial · 19 Redução de custos · 25 Pesquisa tecnológica | `referencias/ia-custos.md` |
| 17 Documentação · 24 Gestão de projetos | `referencias/gestao.md` |

Sempre valem as regras do `CLAUDE.md` (preços, vídeo-mestre, 12 idiomas, proteção tecnológica).
Ao terminar: atualizar `.claude/memoria/ESTADO.md` (seção "Agora").
