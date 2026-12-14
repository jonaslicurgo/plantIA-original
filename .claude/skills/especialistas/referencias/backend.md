# Arquitetura, backend, banco de dados, APIs, desempenho
- Localize com Grep o ponto exato; leia só as funções envolvidas (Read com offset/limit).
- Arquiteto: mudança mínima; não reestruturar o que funciona; registrar decisão em `.claude/memoria/DECISOES.md`.
- Backend: validar entradas na borda; erros tratados com mensagens neutras ao usuário; sem segredos no código (variáveis de ambiente).
- Banco: mudança de esquema só com migração compatível com os dados existentes e plano de reversão; nunca tocar em banco de produção sem autorização.
- APIs e integrações: tempo-limite, novas tentativas com espera crescente, idempotência em operações repetíveis, mensagens de erro sem detalhes internos.
- Desempenho: medir antes/depois (tempo, consultas, memória); evitar N+1; cache só com invalidação clara.
- Validar com testes direcionados: `.claude/central/scripts/testes.sh <modulo>`.
