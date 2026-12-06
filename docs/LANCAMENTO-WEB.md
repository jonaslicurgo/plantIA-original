# Checklist de lançamento comercial pela web

Meta de publicação em 6 de dezembro de 2026, horário de Brasília. A distribuição pela web e pela PWA é independente da aprovação nas lojas de aplicativos.

## 1. Decisão de publicação

- [ ] Registre o SHA que passou no staging e o ID do deploy de produção atualmente funcional.
- [ ] Faça um snapshot privado e consistente do volume de produção, incluindo `plantia.db`, `botanical.sqlite` e `uploads/`. Teste a restauração em volume isolado. Confira a integridade dos dois bancos, a leitura do catálogo, as fotos e a inicialização em uma cópia do banco. Ensaie também a inicialização do commit anterior após a migração aditiva.
- [ ] Com contas de teste em staging, confirme o recebimento e o uso de um código Resend e a conclusão de Google OAuth. Confirme três consultas no Gratuito e 50 novas consultas na primeira contratação elegível do Plus.
- [ ] Homologue os quatro preços por cartão no Stripe Sandbox. Confirme o pagamento aceito e recusado, o webhook, a liberação da franquia, a prévia proporcional, a troca agendada, o cancelamento e a reativação. No Premium Mensal confira três faturas de R$ 29,90 e a quarta de R$ 39,90. Abra uma sessão nova para conferir o Checkout sem Link. Siga o [roteiro de homologação integrada](HOMOLOGACAO-COMERCIAL-INTEGRADA.md).
- [ ] Se Pix fizer parte da oferta de lançamento, homologue também as quatro ofertas Pix, vencimento, troca com crédito, expiração, abandono e confirmação do webhook. **O Pix de produção depende da chave `PLANET_PIX_LIVE_ENABLED=1`, desligada por padrão.** Publicar a versão ou configurar um Price ID live não libera o Pix de produção.
- [ ] Valide a proteção de cartão contra duplicidade no caminho live antes de ativar vendas. A versão candidata executa a conciliação de cartão também em live quando o ambiente e as credenciais live forem autorizados. Verifique no painel a permissão de leitura de assinaturas e de sessões Checkout, inclusive a listagem por cliente. Os testes simulados do ramo live não substituem essa conferência.
- [ ] Confira um Android com Chrome e um iPhone com Safari. Instale pela opção de adicionar à tela inicial, abra pelo ícone e faça login, teste câmera/galeria e confirme retorno do Checkout ao aplicativo ou ao navegador. O teste no navegador de computador não substitui a instalação no aparelho.

## 2. Implantação autorizada e validação

- [ ] Antes de publicar, confira no Dashboard Stripe live a habilitação de pagamentos da conta, as permissões da chave, os quatro Price IDs, o cupom, o Portal e o endpoint assinado `/api/stripe/webhook/live`. Mantenha os preços e os mapeamentos existentes. Confirme a separação de chaves e dados entre os ambientes.
- [ ] Siga [publicação e reversão](PUBLICACAO-PRODUCAO.md) com o serviço de produção e o volume existentes. Inicialize com `PLANET_STRIPE_LIVE_ENABLED=0` e a automação de reembolso desativada. A publicação da versão e a ativação financeira são decisões separadas.
- [ ] Após o deploy autorizado, confira HTTPS e `/health`, volume persistente, catálogo, login, envio de confirmação, Gemini, documentos jurídicos, páginas de preços e navegação em celular. Reconfirme o SHA e o ID do deploy.
- [ ] Só após concluir os bloqueios financeiros e receber autorização específica, habilite as vendas na Stripe e monitore os primeiros eventos pagos, recusados e sem vínculo. Se Pix ainda estiver restrito a staging, mantenha a oferta pública coerente com os meios efetivamente disponíveis.

## 3. Reversão

- [ ] Se um teste essencial falhar, suspenda novas contratações e preserve o recebimento de webhooks quando possível. Registre os eventos que chegaram durante a janela de incidente.
- [ ] Reverta para o deploy funcional registrado, mantendo o volume atual quando a compatibilidade tiver sido validada. Reconfirme `/health`, login e estado das assinaturas.
- [ ] Se precisar restaurar dados, restaure em outro volume e reconcilie as gravações e eventos Stripe ocorridos desde o snapshot antes de trocar o volume. Rollback de código não reverte cobranças ou alterações já efetuadas na Stripe.
