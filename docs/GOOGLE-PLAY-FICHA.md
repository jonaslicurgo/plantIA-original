# Google Play: ficha da loja, segurança dos dados e checklist

Respostas prontas para o Play Console, conferidas com o código desta branch.
Complementa `docs/PUBLICACAO-LOJAS.md` (build, assinatura, identificador).

> **Regra comercial do app Android.** O app não vende planos, não mostra preços
> e não tem links de compra. Por isso a ficha também não fala de preços, Premium
> ou Plus. Mencionar compra fora do app numa ficha de app sem Google Play Billing
> é motivo comum de rejeição.

## 1. Dados do app

| Campo | Valor |
|---|---|
| Nome do app (até 30) | `PLANET-IA: identificar plantas` |
| Pacote | `br.com.planetia` |
| Categoria | Casa e decoração (alternativa: Educação) |
| Tags sugeridas | Plantas, Jardinagem, Identificação |
| E-mail de contato | `planetia.contato@gmail.com` (contato oficial; editável no painel em Suporte) |
| Site | `https://SEU_DOMINIO/` |
| Política de privacidade | `https://SEU_DOMINIO/privacidade` |
| Exclusão de conta (URL) | `https://SEU_DOMINIO/privacidade#excluir` |
| Anúncios | Não contém anúncios |
| Compras no app | Não |

## 2. Textos da ficha

Os 12 idiomas do app podem ter ficha própria. Abaixo, pt-BR (principal), inglês
e espanhol. Os demais podem usar a tradução do Play Console, revisada por
alguém fluente antes de publicar.

### Português (Brasil)

**Descrição curta (até 80):**
Identifique plantas por foto, veja sinais de problemas e organize os cuidados.

**Descrição completa (até 4.000):**

```
Descubra o universo das plantas com uma única foto.

O PLANET-IA usa inteligência artificial para reconhecer a espécie da sua planta, apontar sinais de possíveis problemas e ajudar você a cuidar melhor do seu jardim.

COMO FUNCIONA
• Tire uma foto ou escolha uma imagem da galeria.
• A inteligência artificial analisa a imagem.
• Veja o nome da planta, informações botânicas e orientações de cuidado.

RECURSOS
• Identificação de plantas por foto.
• Avaliação de saúde: sinais de possíveis doenças, pragas ou falta de cuidados, com orientações.
• Jardim virtual: organize suas plantas, anotações e tarefas de cuidado.
• Lembretes de rega no próprio aparelho.
• Biblioteca e enciclopédia botânica com nomes e referências.
• Entrada com e-mail ou com a conta Google.
• Disponível em 12 idiomas.

USO GRATUITO
Crie sua conta e faça consultas gratuitas todos os meses, sem cartão de crédito.

AVISO
As identificações e avaliações são estimativas feitas por inteligência artificial e podem conter erros. Não use o resultado para decidir se uma planta é comestível, medicinal ou segura para pessoas e animais.

PRIVACIDADE
Suas fotos são usadas para gerar a identificação e ficam vinculadas à sua conta. Você pode excluir a conta e os dados pelo próprio app, em Configurações → Excluir conta.
```

> Não cite o número de consultas gratuitas: ele é configurável pelo painel
> (hoje 3 por mês) e a ficha ficaria desatualizada.

### English

**Short description:** Identify plants from a photo, spot signs of problems and organize their care.

```
Discover the world of plants with a single photo.

PLANET-IA uses artificial intelligence to recognize your plant's species, point out signs of possible problems and help you take better care of your garden.

HOW IT WORKS
• Take a photo or pick one from your gallery.
• The AI analyzes the image.
• See the plant's name, botanical information and care guidance.

FEATURES
• Plant identification from a photo.
• Health check: signs of possible diseases, pests or care issues, with guidance.
• Virtual garden: organize your plants, notes and care tasks.
• Watering reminders on your device.
• Botanical library and encyclopedia with names and references.
• Sign in with email or your Google account.
• Available in 12 languages.

FREE TO USE
Create an account and get free queries every month, no credit card required.

NOTICE
Identifications and health checks are AI estimates and may be wrong. Do not rely on them to decide whether a plant is edible, medicinal or safe for people and pets.

PRIVACY
Your photos are used to produce the identification and stay linked to your account. You can delete your account and its data in the app, under Settings → Delete account.
```

