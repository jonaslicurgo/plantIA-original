# Publicação na Google Play e na App Store

Plano consolidado (custos, prazos, pagamentos, decisões): `docs/PLANO-LOJAS.md`. Veja também: ficha e segurança dos dados em `docs/GOOGLE-PLAY-FICHA.md`, estudo iOS em `docs/IOS-ESTUDO.md` e roteiro de Resend, Stripe e D-U-N-S em `docs/ROTEIRO-SERVICOS.md`.

## Estado atual

| Item | Situação |
|---|---|
| Alvo da API | `targetSdk` e `compileSdk` 36. A Google Play exige API 36 para apps novos e atualizações desde 31/08/2026. |
| Build de loja | `bundleRelease` gera o AAB apontando para a origem de produção informada no build. Sem origem, o build de loja falha. |
| Assinatura | Chave de upload fora do repositório, por propriedades Gradle ou variáveis de ambiente. Use a Play App Signing. |
| Exclusão de conta | Configurações → **Excluir conta** abre `/privacidade#excluir`. Contas criadas só com Google entram de novo com Google na página e excluem em até 10 minutos, sem senha. Contas com cobrança vinculada são orientadas ao Suporte. |
| Pagamentos | O app Android não vende planos nem tem links para compra. Ele mostra o plano e a franquia de uma conta. Isso evita exigir o Google Play Billing. Não adicione botões, preços ou links para `/assinatura` no app sem integrar o Play Billing. |
| Câmera | Opcional (`uses-feature required=false`). Sem câmera traseira, o app usa a frontal; sem câmera, só a galeria. |
| Notificações | Respeitam a permissão do Android 13+ sem encerrar o app. |
| iOS | Não há app iOS. O iPhone usa o PWA pelo Safari. Publicar na App Store exige um app nativo ou um invólucro com recursos próprios (diretriz 4.2) e, para vender planos dentro dele, In-App Purchase (diretriz 3.1.1). |

## Gerar o pacote da Google Play

Na pasta `android/PlantIAAndroid`, com o Android SDK 36 e o JDK 21:

```bash
./gradlew bundleRelease \
  -PplanetProductionOrigin=https://SEU_DOMINIO/ \
  -PplanetVersionCode=1 -PplanetVersionName=1.0.0 \
  -PplanetUploadStoreFile=/caminho/seguro/upload.jks \
  -PplanetUploadKeyAlias=upload
```

Senhas: `PLANET_UPLOAD_STORE_PASSWORD` e `PLANET_UPLOAD_KEY_PASSWORD` no ambiente. Nunca grave a chave nem as senhas no repositório. O AAB fica em `app/build/outputs/bundle/release/app-release.aab`. Aumente `planetVersionCode` a cada envio.

## Antes do primeiro envio

1. **Identificador do app:** `br.com.planetia` (depuração: `br.com.planetia.staging`). Não pode mudar depois do primeiro envio. O pacote Kotlin continua `com.plantia`, o que não aparece na loja. No Google Cloud, cadastre um cliente OAuth Android para `br.com.planetia` com o SHA-1 da **chave de assinatura da Play App Signing** (Play Console → Integridade do app) e outro com o SHA-1 da chave de upload, se testar o AAB assinado localmente. Quem tinha o APK `com.plantia.staging` instala o novo como outro app: entra de novo e refaz os lembretes; as plantas ficam no servidor.
2. **Ficha da loja.** Nome, descrição curta e completa, ícone 512×512, imagem de destaque 1024×500 e capturas de tela de celular.
3. **Política de privacidade:** `https://SEU_DOMINIO/privacidade`. **Exclusão de conta (URL web):** `https://SEU_DOMINIO/privacidade#excluir`.
4. **Segurança dos dados.**
   - **Dados coletados:** e-mail (conta), fotos enviadas para identificação (processadas pelo servidor e pelo provedor de IA), anotações das plantas e dados de uso da franquia.
   - **Transmissão:** tudo é enviado por HTTPS.
   - **Exclusão:** pode ser solicitada.
5. **Classificação de conteúdo, público-alvo e anúncios.** Questionários do Play Console. O app não tem anúncios.
6. **Teste fechado.** Contas pessoais novas precisam de um teste fechado com testadores antes da produção.
7. **Teste em dispositivo.** Teste em pelo menos um Android 10 e um Android 15 ou 16: login por e-mail e Google, câmera, galeria, identificação, lembretes de rega, Configurações → Excluir conta.

## App Store (iOS)

Não há projeto iOS neste repositório. Caminho recomendado:

1. Lance pela web (PWA) e pela Google Play.
2. Para a App Store, decida entre um app nativo e um invólucro (Capacitor ou similar) com recursos nativos: câmera, notificações e Sign in with Apple. Se houver login com Google, a Apple exige oferecer também Sign in with Apple.
3. Venda de planos no iOS exige In-App Purchase, ou nenhuma venda nem link de compra no app.
