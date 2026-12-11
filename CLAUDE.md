# PLANET-IA — instruções permanentes do projeto

- Idioma de trabalho com o proprietário: português do Brasil. O painel administrativo permanece em português.
- Contato institucional oficial: planetia.contato@gmail.com (editável no painel → Suporte).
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