### Español

**Descripción breve:** Identifica plantas con una foto, detecta problemas y organiza sus cuidados.

```
Descubre el mundo de las plantas con una sola foto.

PLANET-IA usa inteligencia artificial para reconocer la especie de tu planta, señalar posibles problemas y ayudarte a cuidar mejor tu jardín.

CÓMO FUNCIONA
• Toma una foto o elige una de la galería.
• La inteligencia artificial analiza la imagen.
• Consulta el nombre de la planta, información botánica y consejos de cuidado.

FUNCIONES
• Identificación de plantas por foto.
• Evaluación de salud: señales de posibles enfermedades, plagas o falta de cuidados, con orientación.
• Jardín virtual: organiza tus plantas, notas y tareas de cuidado.
• Recordatorios de riego en el propio dispositivo.
• Biblioteca y enciclopedia botánica con nombres y referencias.
• Inicio de sesión con correo o con tu cuenta de Google.
• Disponible en 12 idiomas.

USO GRATUITO
Crea tu cuenta y haz consultas gratuitas cada mes, sin tarjeta de crédito.

AVISO
Las identificaciones y evaluaciones son estimaciones de inteligencia artificial y pueden contener errores. No las uses para decidir si una planta es comestible, medicinal o segura para personas y animales.

PRIVACIDAD
Tus fotos se usan para generar la identificación y quedan vinculadas a tu cuenta. Puedes eliminar la cuenta y sus datos en la app, en Ajustes → Eliminar cuenta.
```

## 3. Recursos gráficos (dependem de você ou de um designer)

| Recurso | Especificação |
|---|---|
| Ícone | 512×512 PNG 32 bits, até 1 MB. Use o mesmo desenho do `mipmap` do app. |
| Imagem de destaque | 1024×500 PNG ou JPG, sem transparência. |
| Capturas de celular | 2 a 8, proporção 9:16, lado menor ≥ 320 px (recomendado 1080×1920). Sugestão: câmera, resultado da identificação, avaliação de saúde, Jardim virtual, lembretes, biblioteca. |
| Capturas de tablet | Opcionais. Sem elas o app aparece com menos destaque em tablets. |

Capturas devem mostrar o app real, sem preços nem telas de assinatura.

## 4. Segurança dos dados (formulário do Play Console)

**Visão geral**

| Pergunta | Resposta |
|---|---|
| O app coleta ou compartilha dados do usuário? | Sim |
| Todos os dados são criptografados em trânsito? | Sim (HTTPS; o build de loja recusa origem sem HTTPS) |
| Os usuários podem pedir a exclusão dos dados? | Sim: no app (Configurações → Excluir conta) e pela URL web |
| Conta criada no app? | Sim, por e-mail e senha ou Google |

**Tipos de dados**

| Tipo (nome no Console) | Coletado | Compartilhado | Opcional? | Finalidades |
|---|---|---|---|---|
| Informações pessoais → Endereço de e-mail | Sim | Não | Obrigatório | Funcionalidade do app; Gerenciamento da conta |
| Informações pessoais → IDs do usuário (ID da conta Google, quando usado) | Sim | Não | Opcional | Gerenciamento da conta |
| Fotos e vídeos → Fotos | Sim | Não* | Obrigatório para identificar | Funcionalidade do app |
| Atividade no app → Outro conteúdo gerado pelo usuário (anotações, tarefas, perfil das plantas) | Sim | Não | Opcional | Funcionalidade do app |
| Atividade no app → Outras ações (contagem de consultas da franquia) | Sim | Não | Obrigatório | Funcionalidade do app |

\* As fotos são enviadas à API Gemini do Google para gerar a identificação. Pela
definição da Google Play, transferir dados a um **prestador de serviço** que os
processa em nome do desenvolvedor não é "compartilhamento". Isso só vale se o
contrato da API não permitir uso dos dados pelo Google para fins próprios:
confira os termos da conta Gemini usada em produção (o plano pago da API não usa
os dados para treinar modelos; o gratuito pode usar). Se usar o plano gratuito,
marque Fotos como **compartilhadas**.

