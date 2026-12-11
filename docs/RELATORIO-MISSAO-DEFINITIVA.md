# PLANET-IA — Relatório da missão definitiva (11/12/2026)

## Situação comercial: PRONTO COM RESSALVAS NÃO IMPEDITIVAS

O PLANET-IA pode vender agora pelo endereço Railway da página de vendas e pelo aplicativo em produção:
- os preços estão corretos;
- o pagamento por cartão e por Pix está ativo em produção;
- o acesso é liberado conforme o plano;
- o suporte e o painel funcionam.

As ressalvas abaixo não impedem a venda.

| Ressalva | Por que não impede |
|---|---|
| Domínio `planet.meuqi.ia.br` sem DNS | A página funciona no endereço Railway, que continuará válido. |
| Conversão de moeda (Adaptive Pricing) não vista num navegador | Está ativada em todos os checkouts do Sandbox. Clientes de fora do Brasil já pagam em US$ por preços próprios, sem depender da conversão. |
| Login com Google não feito com conta real | O redirecionamento e o callback já foram verificados. Cadastro e login por e-mail funcionam. |
| Termos e políticas marcados "Minuta para revisão jurídica" | O conteúdo bate com o funcionamento real. A revisão por advogado é recomendada. |

## Corrigido nesta missão

1. **Contato oficial nos documentos legais:** Termos de Serviço e Política de Cancelamento e Reembolso não exibiam nenhum canal de contato. Agora mostram "Atendimento por e-mail: planetia.contato@gmail.com" nos 12 idiomas, com o mesmo valor editável no painel.
2. **Privacidade com contato único:** a página passou a usar o contato salvo no painel, e não mais a variável `PLANET_PRIVACY_CONTACT`. Isso resolveu o staging, que exibia o e-mail pessoal: agora mostra o oficial, verificado.
3. **HSTS no aplicativo e no painel:** os navegadores passam a usar sempre HTTPS. Isso vale apenas para os próprios hosts, sem afetar outros subdomínios de meuqi.ia.br.
4. **Teto global de IA ajustável:** o teto de 120 identificações por hora pode ser alterado pela variável `PLANET_AI_GLOBAL_HOURLY`, sem mudar o código. O padrão continua o mesmo.
5. **Monitor gratuito de disponibilidade:** um workflow do GitHub Actions verifica o app, o painel e a página de vendas a cada 30 minutos.
6. **Guia do proprietário:** criado `docs/GUIA-DO-PROPRIETARIO.md`, com endereços, serviços, publicação, rollback, backups, troca de chaves e alertas.
7. **Materiais de lançamento organizados e disponibilizados** (seção "Materiais").

## Validado (com evidência)

| Item | Resultado |
|---|---|
| Produção | O deploy `614b3c1` terminou bem. `/health` responde 200 e o login do painel responde 200. Os logs não têm erros. |
| Preços públicos (BR) | R$ 19,90 / 29,90 / 39,90 / 149,90 / 199,90 na página inicial do app. |
| Catálogo Stripe Sandbox | Plus: R$ 19,90 e R$ 149,90; US$ 4,99 e US$ 39,99. Premium: R$ 39,90 e R$ 199,90; US$ 9,99 e US$ 79,99. Cupons de 3 meses: R$ 10,00 (R$ 29,90 nos 3 primeiros meses) e US$ 2,00 (US$ 7,99). Confere com a política aprovada. |
| Histórico do Sandbox | 7 assinaturas ativas (4 BRL, 3 USD), 7 canceladas, 1 expirada sem pagamento. 17 checkouts concluídos. Adaptive Pricing ativado em todas as sessões. |
| Produção (variáveis) | Stripe em modo live. Pix live ativo (`PLANET_PIX_LIVE_ENABLED=1`), decisão anterior preservada. Modelo de IA `gemini-3.1-flash-lite` preservado. |
| Contato oficial | Página de vendas (rodapé, 12 idiomas), Suporte, Privacidade, Termos, Cancelamento (inclusive em árabe), painel e Reply-To dos e-mails transacionais (teste automatizado). Nenhum outro e-mail é exibido publicamente. |
| Segurança sem login | Rotas de admin no domínio do app dão 404; no domínio do painel redirecionam para o login. APIs respondem 401. Os caminhos `.env`, `.git` e do banco não expõem nada. A identificação sem login dá 401. Cabeçalhos: nosniff, DENY e same-origin. |
| Dependências | `pip-audit` não encontrou vulnerabilidades conhecidas. |
| E-mail (DNS) | DKIM (`resend._domainkey`) e SPF (`send.meuqi.ia.br`) do Resend estão presentes. **DMARC ausente** (recomendado). |
| Testes | 258 testes automatizados OK (1 pulado). Eram 256, mais os 2 novos de segurança. |

