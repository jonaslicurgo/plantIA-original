# Decisões registradas (uma linha cada, data + motivo)

- 14/12/2026 — Memória do projeto em arquivos versionados em `.claude/memoria/`, não em plugins
  de memória que chamam modelos extras (aumentariam o consumo).
- 14/12/2026 — Especialistas como uma única skill com referências carregadas sob demanda,
  em vez de 25 subagentes (cada descrição de subagente ocupa contexto em toda sessão).
- 14/12/2026 — Saída de testes filtrada por `.claude/scripts/testes.sh`; suíte completa
  continua obrigatória antes de publicar.
- 14/12/2026 — Sem roteamento para provedores externos nem modelos locais nesta nuvem
  (sem GPU, ambiente efêmero, risco de enviar código privado).
- 14/12/2026 — Otimizações universais movidas para o repositório privado claude-central; PLANET-IA mantém só perfil, memória e regras próprias.
- 15/12/2026 — Central v2.0.0 instalada com os 50 agentes (custo fixo medido ~3,7 mil tokens/sessão em descrições); skills audiovisuais NÃO autorizam mexer no vídeo-mestre (regra do CLAUDE.md prevalece).
