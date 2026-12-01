# Publicação e reversão do PLANET-IA

## Antes de publicar

1. Fixe o SHA aprovado e registre o ID do último deploy funcional de produção, o comando de inicialização e a referência do volume. Faça um snapshot consistente de `plantia.db`, `uploads/` e do catálogo, com as escritas suspensas ou por mecanismo de snapshot consistente. Restaure uma cópia em um volume isolado. Verifique `PRAGMA integrity_check`, contagens de registros, amostra de fotos e a inicialização. Preserve a cópia original.
2. Confira em uma cópia se o banco de produção já tem vínculo Stripe e registros legados. A associação `test` impede iniciar em `live`. Se houver dados Stripe sem classificação, a ativação live exige revisão. Preserve usuários, históricos e objetos Stripe existentes. Não copie o banco de staging nem altere manualmente o vínculo de modo.
3. Homologue alterações no Stripe Sandbox com pagamento aprovado e recusado, renovação agendada, desfazimento, cancelamento ao fim do ciclo e retomada. Confirme recebimento dos webhooks. No painel Stripe live, confirme a elegibilidade da empresa, os quatro Price IDs, a promoção do Premium Mensal e o Portal live. O Portal deve manter a atualização de plano desabilitada, pois a troca com prévia é operada pelo PLANET-IA.

## Implantação em duas etapas

1. Após autorização, configure exclusivamente o serviço de produção para usar `ops/production/railway.toml`. A imagem usa `python -m scripts.run_production`, um processo e verificação em `/health`. O staging continua usando `ops/staging/railway.toml`.
2. Configure `PLANET_DEPLOYMENT=production`, `PLANET_STRIPE_MODE=live`, `PLANET_STRIPE_LIVE_ENABLED=0`, a origem HTTPS canônica em `PLANET_PUBLIC_ORIGIN` e `PLANET_DATA_DIR` com o mesmo caminho de `RAILWAY_VOLUME_MOUNT_PATH`. O Railway fornece `PORT`. O volume deve conter o banco SQLite existente e a pasta `uploads/`.
3. Use `PLANET_REQUIRE_VERIFIED_EMAIL=1`, remetente verificado em `PLANET_RESEND_FROM` e credenciais separadas em `PLANET_RESEND_API_KEY`, `GEMINI_API_KEY` e, para OAuth, `PLANET_GOOGLE_CLIENT_ID` e `PLANET_GOOGLE_CLIENT_SECRET`. Configure `PLANET_PRIVACY_CONTACT` e o callback HTTPS `/conta/google/callback`. Mantenha cookies seguros, sem `PLANET_INSECURE_LOCAL_HTTP=1`. Valide o serviço com faturamento desligado.
4. Configure os Price IDs live no catálogo comercial, mantendo os mapeamentos originais necessários à conciliação. Configure `PLANET_STRIPE_LIVE_KEY`, `PLANET_STRIPE_LIVE_WEBHOOK_SECRET`, `PLANET_STRIPE_LIVE_PORTAL_CONFIGURATION` e `PLANET_STRIPE_LIVE_PREMIUM_INTRO_COUPON`. A chave live precisa permitir as operações Stripe usadas no Sandbox, incluindo prévias de fatura, atualização de assinatura e leitura, criação, atualização e liberação de agendamentos.
5. Configure `/api/stripe/webhook/live` com o segredo do endpoint live e os eventos de assinatura e fatura já documentados. Após uma autorização específica para cobranças, habilite `PLANET_STRIPE_LIVE_ENABLED=1`. Confira Checkout, acesso, webhooks e gestão da assinatura. Use o [guia da promoção](PREMIUM-PROMO-STRIPE.md) para conferir a contratação do Premium Mensal brasileiro.

## Reversão

1. Para interromper novas compras e trocas, se o serviço estiver operacional, desabilite as ofertas no catálogo. Preserve seus mapeamentos para os webhooks. Em uma emergência que exija desligar toda a integração, use `PLANET_STRIPE_LIVE_ENABLED=0` e monitore as retentativas de webhooks, pois o processamento também fica indisponível.
2. Reverta para o último deploy funcional de produção registrado. Mantenha o volume atual se o ensaio tiver confirmado a compatibilidade da versão anterior com o esquema. Se a reversão retirar o processamento de eventos live, monitore os eventos pendentes e reprocesse-os com a versão compatível.
3. Restaure o snapshot para outro volume apenas quando a reversão do código não bastar. Compare os dados e reconcilie eventos Stripe, assinaturas e gravações ocorridas após o snapshot antes de trocar o volume. Cobranças confirmadas e alterações já feitas na Stripe exigem conciliação própria.