As etapas anteriores já validaram e documentaram os itens abaixo, que não foram repetidos:
- jornada completa no staging com Sandbox e IA real;
- troca de planos;
- Pix: expiração, confirmação tardia, duplicidade e conflitos;
- exclusão de conta;
- os 12 idiomas, inclusive o Caderno de Plantas;
- desempenho e SEO da página de vendas;
- separação de moedas no financeiro.

Ver `docs/RELATORIO-FINAL-LANCAMENTO.md` e `docs/HOMOLOGACAO-COMERCIAL-INTEGRADA.md`.

## Endereços

- **Página de vendas:** https://pagina-vendas-production-cddf3a5a.up.railway.app. O domínio definitivo será https://planet.meuqi.ia.br.
- **Aplicativo:** https://plantia-original-production.up.railway.app
- **Painel:** https://admin-planet.meuqi.ia.br/admin/entrar

## Commits publicados em produção (`main`)

- `e65a500`: contato oficial editável no painel.
- `614b3c1`: contato nos Termos e no Cancelamento; privacidade unificada.
- O commit deste relatório leva o HSTS, o teto de IA ajustável, o monitor e o guia.

## Backups de produção (Railway)

- `64fec5f6`, `d360b4b1` e `96ece627`, de 11/12, feitos antes de cada publicação.
- Mais os quatro anteriores.

O teste de restauração isolada não foi feito. No Railway, a restauração substitui o volume do serviço; restaurar em isolamento exigiria criar um serviço e um volume novos, com custo. Recomendação: ativar o backup programado (seção de custos).

## Materiais

- **Página privada com pré-visualização e download:** https://claude.ai/artifact/PMk21rigxCpTwwBTcXbeRs. Contém os 12 vídeos (10 cortes e o principal em 1080p e 720p), as capas, as legendas em 12 idiomas e o guia.
- **Google Drive, pasta "PLANET-IA — Materiais de lançamento":** contém o guia, o pacote de legendas, imagens e guia, e o vídeo do WhatsApp. Os vídeos maiores excedem o limite de cerca de 7 MB do conector.
- **Repositório:** `campanha/` e `pagina-vendas/site/videos/`.
- **Separação de materiais:** a lista "Não usar" do guia identifica os clipes antigos descartados.

## Custos conhecidos

- **Railway:** dois serviços (app e página de vendas), um volume e backups manuais. O plano é o já contratado; não acrescentei nada.
- **Backup programado:** cobra armazenamento por GB no Railway. O volume é pequeno (SQLite), então o custo deve ser de centavos a poucos dólares por mês. **Não foi ativado**, à espera de autorização.
- **Gemini:** é cobrado por uso e protegido por limites:
  - 3 consultas grátis por mês;
  - 50 no Plus;
  - uso justo no Premium;
  - 15 por hora por conta;
  - 120 por hora no total.
- **Estimativa de custo da IA:** com a tabela pública do flash-lite (a confirmar no AI Studio), uma identificação custa menos de US$ 0,001. A margem por plano fica acima de 95% do preço líquido.
- **Stripe:** cobra por transação. Resend e GitHub Actions estão em planos gratuitos.

## Riscos remanescentes

- **E-mail pessoal no GitHub:**
  - Está nos metadados de autor de 33 commits antigos e em 2 commits da branch de desenvolvimento.
  - Não aparece em nenhum arquivo atual da `main`, do staging nem do desenvolvimento.
  - Removê-lo do histórico exigiria reescrever o histórico, o que não foi autorizado.
  - Mitigação sem reescrever: no GitHub, Settings → Emails, ativar "Keep my email addresses private" e "Block command line pushes that expose my email". Os commits novos passam a usar o endereço noreply.
