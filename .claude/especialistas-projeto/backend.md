# PLANET-IA — regras próprias (complementam a referência universal 'backend.md' da central)
- Código em `plantia/`: rotas `api/`, modelos `models/`, esquemas `schemas/`, serviços `services/`, configuração `config.py`, banco `database.py`.
- Antes de mudar: localizar com Grep o ponto exato; ler só as funções envolvidas (Read com offset/limit).
- Arquiteto: mudança mínima; não reestruturar o que funciona; registrar decisão em `.claude/memoria/DECISOES.md`.
- Banco: alteração de esquema exige migração compatível com dados existentes; nunca tocar no banco de produção; banco botânico não pode ser alterado sem autorização.
- APIs/integrações: tempo-limite, novas tentativas e mensagens de erro neutras (sem nomes de fornecedores para o cliente).
- Desempenho: medir antes/depois (tempo de resposta, consultas); evitar N+1; cache só com invalidação clara.
- Testes direcionados: `.claude/central/scripts/testes.sh test_<area>`.
