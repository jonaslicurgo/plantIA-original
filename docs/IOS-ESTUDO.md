# Estudo: versão iOS do PLANET-IA

Objetivo: publicar na App Store reaproveitando o máximo do que já existe, sem
mudar preços, recursos nem regras comerciais.

## O que já existe e pode ser reaproveitado

| Peça | Situação | Reaproveitamento no iOS |
|---|---|---|
| Servidor (FastAPI) | API JSON completa usada pelo Android (`/api/plantas`, `/api/jardim`, `/api/biblioteca`, `/api/auth/*`…) e páginas web em 12 idiomas | 100% |
| Web/PWA | Funciona no Safari do iPhone, inclusive "Adicionar à Tela de Início" | Base do invólucro (opção A) |
| App Android (Kotlin + Compose + CameraX + Retrofit) | Específico de Android | Só a lógica e os textos (opção B ou C) |
| Exclusão de conta | No app e na web, inclusive contas Google | Atende a regra 5.1.1(v) da Apple |

## Regras da Apple que mudam o projeto

1. **4.2 Funcionalidade mínima.** Um site dentro de um invólucro costuma ser
   rejeitado. O app precisa de recursos nativos reais: câmera nativa, lembretes
   locais, tela offline, compartilhamento.
2. **4.8 Serviços de login.** Como há login com Google, o app precisa oferecer
   também uma opção de login com privacidade equivalente. Na prática:
   **Sign in with Apple**, que exige um endpoint novo no servidor.
3. **3.1.1 Compras.** Vender Plus ou Premium dentro do app exige In-App Purchase,
   com comissão da Apple de 15% a 30%. Alternativa adotada no Android: **o app
   iOS não vende, não mostra preços e não tem links de compra**. Quem assinou
   pela web usa a assinatura no app (regra 3.1.3(b), serviços multiplataforma).
   Isso preserva os preços atuais.
4. **5.1.1(v) Exclusão de conta.** Já atendida.
5. **Privacidade.** "Nutrition label" na App Store com as mesmas respostas da
   segurança dos dados da Google Play (`docs/GOOGLE-PLAY-FICHA.md`), e um
   manifesto de privacidade (`PrivacyInfo.xcprivacy`).

## Opções

### A. Invólucro Capacitor sobre o app web, com plugins nativos (recomendada)

- O app carrega as páginas do servidor de produção num WebView e usa plugins
  para câmera, notificações locais, Sign in with Apple e tela offline.
- **Reaproveitamento:** cerca de 90% (todas as telas web e os 12 idiomas).
- **Trabalho novo:**
  - projeto Capacitor (`ios/`);
  - ponte de câmera nativa;
  - lembretes de rega locais (o mesmo comportamento do Android);
  - tela offline;
  - endpoint `/api/auth/apple`, que valida o ID token da Apple como o Google
    já faz;
  - modo "app iOS" no servidor: esconde preços, `/assinatura` e links de
    compra quando a página é aberta pelo app. Os testes do Android já cobrem
    essa regra comercial.
- **Prazo:** 4 a 6 semanas, incluindo a revisão da Apple.
- **Risco:** rejeição pela 4.2 se a parte nativa parecer pouca. Mitigação: câmera
  e lembretes nativos e uma primeira tela nativa de identificação.

### B. Kotlin Multiplatform / Compose Multiplatform a partir do app Android

- Compartilha a lógica Kotlin e parte da interface Compose.
- Exige trocar Retrofit e OkHttp por Ktor, CameraX por câmera nativa iOS, e
  `SharedPreferences`/WorkManager por equivalentes multiplataforma.
- **Reaproveitamento:** 50–70% do app Android, mas refatora o Android também.
- **Prazo:** 10 a 14 semanas.
- **Risco:** mexe no app Android já pronto para a loja.

### C. App nativo SwiftUI consumindo a mesma API

- Melhor experiência no iPhone e menor risco na revisão da Apple.
- **Reaproveitamento:** 100% do servidor, 0% da interface.
- **Prazo:** 10 a 14 semanas, e depois dois apps nativos para manter.

**Recomendação:** A agora; reavaliar C se o iOS virar o canal principal.

## Requisitos e custos

| Item | Custo aproximado | Observação |
|---|---|---|
| Apple Developer Program | US$ 99/ano | Pessoa física ou organização. Para organização, D-U-N-S. |
| Mac com Xcode | Mac mini (compra) **ou** CI na nuvem | Codemagic e GitHub Actions têm runners macOS com cota gratuita ou paga por minuto; MacinCloud aluga um Mac por mês. Confira os preços atuais antes de contratar. |
| iPhone para teste | Um aparelho com iOS recente | O simulador não testa câmera real nem notificações reais. |
| TestFlight | Gratuito | Até 10.000 testadores externos. |
| Sign in with Apple | Gratuito | Configurado no portal da Apple: Service ID, chave `.p8`. |
| Desenvolvimento | 4–6 semanas (A) | Sem custo de serviço se feito internamente. |

## Passos (opção A)

1. **Você:** conta Apple Developer (com D-U-N-S se for empresa).
2. **Desenvolvimento, sem depender de você:**
   - modo "app iOS" no servidor, sem preços nem links de compra, com testes;
   - endpoint Sign in with Apple, com testes simulados;
   - projeto Capacitor com câmera, lembretes e tela offline.
3. **Você:** Mac ou CI macOS; App ID `br.com.planetia`; chaves de Sign in with Apple.
4. TestFlight interno, depois externo.
5. Envio para revisão, com conta de teste e notas explicando os recursos nativos.

Nada disso foi iniciado nesta branch: a opção precisa da sua escolha e de uma
conta Apple.
