# Medição interna de campanhas (UTM) — documento interno

> **Atualização 19/12/2026 (decisão do proprietário):** a medição interna passou a ser **automática, sem aviso e sem cookies**, com oposição nas "Preferências de privacidade" (rodapé). Ligada por padrão; desliga com `PLANET_ORIGIN_TRACKING=0`.
> - **Base legal:** legítimo interesse (LGPD art. 7º, IX; GDPR art. 6(1)(f)). Sem armazenamento no aparelho para medir (só o registro da oposição, quando pedida); sem IP, sem dados do navegador, sem terceiros.
> - **Visitas:** contador agregado por dia e campanha, contado na página HTML que chega com `utm_*`/`ref` (redirecionamentos não contam; recarregar conta de novo).
> - **Cadastro:** a campanha vai no endereço até o formulário de cadastro (`action="/conta/cadastro?utm_…"`) e fica em `account_origin`. O cadastro pelo Google não leva a campanha.
> - **Oposição:** cookie `planet_origin_consent=0.v2.AAAAMMDD` (180 dias); apaga a campanha da conta se a sessão estiver iniciada. "Ativar" apaga esse cookie.
> - **Política de privacidade:** seção "Medição interna de campanhas" nos 12 idiomas.
> - **Removidos:** o aviso (`partials/origin_notice.html`), a página antiga (`origin_preferences.html`) e o cookie `planet_origin` (apagado na próxima visita de quem o tinha).
> - O texto abaixo descreve a versão anterior, com consentimento, e fica como histórico.

# Rastreamento de origem (UTM) — documento interno

Estado: implementado e testado **somente em desenvolvimento**. Desligado por padrão. Não publicado em staging/produção.

## O que é
Mede de qual divulgação (campanha/link) vêm visitantes, cadastros e assinaturas, **com consentimento** e só com dados de primeira parte.
Sem pixel, sem script de terceiros, sem envio de dados a plataformas de anúncios. Código: `plantia/origin.py`, `plantia/api/origin.py`,
aviso em `plantia/templates/partials/origin_notice.html`, página `plantia/templates/origin_preferences.html`, estilo `plantia/static/css/medicao.css`,
textos `origin.*` nos 12 idiomas (`plantia/locales/`), relatório em Marketing → "Origem" (`plantia/api/owner.py`, `owner.html`).

## Como ligar
1. Variável de ambiente `PLANET_ORIGIN_TRACKING=1` (aceita `1`, `true`, `yes`, `on`). Sem ela (ou com valor vazio) o app é idêntico ao anterior:
   mesmo HTML, nenhum cookie, `/medicao-origem` responde 404, o relatório mostra "desligada".
2. As tabelas novas são criadas na inicialização (aditivas, também com o recurso desligado; ficam vazias).
3. Fluxo: a página de vendas já repassa `utm_*` e `ref` aos links do app. Ao chegar com esses parâmetros e sem decisão anterior, o app mostra o aviso
   (Aceitar / Recusar). Redirecionamentos locais (ex.: `/assinatura/escolher` -> `/conta/cadastro`) levam os parâmetros **somente na URL** até o aviso aparecer; nada é guardado antes da escolha.
4. Reversão: desligar a variável. Para remover os dados: `DROP TABLE account_origin; DROP TABLE origin_visits_daily;` (independentes do restante; exige autorização do proprietário, pois apaga dados).

## O que é coletado (apenas com consentimento)
- Campos: `utm_source`, `utm_medium`, `utm_campaign`, `utm_content`, `ref`. Validação: minúsculas, `[a-z0-9._~-]`, 1 a 64 caracteres, começando por letra ou número; o que não passar é descartado (nunca gravado nem exibido). Outros `utm_*` (ex.: `utm_term`) são ignorados.
- Cookie `planet_origin_consent` (1/0, 180 dias): a escolha do visitante. Cookie `planet_origin` (30 dias, HttpOnly, Secure, SameSite=Lax): origem da primeira visita + data + marcador do último dia/campanha contado. Reavaliado a cada leitura (cookie forjado é revalidado).
- Tabela `account_origin` (1 linha por conta, `ON DELETE CASCADE`): origem, data da primeira visita, data do cadastro. **Sem IP, sem user-agent, sem e-mail.** Gravada apenas no cadastro por e-mail/senha (web e `/api/auth/register` com cookies) quando há consentimento.
- Tabela `origin_visits_daily`: contador agregado por dia (Brasília) × origem/campanha/conteúdo/ref. Sem identificador pessoal. Uma visita por dia e campanha por navegador, só depois do consentimento.
- Assinaturas: não há dado novo. O relatório cruza `account_origin` com a assinatura ativa existente (mesma regra do painel comercial); o fluxo de pagamento não foi alterado.
- Primeiro contato prevalece (a origem do cookie não é sobrescrita por visitas posteriores), mas toda visita consentida a uma campanha diferente é contada.

