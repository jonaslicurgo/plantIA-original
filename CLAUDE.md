# PLANET-IA — instruções permanentes do projeto

- Idioma de trabalho com o proprietário: português do Brasil. O painel administrativo permanece em português.
- Contato institucional oficial: planetia.contato@gmail.com (editável no painel → Suporte). **É o único e-mail autorizado do PLANET-IA**: todos os agentes o usam, com exclusividade, em operações comerciais, redes sociais, atendimento, suporte, contas de anúncios e documentos públicos. Qualquer outro e-mail (inclusive o que consta no cadastro do CNPJ) está desativado para as operações.
- Dados empresariais oficiais (razão social, CNPJ, endereço): ficam só no repositório **privado** de marketing, em `00-PRIVADO/DADOS-EMPRESARIAIS.md`. Este repositório é público: não copiar esses dados para cá, exceto quando forem publicados nos documentos jurídicos com autorização. Pendência contábil: conferir o CNAE para venda de software e assinaturas.
- Branches:
  - `planet-ia-desenvolvimento`: desenvolvimento;
  - `claude/candidato-staging`: staging;
  - `main`: produção, com deploy automático no Railway.
- Os 12 idiomas são pt-BR, en, es, fr, de, it, hi, id, ar, ja, ko e zh-Hans. Toda alteração de texto voltado ao cliente é feita nos 12 ao mesmo tempo, tanto em `plantia/locales/` quanto em `pagina-vendas/site/i18n/`.
- Textos públicos (app, página de vendas, documentos jurídicos, e-mails) não citam fornecedores, modelos de IA, hospedagem, bibliotecas nem arquitetura interna. Use termos institucionais como "sistemas automatizados de inteligência artificial" e "processador de pagamentos". Nomes técnicos ficam restritos ao painel administrativo e à documentação interna.
- Não altere preços, promoções, planos, meios de pagamento, modelo de IA funcional, banco botânico, design aprovado nem dados de clientes sem autorização expressa.
- Política de cancelamento: o cancelamento não gera reembolso automático, e o acesso continua até o fim do período pago. Cada pedido de reembolso é analisado individualmente pela administração, preservados o direito de arrependimento e os demais direitos legais.

## Rotina de manutenção

- Janela oficial: segundas-feiras, 22h–23h (Brasília), a partir de 14/12/2026. As solicitações da semana são executadas de forma consolidada na janela.
- Em cada publicação:
  1. backup do volume de produção;
  2. todos os testes (`python -m unittest discover -s tests`);
  3. validação no staging;
  4. avanço da `main`;
  5. validação pós-publicação;
  6. rollback se necessário.
- Fora da janela, só emergências: segurança, pagamentos, indisponibilidade, perda de dados, impedimento de uso do serviço contratado ou obrigação legal urgente.
- Nunca programe indisponibilidade automática do aplicativo.
- Detalhes: `docs/GUIA-DO-PROPRIETARIO.md`.

## Regras permanentes adicionais

- **Vídeo-mestre aprovado:** o filme da página de vendas e os materiais audiovisuais aprovados não podem ser alterados, recortados, sobrepostos, substituídos ou regenerados sem autorização expressa do proprietário. Integridade conferida por `tests/test_video_master.py`. Detalhes: `docs/VIDEO-MESTRE.md`.
- **Responsividade automática:** página de vendas, aplicativo e painel usam um único endereço por ambiente e se adaptam sozinhos a celular, tablet e computador, sem versões separadas e sem redesenho. Nenhum texto, botão, menu ou seletor de idioma pode ficar cortado ou inacessível; "Entrar" e "Criar minha conta grátis" permanecem identificáveis em qualquer largura. Validar 320 a 1920 px, nas duas orientações, nos 12 idiomas (incluindo árabe RTL).
- **Proteção tecnológica:** nada de fornecedores, modelos, hospedagem ou arquitetura em textos públicos, metadados, comentários HTML, mensagens de erro ou e-mails (ver `tests/test_public_disclosure.py`).
- **Validação comercial:** preços, promoções e planos são conferidos a cada publicação; pagamentos só são testados em Sandbox.
- **Prevenção de regressões:** uma correção não autoriza redesenhar ou reconstruir o que já funciona. Se uma publicação comprometer o funcionamento, faça rollback.
- **Economia de recursos:** não contrate serviços, não use créditos pagos nem gere despesas sem autorização expressa.

<!-- central:inicio (gerenciado pelo claude-central; edite fora deste bloco) -->
## Fluxo eficiente (claude-central)

- O início da sessão já mostra o estado do projeto (`.claude/memoria/ESTADO.md`); não reexplore o repositório sem necessidade.
- Testes: `.claude/central/scripts/testes.sh <modulos>` durante o desenvolvimento; sem argumentos (suíte completa) antes de publicar.
- Comandos de saída longa (builds, instalações, logs): `.claude/central/scripts/resumir.sh <comando>`.
- Especialidades: skill `especialistas` (carrega só o checklist necessário). Grep antes de Read; leia trechos.
- Central de agentes: `/ultracode <missão>` coordena os agentes de `.claude/agents/` pelo quadro `.claude/central/scripts/missao.sh` (menor time útil, travas de arquivos, orçamento de tokens). Gastos, publicações, exclusões e mudanças em produção exigem aprovação do proprietário (`missao.sh aprovar`, só no terminal dele).
- Vídeo: `.claude/central/audiovisual/` (`wan.py diagnostico` antes de gerar; ComfyUI só em 127.0.0.1; `editar.py`; `qualidade.py`).
- Ao concluir uma tarefa, atualize a seção "Agora" de `.claude/memoria/ESTADO.md` (sem segredos nem dados de clientes).
<!-- central:fim -->

- Regras próprias do PLANET-IA para cada especialidade: `.claude/especialistas-projeto/`. Central: `.claude/CENTRAL.md`.
