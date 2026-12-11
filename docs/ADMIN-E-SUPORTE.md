# PLANET-IA ADMIN e central de atendimento

## Configuração em staging

No mesmo serviço Railway de staging, adicione um domínio HTTPS adicional
para operadores. Defina PLANET_ADMIN_ORIGIN com essa origem exata, distinta
de PLANET_PUBLIC_ORIGIN. Exemplos: https://admin-staging.example.com e
https://app-staging.example.com. As duas origens usam o volume e o banco
atuais do serviço. As rotas de atendimento administrativo retornam 404 no domínio público.
Sem origem administrativa configurada, o painel comercial conserva
seu acesso anterior e o painel de atendimento fica desabilitado. A instalação
adiciona tabelas de atendimento de forma não destrutiva.

Use uma conta autorizada com e-mail já confirmado. A documentação existente
explica como configurar o primeiro administrador. O login no domínio
administrativo exige senha e código de oito dígitos enviado ao e-mail da conta.
O código expira em cinco minutos, vincula-se ao navegador que iniciou o login
e tem uso único. A sessão administrativa é separada e expira em oito horas.
A senha e a caixa de e-mail devem ser protegidas individualmente. O código
por e-mail não é autenticação resistente a phishing.

Mantenha PLANET_RESEND_API_KEY, PLANET_RESEND_FROM e PLANET_PUBLIC_ORIGIN
existentes. A entrega administrativa e de suporte requer um remetente
autorizado para os destinatários do ensaio. O código testa o mesmo transporte
Resend da verificação e da recuperação. As mensagens transacionais de
pagamento continuam sob as configurações do Stripe. O checkout, a gestão de
assinatura e as comunicações de recuperação existentes são preservados.

## Operação e custos

- O cliente abre Suporte e atendimento no menu da web e do PWA. Na versão
  Android nativa, o acesso fica em Configurações e abre a página HTTPS no
  navegador. Ela pode pedir uma sessão web. O Android não transfere o token
  ao navegador.
- Os limites por conta são cinco novos protocolos e 15 respostas por hora.
  Cada mensagem pode conter uma imagem JPEG, PNG ou WebP de até 2 MiB. Ela
  é validada e reprocessada para JPEG, sem nome original ou metadados de
  imagem. O acesso tem controle por titular ou perfil operacional.
- A confirmação é gravada na conversa. Para e-mails verificados, o Resend
  recebe uma tentativa logo após o registro e outras se necessárias, até
  seis no total. O painel mostra falhas definitivas. Cada notificação por
  e-mail informa o protocolo e vincula o cliente à conversa autenticada.
  O indicador em tela é atualizado enquanto a página estiver aberta.
- A tradução é sob demanda e usa a API de tradução local do navegador
  quando houver suporte ao par de idiomas. Em outros navegadores, a
  interface informa a indisponibilidade. Ela não envia texto ao servidor
  de IA, não usa créditos do cliente e pode baixar um pacote de idiomas.
- Os custos variáveis são principalmente a cota de envio do Resend e o
  volume para anexos. Mil anexos no teto de 2 MiB somariam até 1,95 GiB de
  dados antes do overhead. À tarifa de US$ 0,15 por GB-mês, representam
  aproximadamente US$ 0,31/mês de volume. O uso real depende do tamanho
  depois da recompressão. Não há novo provedor de IA para atendimento.
- Atendimentos, avisos e e-mails automáticos usam o idioma do protocolo.
  Os modelos são editáveis por categoria e idioma. Use os campos
  nome_cliente e protocolo entre chaves. Os modelos alterados se aplicam
  aos protocolos novos.
- Pendências anteriores de fontes, evidências botânicas e interface
  Android continuam na documentação da enciclopédia.

## Página pública e contatos

`/suporte` oferece perguntas frequentes e acesso às minutas jurídicas sem
autenticação. Abrir um protocolo, acompanhar a conversa e acessar anexos
exige sessão de cliente.

O e-mail oficial de contato é `planetia.contato@gmail.com`. Administradores
podem trocá-lo na fila de atendimento (campo "E-mail oficial de contato"),
sem alterar o código. Ele aparece em `/suporte` e em `/privacidade`. Também
vai como "Responder para" (Reply-To) em todos os e-mails do PLANET-IA, de
modo que as respostas dos clientes chegam a essa caixa. Ordem de prioridade:
1. o valor salvo no painel;
2. `PLANET_SUPPORT_EMAIL` (ou `PLANET_PRIVACY_CONTACT`, na Privacidade);
3. o contato oficial.

Campo vazio volta ao padrão.
Administradores configuram o WhatsApp na fila de atendimento com número
internacional completo. Um campo vazio oculta o botão. Cancelamento e
reembolso entram na fila pelo assunto específico e não acionam a Stripe.

## Capacidade e futura integração com IA

O registro e a confirmação em tela são imediatos. Notificações usam a
fila persistente, tarefas em lotes, retentativas limitadas e chaves de
idempotência. Consultas de fila e conversas são paginadas e usam índices.
Antes de operar com 100 mil assinantes, dimensione pelos tickets por
hora, tamanho dos anexos e cota Resend. Faça ensaio com picos, quedas e
crescimento do SQLite, com alertas de idade da fila, falhas definitivas
e espaço do volume. Se a contenção de escrita ou a recuperação da fila
excederem os limites operacionais, migre primeiro a execução do envio
para um worker dedicado e reavalie o armazenamento compartilhado.

Uma futura IA deve consumir somente o protocolo e o texto minimizado de
uma tarefa explícita, com autorização por tenant e sem anexos, e-mail
ou dados de cobrança por padrão. A saída deve ser sugestão para revisão
humana, antes de qualquer resposta externa. O armazenamento e a fila
atuais são o ponto de integração. O suporte atual funciona sem IA.