## Base legal sugerida (LGPD)
Consentimento (art. 7º, I), livre, informado e específico para "medição de origem"; finalidade: avaliar a eficácia de divulgações. Recusa não impede o uso do app. Revogação a qualquer momento, tão simples quanto o aceite. Parecer do jurídico necessário antes de ligar fora do desenvolvimento.

## Retenção
- Navegador: 30 dias (origem) / 180 dias (escolha).
- Conta: enquanto a conta existir; apagada junto com a conta (cascata) ou ao revogar o consentimento logado.
- Contadores diários: agregados e anônimos; sem prazo definido nesta versão (sugestão: manter 25 meses; rotina de expurgo não implementada).

## Como o titular revoga
Link "Preferências de medição" no rodapé (e no aviso) -> `/medicao-origem` -> Recusar. Isso grava a recusa, apaga o cookie de origem e, se houver sessão iniciada, apaga a linha `account_origin` da conta. Quem não estiver logado e já tiver cadastro pode pedir a remoção pelo suporte (a linha não é localizável sem a conta; o suporte apaga pelo id da conta).

## O que a política de privacidade precisa dizer (para o jurídico)
Atenção: textos públicos não citam fornecedores nem tecnologia.
1. Que, com consentimento, medimos de qual divulgação o usuário veio (campanha/link) e associamos essa origem ao cadastro e à assinatura.
2. Quais dados: origem da campanha (fonte, meio, campanha, conteúdo, indicação) e data da primeira visita; não coletamos IP nem dados do dispositivo para essa finalidade.
3. Finalidade e base legal: consentimento; avaliar divulgações.
4. Prazos: 30 dias no aparelho; na conta até exclusão da conta ou revogação.
5. Sem compartilhamento com terceiros nem plataformas de anúncio.
6. Como recusar/revogar (link "Preferências de medição") e que a recusa não afeta o uso do serviço.
7. Direitos do titular (acesso, eliminação) e o contato institucional oficial.
Os documentos jurídicos (`plantia/locales/legal/*.json` e `pagina-vendas/site/i18n/`) NÃO foram alterados; a atualização nos 12 idiomas é pendência do jurídico.

## Limites conhecidos
- Cadastro pelo login social não grava origem (o retorno do provedor passa por outro fluxo); possível evolução.
- Clientes móveis nativos que não enviam cookies não registram origem.
- Contagem de visitas depende de cookie: visitantes que recusam, ou bloqueiam cookies, não entram (comportamento desejado).
- Contadores diários não têm expurgo automático.

## Como publicar depois
Não publicar agora. Seguir a rotina do CLAUDE.md: janela de segunda-feira, 22h–23h (Brasília), ou autorização expressa do proprietário: backup do volume -> `python -m unittest discover -s tests` -> validação no staging (com `PLANET_ORIGIN_TRACKING=1` apenas lá, testar aceitar/recusar/revogar nos 12 idiomas, 320–1920 px, árabe RTL) -> avanço da `main` (com a variável desligada) -> validação -> ligar a variável em produção só após o texto jurídico estar publicado -> rollback se necessário (desligar a variável).
Testes: `tests/test_origin_tracking.py`.

## Revisão de QA (15/12, coordenador)
- Botões "Recusar" e "Aceitar" com o mesmo destaque (`btn btn-outline`), Recusar primeiro (requisito 2 do jurídico).
- O cookie de escolha passou a gravar `escolha.versão-do-aviso.data` (ex.: `1.v1.20261215`) para comprovar o consentimento (LGPD art. 8º §2º). Ao mudar o texto do aviso, troque `NOTICE_VERSION` em `plantia/origin.py`.
- Pendências antes de ligar em produção: política de privacidade P-12/P-13 aprovada e publicada (ver `JURIDICO-CORRECOES.md` no repositório de marketing); validação visual 320–1920 px e árabe RTL no staging; cadastro por Google ainda não grava origem; rotina de expurgo dos contadores diários.