- **Teto global de IA:** 120 por hora pode bloquear clientes legítimos num pico de vendas. Ajuste `PLANET_AI_GLOBAL_HOURLY` conforme o movimento.
- **DMARC ausente:** pode reduzir a entrega de e-mails em alguns provedores.
- **O monitor do GitHub Actions** é desativado pelo GitHub após 60 dias sem atividade no repositório. Basta reativá-lo na aba Actions.

## Intervenções humanas indispensáveis (somente o que não consigo executar)

| # | Ação | Por que depende de você | Impede o lançamento? | Tempo |
|---|---|---|---|---|
| 1 | **Registro.br:** acrescentar o CNAME `planet` → `n1y3lo8b.up.railway.app` e o TXT `_railway-verify.planet` = `railway-verify=a21260b5f6094dada1a00de3ebdd15cf52c94ed8bbe3b54f322769902b1b3f2b`. Opcional: TXT `_dmarc` = `v=DMARC1; p=none; rua=mailto:planetia.contato@gmail.com`. | A zona DNS fica no painel do Registro.br (`d.sec.dns.br`), que exige seu login e 2FA. Não existe API nem sessão disponível aqui. | Não. A página funciona no endereço Railway. | 5 min, mais a propagação |
| 2 | **Checkout de teste no staging**, num navegador comum, com o cartão 4242 4242 4242 4242 e uma VPN ou rede de fora do Brasil, para ver a conversão de moeda. | O proxy desta sessão injeta uma chave restrita em `api.stripe.com`, e o checkout no navegador falha com 403. Não contornei esse controle. | Não. | 10 min |
| 3 | **Entrar com Google** no app usando sua conta. | Exige a sua autenticação Google. | Não. | 2 min |
| 4 | **Autorizar o backup programado** no Railway (Volume → Backups → Schedule). | Gera custo. | Não. | 2 min |
| 5 | **GitHub → Settings → Emails:** ativar a privacidade do e-mail. | É uma configuração da sua conta. | Não. | 2 min |
| 6 | **Resend, Stripe e Google Cloud:** colocar planetia.contato@gmail.com como e-mail de suporte ou de contato dessas contas. | São configurações das contas, e eu não altero credenciais nem contas externas. | Não. | 10 min |

Depois do item 1, verifico a propagação, a validação no Railway, o HTTPS, os redirecionamentos e o funcionamento no celular. Também troco os links da campanha e os metadados para o domínio definitivo.

## Melhorias futuras (não implementadas)

- Revisão jurídica dos termos, com CNPJ ou CPF e endereço, conforme o Decreto 7.962/2013 sobre comércio eletrônico.
- Publicação na Google Play: exige conta de desenvolvedor, verificação de identidade e, para contas de organização, D-U-N-S. Ver `docs/PUBLICACAO-LOJAS.md`. O lançamento web não depende disso.
- Política CSP no aplicativo.
- Teste de restauração de backup em serviço isolado.
- Narração internacional na voz original: os vídeos internacionais hoje usam a narração em português com legendas.

---

# Missão consolidada de correções (11/12/2026, tarde)

## Alterações publicadas (produção `b19876f`, página de vendas `b8180c8`)

**Política de cancelamento e reembolso, padronizada nos 12 idiomas:**
- o cancelamento não gera reembolso automático, nem integral nem proporcional;
- o acesso continua até o fim do período pago;
- cada pedido de reembolso é analisado individualmente pela administração;
- os direitos legais ficam preservados: art. 49 do CDC (7 dias), prazo de 14 dias na União Europeia, direitos locais, cobranças indevidas e falhas;
- o contato é o canal de atendimento editável no painel.

Onde a política aparece:
- página de Cancelamento e Reembolso;
- Termos;
- tela de cancelamento da assinatura;
- condições exibidas antes da contratação;
- página de Suporte;
- pergunta "Como cancelo?" da página de vendas.

