# Google OAuth no PLANET-IA staging

1. Use um projeto Google Cloud de homologação. Em **Google Auth Platform**, configure nome, e-mail de suporte e desenvolvedor, e **Audience → External → Testing**. Adicione os e-mails das contas Google de QA como **Test users** se a tela de consentimento exigir. Os escopos usados são apenas `openid` e `email`.
2. Em **Clients**, crie um **Web application**. Em **Authorized redirect URIs**, cadastre exatamente `https://DOMINIO-HTTPS-DO-STAGING/conta/google/callback`. Use a origem HTTPS de `PLANET_PUBLIC_ORIGIN` do serviço, com o mesmo host e sem barra extra. O fluxo web é server-side e dispensa JavaScript origins.
3. No Railway, abra **pacific-peace → staging → lucky-vitality → Variables**. Configure `PLANET_GOOGLE_CLIENT_ID` com o ID web e `PLANET_GOOGLE_CLIENT_SECRET` com seu segredo. Mantenha `PLANET_PUBLIC_ORIGIN` igual à origem usada no redirect. Aplique a configuração exclusivamente nesse serviço. O botão web fica oculto até haver configuração HTTPS e credenciais.
4. Para Android, crie também um **Android OAuth client** no mesmo projeto Google Cloud. Use o pacote `br.com.planetia.staging` e o SHA-1 obtido com `./gradlew :app:signingReport` para o APK efetivamente instalado. Com outra assinatura ou pacote, cadastre o par correspondente. O Android pede um ID token para o client ID **web** desse projeto e não recebe o segredo. O aparelho precisa de Google Play Services e de um servidor HTTPS de staging configurado no aplicativo.
5. Teste em navegador, PWA e Android com uma conta Google nova. Confirme que entrou sem código por e-mail e que uma nova autenticação mantém o mesmo ID. Para uma conta PLANET-IA existente, abra **Entrar → Vincular conta Google** (também disponível em **Privacidade**), confirme o e-mail e a senha e selecione no Google o mesmo endereço. Uma conta tradicional ainda não verificada pode concluir a verificação dessa forma. Confirme que assinatura e histórico aparecem sob o mesmo ID.
6. Teste recusa e cancelamento no Google, e-mail incompatível, logout e login por senha. Nunca copie segredos, códigos OAuth, ID tokens ou cookies para chamados. Caso o proxy tenha logs de acesso próprios, mantenha a consulta do callback fora dos logs.

Contas criadas pelo Google não têm senha inicial. Para excluir a conta, basta entrar de novo com o Google: a exclusão fica liberada sem senha por 10 minutos nessa sessão. Para usar login por senha, defina uma senha pela recuperação tradicional.

## Identificador `br.com.planetia`

O servidor não muda: ele valida o ID token contra o client ID **web** (`PLANET_GOOGLE_CLIENT_ID`), e o pacote Android não entra nessa validação. O que muda é só o cadastro de clientes Android no Google Cloud, porque o Google Play Services recusa o login (erro "developer console is not set up correctly" ou "No credentials available") quando o par pacote + SHA-1 do app instalado não está cadastrado.

| App instalado | Pacote | SHA-1 a cadastrar | Projeto Google Cloud |
|---|---|---|---|
| APK de staging (debug) | `br.com.planetia.staging` | O da máquina que gerou o APK (`./gradlew :app:signingReport`, variante `debug`) | Homologação |
| AAB enviado à Play (teste fechado/produção) | `br.com.planetia` | **Play Console → Teste e lançamento → Integridade do app → Assinatura de apps → Certificado da chave de assinatura do app** | Produção (o mesmo do client ID web de produção) |
| AAB/APK assinado localmente com a chave de upload | `br.com.planetia` | Certificado da chave de upload (mesma tela) | Produção |

Os clientes Android antigos (`com.plantia`, `com.plantia.staging`) podem ser apagados depois que ninguém usar mais esses APKs. As configurações do Stripe não fazem parte deste procedimento.
