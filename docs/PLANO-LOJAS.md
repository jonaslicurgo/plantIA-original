# Plano de publicação: Google Play e App Store

Documento interno (14/12/2026). Consolida e atualiza `PUBLICACAO-LOJAS.md`,
`GOOGLE-PLAY-FICHA.md`, `IOS-ESTUDO.md` e `ROTEIRO-SERVICOS.md`. Nada aqui foi
contratado nem iniciado: cada passo com custo depende de autorização do
proprietário.

## 1. Princípios

- **Reaproveitar o que existe.** O servidor (API e páginas em 12 idiomas) atende
  as duas lojas sem alteração de regras. O Android já é um app nativo pronto.
  O iOS reaproveita as páginas web dentro de um app com recursos nativos.
- **Preços e assinaturas não mudam.** Os apps das lojas **não vendem planos, não
  mostram preços e não têm links de compra**. Quem assina pela web usa a
  assinatura no app. Isso já é a regra do Android e dispensa cobrança pela loja.
  Assim não há comissão de loja e não é preciso integrar o Google Play Billing
  nem o In-App Purchase.
- **Nenhuma funcionalidade nova no app web agora.** O trabalho iOS fica num
  projeto separado e só entra em produção com autorização.

## 2. Google Play (Android)

### O que já está pronto

| Item | Situação |
|---|---|
| App nativo | `android/PlantIAAndroid`, Kotlin + Compose, `br.com.planetia`, Android 10+ (minSdk 29), targetSdk 36 (exigência atual da loja) |
| Pacote de loja | `bundleRelease` gera o AAB apontando para a origem de produção; assinatura fora do repositório |
| Ficha da loja | Textos pt-BR, en, es; segurança dos dados; permissões; questionários: `GOOGLE-PLAY-FICHA.md` |
| Exclusão de conta | No app e na web (`/privacidade#excluir`), inclusive contas Google |
| Pagamentos | O app não vende; sem Play Billing |

### O que falta

| # | Passo | Quem | Custo | Prazo |
|---|---|---|---|---|
| 1 | Criar conta no Play Console. **Pessoa física:** verificação de identidade. **Organização:** D-U-N-S (gratuito, pode levar até 30 dias) e dispensa o teste fechado obrigatório. | Proprietário | Taxa única de inscrição (US$ 25; confirmar no cadastro) | 2 a 30 dias |
| 2 | Atualizar a origem do build para `https://app-planet.meuqi.ia.br/` e gerar o AAB assinado (chave de upload guardada fora do repositório) | Desenvolvimento | Nenhum | 1 dia |
| 3 | Cliente OAuth Android no Google Cloud com o SHA-1 da Play App Signing (login Google no app) | Proprietário, com roteiro | Nenhum | 1 dia |
| 4 | Ficha: ícone 512×512, destaque 1024×500, capturas de tela de celular, URLs de privacidade e exclusão no domínio novo | Desenvolvimento prepara; proprietário revisa | Nenhum | 2 dias |
| 5 | Questionários: classificação de conteúdo, público-alvo, segurança dos dados, anúncios (não há) | Proprietário, com respostas prontas | Nenhum | 1 dia |
| 6 | **Conta pessoal criada depois de 13/11/2023:** teste fechado com pelo menos 12 testadores inscritos por 14 dias seguidos antes de pedir a produção | Proprietário convida | Nenhum | 14+ dias |
| 7 | Teste físico: login por e-mail e Google, câmera, galeria, identificação, lembretes, exclusão de conta (Android 10 e 15/16) | Proprietário (S25) + outro aparelho | Nenhum | 1 a 2 dias |
| 8 | Envio para produção e revisão | Proprietário | Nenhum | até ~7 dias |

**Prazo total estimado:** 3 a 5 semanas como pessoa física (por causa do teste
fechado); 1 a 2 semanas como organização, depois de obtido o D-U-N-S.

## 3. App Store (iPhone)

### Por que um app