**Exposição tecnológica.** Os textos públicos deixaram de citar Gemini, Stripe, Railway e Resend. Agora falam em "sistemas automatizados de inteligência artificial", "processador de pagamentos" e "prestadores especializados". Mudaram:
- Termos e Privacidade: fornecedores descritos por categoria, com a lista disponível a pedido;
- mensagens de análise e identificação na tela principal;
- destaque da biblioteca botânica;
- e-mail de reembolso confirmado;
- mensagens de troca de plano;
- aviso de modo de teste;
- campo de referência da cobrança;
- texto de preços internacionais da página de vendas.

Também saíram:
- a metatag de ferramenta de desenvolvimento da página de vendas;
- a descrição interna da API.

O login com Google continua citado, porque é uma escolha visível do cliente.

**Rotina de manutenção:**
- segundas-feiras, das 22h às 23h (Brasília), a partir de 14/12/2026;
- emergências permitidas fora da janela;
- sem indisponibilidade programada;
- documentada em `docs/GUIA-DO-PROPRIETARIO.md` (seção 5) e em `CLAUDE.md`.

**Testes novos:** `tests/test_public_disclosure.py` verifica, nos 12 idiomas, os textos jurídicos e as mensagens sem fornecedores, a política e o contato nas três páginas jurídicas, o árabe da direita para a esquerda e a página de vendas.

## Validação

- **Testes:** 261 OK no desenvolvimento (1 pulado). No staging, os mesmos testes passam, com 2 pulados porque a página de vendas não faz parte dessa branch.
- **Produção, 12 idiomas × Termos, Privacidade e Cancelamento:** 0 menções a fornecedores, contato oficial presente e árabe da direita para a esquerda.
- **Celular (360 px), em ar, hi, ja e pt-BR:** nenhuma rolagem lateral nas páginas jurídicas nem na página de vendas.
- **Produção:** `/health`, `/inicio`, login e suporte respondem 200. Preços inalterados. Identificação sem login responde 401.
- **Backup antes da publicação:** `50779bb4` (11/12, 16:35 UTC).

## Auditoria de exposição: o que permanece e por quê

- **Endereço técnico do app:** `…up.railway.app` aparece nos links do app e da instalação. Só sai com um domínio próprio para o aplicativo, o que exige DNS no Registro.br e ajustes de login Google e Stripe. Isso fica para uma janela de manutenção, depois do domínio da página de vendas.
- **Cabeçalhos HTTP da hospedagem:** o próprio Railway insere `server` e `x-railway-*`, e não é possível removê-los no plano atual.
- **Repositório público (GPL v3):**
  - o código-fonte é público por escolha de visibilidade, não por exigência da licença;
  - a pasta `docs/` contém documentação operacional: serviços usados, endereço do staging, relatórios e estratégia comercial;
  - não há senhas, tokens nem dados de clientes;
  - o e-mail pessoal está nos metadados de autor de 33 commits antigos.
  
  A decisão sobre o que fazer é do proprietário (lista de ações).
- **Documentação interna:** pode seguir técnica (por exemplo, a ficha da Google Play precisa declarar o tratamento das fotos).

## Pendências jurídicas (minuta, sem aprovação jurídica)

1. **Identificação do fornecedor (Decreto 7.962/2013, art. 2º):**
   - falta o nome ou razão social, o CPF ou CNPJ e o endereço físico;
   - o endereço eletrônico já é exibido;
   - não inventei nenhum dado.
2. **Controlador e canal do encarregado (LGPD, art. 9º, III, e art. 41):** a Política de Privacidade precisa identificar o controlador e indicar o canal do encarregado. O e-mail oficial pode servir como esse canal.
3. **Lei aplicável e foro:** os Termos não definem.
4. **Plano da API de IA:** confirmar se o plano contratado proíbe o uso das fotos para fins do fornecedor. Se for o plano gratuito, a Privacidade e a ficha da Google Play precisam declarar esse compartilhamento.
5. **Venda à União Europeia:** a perda do direito de retratação em conteúdo digital exige consentimento expresso no checkout. Hoje vale o prazo de 14 dias, o que é seguro, mas um advogado deve confirmar.
6. **Revisão por advogado** dos três documentos. O selo "Minuta para revisão jurídica" foi mantido de propósito.