**Não coletados pelo app Android:** localização, contatos, telefone, nome real,
informações financeiras, saúde humana, mensagens, áudio, arquivos, agenda,
identificadores do aparelho, registros de falhas e diagnóstico (não há
Crashlytics nem analytics).

## 5. Permissões e justificativas

| Permissão | Uso | Declaração no Console |
|---|---|---|
| `CAMERA` | Fotografar a planta. Pedida só ao abrir a câmera; sem ela, a galeria continua funcionando. | Nenhuma declaração especial |
| `INTERNET` | Falar com o servidor do PLANET-IA. | Nenhuma |
| `POST_NOTIFICATIONS` | Lembretes de rega (Android 13+). Recusar não impede o uso do app. | Nenhuma |

O app não pede localização, armazenamento amplo, contatos, SMS, alarmes exatos
nem acessibilidade. A galeria usa o seletor de arquivos do sistema (`GetContent`), que dispensa
permissão de armazenamento.

## 6. Demais questionários

| Questionário | Resposta sugerida |
|---|---|
| Classificação de conteúdo (IARC) | Categoria "Referência, notícias ou educação" / utilitário. Sem violência, sexo, linguagem imprópria, drogas, jogos de azar ou interação entre usuários. Resultado esperado: Livre / PEGI 3. |
| Público-alvo | **18+ recomendado.** Os Termos atuais não fixam idade mínima; incluir menores de 13 obriga a seguir a política Families. Se quiser 13+, ajuste os Termos antes. **Decisão sua.** |
| Apps de notícias | Não |
| Apps de saúde | Não (a "saúde" é das plantas) |
| Apps financeiros | Não |
| Governo | Não |
| ID de publicidade | Não usa (não há SDK de anúncios ou analytics) |
| Acesso ao app para revisão | Forneça uma conta de teste (e-mail e senha) já verificada e com franquia disponível, apontando para a **produção**. **Depende de você.** |
| Conteúdo gerado por IA | O app gera texto por IA a partir de fotos do usuário. Os resultados não são compartilhados com outros usuários. Mantenha o aviso de erro na descrição e um canal de denúncia (Suporte). |

## 7. Checklist de publicação

**Feito nesta branch**

- [x] `targetSdk`/`compileSdk` 36, AAB de release gerado, lint sem erros
- [x] Identificador definitivo `br.com.planetia`
- [x] Assinatura de upload configurável fora do repositório
- [x] Build de loja bloqueado sem origem de produção HTTPS
- [x] Exclusão de conta no app e na web, inclusive contas só Google
- [x] Permissões mínimas e câmera opcional
- [x] Notificações respeitando a permissão do Android 13+
- [x] App sem compra nem links de compra (dispensa Google Play Billing)
- [x] 12 idiomas no app

**Depende de você**

- [ ] Conta de desenvolvedor Google Play (US$ 25, única). Para organização, D-U-N-S (ver `docs/ROTEIRO-SERVICOS.md`).
- [ ] Domínio de produção no ar com `/privacidade` acessível sem login
- [ ] Chave de upload gerada e guardada fora do repositório; Play App Signing ativado
- [ ] Cliente OAuth Android para `br.com.planetia` com o SHA-1 da Play App Signing
- [ ] Ícone 512, imagem de destaque e capturas de tela
- [x] E-mail público de suporte: `planetia.contato@gmail.com`
- [ ] Decisão de público-alvo (18+ ou ajustar Termos)
- [ ] Conferir o plano da API Gemini para a resposta de "compartilhamento" de fotos
- [ ] Conta de teste para a revisão
- [ ] Conta pessoal criada após nov/2023: teste fechado com pelo menos 12 testadores por 14 dias seguidos antes de pedir acesso à produção
- [ ] Teste em aparelho real (Android 10 e Android 15/16): login por e-mail e Google, câmera, galeria, identificação, lembretes, Excluir conta