A investigação de 14/12 (ver `ESTADO.md`) confirmou que nenhuma página web
consegue abrir uma confirmação de instalação no iPhone. A WebKit recusa essa API
de propósito (WebKit/standards-positions #619), e o iOS 27 não mudou isso. A
experiência igual à do Android ("Obter" → Face ID → ícone) só existe com um app
na App Store. A faixa da Apple no topo do Safari (Smart App Banner) leva o
visitante do site ao app.

### Abordagem recomendada: app iOS com recursos nativos sobre as páginas atuais

- **Reaproveitamento:** cerca de 90%. Todas as telas web, os 12 idiomas, login,
  jardim, biblioteca e assinaturas vêm do servidor atual.
- **Parte nativa (exigida pela diretriz 4.2, contra apps que só "embrulham" o
  site):** câmera nativa para identificação, lembretes de rega locais (como no
  Android), tela sem conexão e compartilhamento.
- **Sign in with Apple (diretriz 4.8):** obrigatório porque o app oferece login
  com Google. Exige um endpoint novo no servidor, seguindo o mesmo modelo do
  Google. Será uma funcionalidade nova, a ser desenvolvida só depois de
  autorizada.
- **"Modo loja" no servidor:** quando a página é aberta pelo app iOS, esconder
  preços, `/assinatura` e links de compra (a mesma regra do Android, coberta
  por testes).

### Pagamentos no iOS (decisão do proprietário)

| Opção | Comissão Apple | Efeito |
|---|---|---|
| **A. Não vender no app (recomendado, igual ao Android)** | Nenhuma | Quem assina pela web usa no app (diretriz 3.1.3(b), serviços multiplataforma). Preços atuais preservados. |
| B. Link para o site (regra do Brasil, desde 06/2026) | 15% sobre as compras feitas pelo link | Exige adesão às regras do Brasil e controle de idade (menores de 18 não podem ver o link). |
| C. In-App Purchase | 10% ou 21% (Brasil), mais 5% de processamento | Exige recriar os planos na Apple e conciliar com o Stripe. Muda a operação comercial. |

### O que falta

| # | Passo | Quem | Custo | Prazo |
|---|---|---|---|---|
| 1 | Apple Developer Program. **Pessoa física:** rápido; o nome do proprietário aparece como vendedor. **Organização:** D-U-N-S e CNPJ; aparece "PLANET-IA". | Proprietário | **US$ 99/ano** | 1 dia a 3 semanas |
| 2 | Projeto iOS no repositório, com câmera, lembretes, tela offline e Smart App Banner | Desenvolvimento | Nenhum | 2 a 3 semanas |
| 3 | Compilação: GitHub Actions com máquina macOS (gratuito para repositório público; se o repositório ficar privado, há cota limitada) **ou** um Mac | Desenvolvimento | Nenhum no repositório público | — |
| 4 | Sign in with Apple no servidor, com testes | Desenvolvimento (após autorização) | Nenhum | 3 a 5 dias |
| 5 | Chaves no portal da Apple: App ID `br.com.planetia`, Sign in with Apple, certificados (guardados como segredos, nunca no repositório) | Proprietário, com roteiro | Incluso na anuidade | 1 dia |
| 6 | TestFlight interno (iPhone da esposa do proprietário), depois externo | Proprietário | Gratuito | 1 a 2 semanas |
| 7 | Ficha: ícone 1024×1024, capturas de iPhone 6,9", descrição, palavras-chave, URL de suporte e privacidade, rótulo de privacidade, `PrivacyInfo.xcprivacy`, classificação etária | Desenvolvimento prepara; proprietário revisa | Nenhum | 2 dias |
| 8 | Revisão: conta de teste para a Apple e notas explicando os recursos nativos | Proprietário envia | Nenhum | 1 a 3 dias por envio (pode haver recusas pela 4.2) |

**Prazo total estimado:** 5 a 8 semanas.

## 4. Documentação comum às duas lojas

- Política de privacidade e termos no domínio `app-planet.meuqi.ia.br` (hoje
  **minutas**: a indicação de minuta só sai depois da validação jurídica).
- Dados do responsável legal (nome ou razão social, CNPJ se houver, endereço de
  contato) informados pelo proprietário. Nada é inventado.
- E-mail de suporte: planetia.contato@gmail.com.
- Exclusão de conta pela web e no app (pronto).
- Respostas de privacidade e segurança dos dados (prontas em
  `GOOGLE-PLAY-FICHA.md`; servem de base para o rótulo da Apple).
- Conta de demonstração para os revisores, sem dados de clientes.

## 5. Custos

| Item | Valor | Tipo |
|---|---|---|
| Google Play Console | US$ 25 | Uma vez |
| Apple Developer Program | US$ 99 | Por ano |
| D-U-N-S (se organização) | Gratuito | — |
| Compilação iOS (GitHub Actions macOS, repositório público) | Gratuito | — |
| Comissões das lojas | Zero, se os apps não venderem (opção A) | — |

Valores informados pelas lojas na data da pesquisa; confirme no momento do
cadastro. Nenhum foi pago.

## 6. Ordem sugerida

1. Lançamento comercial pela web (PWA), como hoje.
2. Google Play: o app já existe; falta conta, ficha e teste fechado.
3. App Store: depois da autorização da anuidade e da escolha de pagamentos
   (recomendado: opção A).

## 7. Decisões pendentes do proprietário

1. Conta de pessoa física ou organização (com D-U-N-S) em cada loja.
2. Autorizar a taxa do Google Play e a anuidade da Apple.
3. Pagamentos no iOS: opção A (recomendada), B ou C.
4. Autorizar o desenvolvimento do Sign in with Apple e do projeto iOS.

Fontes principais: WebKit standards-positions #619; Apple Newsroom, "Apple
announces changes to iOS in Brazil" (18/06/2026); Google Play Console Help
14151465 (teste fechado); App Review Guidelines 3.1.1, 3.1.3(b), 4.2, 4.8 e
5.1.1(v); Apple, "Promoting apps with Smart App Banners".
