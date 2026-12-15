# PLANET-IA — Guia do proprietário

Guia único para administrar o negócio sem depender de uma sessão do Claude. Não contém senhas, tokens nem chaves: elas ficam somente nos próprios serviços.

**Contato institucional oficial:** planetia.contato@gmail.com. Para alterá-lo, use o painel → Suporte → "E-mail oficial de contato". Não é preciso mexer no código.

## 1. Endereços

| O quê | Endereço |
|---|---|
| Página de vendas (domínio definitivo) | https://planet.meuqi.ia.br. Ativo depois que os registros DNS forem criados (seção 4). |
| Página de vendas (endereço Railway, sempre ativo) | https://pagina-vendas-production-cddf3a5a.up.railway.app |
| Aplicativo (clientes) | https://plantia-original-production.up.railway.app |
| Painel administrativo | https://admin-planet.meuqi.ia.br/admin/entrar |
| Staging (testes, sem cobrança real) | https://lucky-vitality-staging.up.railway.app |
| Repositório (público, GPL v3) | https://github.com/jonaslicurgo/plantIA-original |
| Materiais de lançamento | Pasta `campanha/` do repositório (branch `planet-ia-desenvolvimento`). Também no Google Drive: pasta "PLANET-IA — Materiais de lançamento". |

## 2. Serviços e para que servem

| Serviço | Função | Onde administrar |
|---|---|---|
| GitHub | Código-fonte. A branch `main` é a produção; `claude/candidato-staging` é o staging; `planet-ia-desenvolvimento` é o desenvolvimento. | github.com |
| Railway | Hospeda o app, a página de vendas e o volume de dados (SQLite em `/data`). Faz deploy automático a cada push na `main`. | railway.com → projeto do PLANET-IA |
| Stripe | Cartão (BRL e USD), Pix, assinaturas, promoção Premium, portal do cliente e reembolsos. | dashboard.stripe.com (modo live para vendas; Sandbox para testes) |
| Registro.br | Domínio meuqi.ia.br e sua zona DNS (inclui `admin-planet` e `planet`). | registro.br |
| Google AI Studio / Gemini | IA de identificação (modelo configurado em `GEMINI_MODEL`). | aistudio.google.com |
| Google Cloud | Login com Google (cliente OAuth). | console.cloud.google.com → APIs e serviços → Credenciais |
| Resend | Envio de e-mails transacionais (verificação, recuperação, avisos), pelo domínio meuqi.ia.br. | resend.com |
| Google Play Console | Publicação Android (ainda não publicado; ver `docs/PUBLICACAO-LOJAS.md`). | play.google.com/console |

Ative a verificação em duas etapas em todos esses serviços, com o e-mail do proprietário como conta principal.

## 3. Operação do dia a dia (painel)

- **Financeiro:** receitas separadas por moeda (R$ e US$). O gráfico mostra somente reais; os dólares aparecem em linha própria, sem conversão.
- **Suporte:** fila de chamados, modelos de resposta, WhatsApp e e-mail oficial de contato.
- **Comercial:** preços, promoções e regras de uso. Não altere preços aprovados sem revisar a página de vendas e a Stripe juntas.
- **Pix:** pedidos pendentes e conflitos (pagamento tardio ou duplicado) para resolução manual auditada.
- **Auditoria:** cada alteração administrativa fica registrada.

## 4. Procedimentos

### Ativar o domínio da página de vendas (uma única vez)
No Registro.br, abra meuqi.ia.br → DNS → editar zona e **acrescente** (sem apagar os registros existentes):
- `CNAME` · nome `planet` · valor `n1y3lo8b.up.railway.app`
- `TXT` · nome `_railway-verify.planet` · valor `railway-verify=a21260b5f6094dada1a00de3ebdd15cf52c94ed8bbe3b54f322769902b1b3f2b`

O Railway valida e emite o certificado HTTPS sozinho, em minutos ou até algumas horas.

### Ativar o domínio do aplicativo (app-planet.meuqi.ia.br)
1. No Registro.br, **acrescente** na mesma zona:
   - `CNAME` · nome `app-planet` · valor `udgyfi7y.up.railway.app`
   - `TXT` · nome `_railway-verify.app-planet` · valor `railway-verify=ec4a18db3ee50a47abe84550bd552d3d16af3ffc312f2cba2b6cc3a7d938dbcd`
2. Aguarde o certificado HTTPS (o Railway mostra o domínio como verificado).
3. No Google Cloud → Credenciais → cliente OAuth do PLANET-IA, acrescente o URI de redirecionamento `https://app-planet.meuqi.ia.br/conta/google/callback` e a origem `https://app-planet.meuqi.ia.br` (mantenha os antigos).
4. Só então, no Railway (serviço do aplicativo → Variables): `PLANET_PUBLIC_ORIGIN=https://app-planet.meuqi.ia.br` e `PLANET_LEGACY_ORIGINS=https://plantia-original-production.up.railway.app` (o endereço antigo continua aceitando login e formulários). Na página de vendas, `config.js` deve apontar `appUrl` para o novo endereço. **Feito em 14/12/2026.**
5. Depois de um login Google real bem-sucedido em app-planet, ative `PLANET_CANONICAL_REDIRECT=1`: o endereço antigo passa a redirecionar para o novo, preservando links já compartilhados (cada usuário entra de novo uma vez). Reversão: apagar a variável. Para voltar ao endereço antigo: `PLANET_PUBLIC_ORIGIN=https://plantia-original-production.up.railway.app`.
5. Quem instalou o aplicativo pelo endereço antigo precisará entrar novamente uma vez (o navegador guarda a sessão por endereço).

### DMARC (proteção do e-mail)
Acrescente `TXT` · nome `_dmarc` · valor `v=DMARC1; p=none; rua=mailto:planetia.contato@gmail.com`. Começa apenas monitorando (não bloqueia nada); depois de algumas semanas sem falhas pode passar a `p=quarantine`. Não altera os registros de envio já existentes.

### Publicar uma correção com segurança
1. Faça a correção na branch de desenvolvimento e rode os testes: `python -m unittest discover -s tests`.
2. Leve o commit para `claude/candidato-staging` e confira no staging.
3. Faça um backup do volume de produção: Railway → serviço do app → Volume → Backups → "Create backup".
4. Avance a `main` até o commit testado. O Railway faz o deploy sozinho.
5. Confira `/health`, o login do painel, os preços na página inicial e os logs do deploy.

### Reverter (rollback)
- **Código:** Railway → serviço → Deployments → escolha o deploy anterior que funcionava → "Redeploy". Outra opção é reverter o commit na `main`.
- **Dados:** restaure o backup num volume novo, confira e só então troque o volume. Os pagamentos já feitos na Stripe não voltam com o rollback; reconcilie pelo painel.

### Backups
- Backups manuais ficam em Railway → Volume → Backups. Já existem vários; os mais recentes foram feitos antes de cada publicação.
- Backups automáticos não estão ativados, porque geram cobrança de armazenamento no Railway. Para ativar: Volume → Backups → Schedule (diário ou semanal).

### Trocar uma chave (Stripe, Gemini, Resend, Google)
1. Crie a chave nova no serviço.
2. Atualize a variável correspondente no Railway → serviço do app → Variables. O Railway reinicia o app.
3. Teste o recurso.
4. Só então revogue a chave antiga. Nunca revogue uma chave em uso antes de substituí-la.

### Proteção de custo da IA
- **Por conta:** até 15 identificações por hora.
- **Global:** teto de 120 identificações por hora somando todos os clientes. Ele protege contra abuso e gasto inesperado com o Gemini.
- **Se o movimento crescer:** quando aparecerem clientes legítimos recebendo "muitas solicitações", aumente o teto global na variável `PLANET_AI_GLOBAL_HOURLY` do Railway (por exemplo, 500). Não é preciso mudar o código.
- **No Google AI Studio:** defina um limite de orçamento ou de cota no projeto do Gemini.

### Alertas gratuitos
- **Railway:** Settings da conta → Notifications. Avisa por e-mail quando um deploy falha ou um serviço cai.
- **Stripe:** Settings → Team and security → Notifications: pagamentos com falha, disputas e webhooks com erro.
- **Monitor do repositório:** a cada 30 minutos, o workflow "Monitor PLANET-IA" do GitHub Actions verifica o app, o painel e a página de vendas. Se algo falhar, o GitHub envia um e-mail ao dono do repositório. Para ver o histórico, abra a aba Actions do repositório.

## 5. Rotina oficial de manutenção (proposta)

- **Janela semanal:** segundas-feiras, das 22h às 23h (horário de Brasília), a partir de **14/12/2026**.
- **Durante a semana:** as solicitações são acumuladas e organizadas numa lista única.
- **Na janela, a execução é consolidada:**
  1. registrar o commit em produção;
  2. fazer backup do volume de produção;
  3. aplicar as alterações na branch de desenvolvimento e rodar todos os testes;
  4. publicar no staging e validar;
  5. avançar a `main`;
  6. validar a produção: saúde, logs, login, preços e páginas afetadas;
  7. se houver falha, fazer o rollback (seção 4).
- **Sem indisponibilidade programada:** o aplicativo continua no ar durante a janela. O Railway troca a versão sem interromper o serviço.
- **Emergências fora da janela:** só para falha crítica de segurança, problema em pagamentos, indisponibilidade, risco de perda de dados, impedimento de uso dos serviços contratados ou obrigação legal urgente. Mesmo nesses casos, valem o backup, o staging (quando o tempo permitir) e a validação depois da publicação.

## 6. Regras permanentes de preservação

- **Vídeo aprovado:** o filme da página de vendas é o vídeo-mestre (`docs/VIDEO-MESTRE.md`). Qualquer publicação é interrompida automaticamente se o arquivo não for idêntico ao original (teste de integridade SHA-256). Nenhuma edição sem sua autorização expressa.
- **Um endereço para todos os aparelhos:** página de vendas, aplicativo e painel se ajustam sozinhos à tela. No celular, a página de vendas mostra "Entrar" sempre visível e um botão de menu (☰) com todas as seções, o idioma e "Criar minha conta grátis". Em notebooks estreitos ou idiomas com textos longos, o mesmo menu aparece automaticamente quando o cabeçalho não cabe.
- **Idioma preservado:** os botões da página de vendas levam o idioma escolhido ao aplicativo (`?lang=`), que o memoriza.
- **Proteção tecnológica, validação comercial, prevenção de regressões e economia:** ver `CLAUDE.md`.

## 7. Documentos de referência

- `docs/PLANOS-E-USO-JUSTO.md`: planos, limites e uso justo.
- `docs/PREMIUM-PROMO-STRIPE.md`: promoção do Premium mensal.
- `docs/PIX-STRIPE-STAGING.md` e `docs/REEMBOLSOS-STRIPE.md`: Pix e reembolsos.
- `docs/ADMIN-E-SUPORTE.md`: painel e suporte.
- `docs/GOOGLE-PLAY-FICHA.md` e `docs/PUBLICACAO-LOJAS.md`: lojas de aplicativos.
- `campanha/README.md`: campanha, links com UTM, textos e preços oficiais.
