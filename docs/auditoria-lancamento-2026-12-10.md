# Auditoria técnica e funcional de lançamento — PLANET-IA (10/12/2026)

Ambiente: servidor local com banco temporário isolado, IA simulada e e-mails capturados (nenhum dado real de cliente, nenhuma cobrança, nenhuma publicação em produção), mais a suíte automatizada e verificação no staging.
Pontos de restauração: tags `backup/antes-auditoria-lancamento-dev` (db688c1) e `backup/antes-auditoria-lancamento-staging` (c34677c).

## 1. Funcionalidades auditadas

| Área | Como foi testado | Resultado |
|---|---|---|
| Cadastro, login, logout, troca de senha | Navegador real (desktop e iPhone 13) | OK |
| Confirmação de e-mail (código) | Código capturado e confirmado | OK |
| Recuperação de senha | Código enviado, redefinição, novo login; mesma resposta para e-mail inexistente | OK |
| Identificação por galeria e câmera | Upload JPEG/PNG/WebP; campo com `capture` para câmera | OK |
| Resultado botânico, confiança, inconclusivo | IA simulada; baixa confiança → 422 com orientação de nova foto | OK |
| Diagnóstico de doenças e pragas | Premium: resultado salvo como evento, texto no idioma | OK |
| Informações medicinais, cosméticas, alimentares e toxicidade | Ficha e biblioteca renderizadas nos 12 idiomas | OK |
| Biblioteca, busca, filtros, favoritos | Busca, categoria, ficha da espécie, favorito | OK |
| Jardim virtual (perfil, tarefas) | Perfil salvo, tarefa agendada e concluída | OK |
| Caderno da planta | Botões rápidos e gravação | **Falha F1 corrigida** |
| Assistente de IA | Formulário e resposta no idioma | OK |
| Histórico: busca e 4 ordenações | Navegador | OK |
| 12 idiomas, inclusive troca de idioma e `dir=rtl` (árabe) | Varredura automática de todas as páginas, com e sem login | OK (sem chaves cruas, sem estouro de layout, sem erro 5xx) |
| Limites de plano | Gratuito: 4ª consulta → 429 com orientação; diagnóstico bloqueado; uso justo por hora | OK |
| Data de renovação da franquia | Assinatura, aviso de cota, resposta 429 | **Falha F2 corrigida** |
| Assinatura, checkout, Pix, cancelamento, troca de plano | Fluxo de tela + suítes simuladas de Stripe/Pix/test clocks | OK (Sandbox real: pendência 6.2) |
| Confirmação de e-mail antes de pagar e de abrir chamado | Navegador | OK |
| Suporte: chamado do cliente → resposta do admin → cliente vê | Em processo (TestClient) | OK |
| Painel admin: login + código 2FA, 11 páginas, exportação XLSX, despesas, logout | Em processo | OK, sem vazamento de hash de senha |
| Isolamento de dados entre clientes | Cliente B tentando ler, editar ou apagar planta, saúde, jardim, foto e API de A | OK (todos 404, dados de A intactos) |
| CSRF, XSS, uploads maliciosos, força bruta | POST sem Origin/entre sites → 403; XSS escapado; SVG, arquivo vazio, 11 MB, bomba de descompressão recusados; login → 429 após 8 tentativas | OK |
| Falhas da IA | Indisponível → 503; erro/tempo esgotado → 500 com mensagem amigável; não consome cota | OK |
| Mobile e desktop | iPhone 13 emulado e desktop: sem rolagem horizontal, botões acessíveis | OK |
| Instalador | Apenas verificado que continua presente; **não modificado** | Preservado |

## 2. Falhas encontradas, causa e correção

**F1 — Caderno da planta reenviava o formulário ao recarregar**
- Sintoma: depois de salvar, o endereço ficava em `/plantas/{id}/notas`. Recarregar reenviava o formulário, e abrir esse endereço mostrava "Esta ação não está disponível aqui" (405).
- Causa raiz: era a única rota de formulário do cliente que mostrava a página na própria resposta do POST, sem o padrão Post/Redirect/Get usado nas outras.
- Correção: redirecionamento 303 para `/plantas/{id}?aviso=nota_salva#cuaderno-planta`, com o aviso "Anotação salva" (já existente, traduzido nos 12 idiomas) adicionado à lista de avisos permitidos.

**F2 — Data de renovação em formato técnico**
- Sintoma: a data aparecia como "2027-01-01 (UTC)" em todos os idiomas.
- Causa raiz: o modelo exibia a data ISO bruta; a função `format_date` só aceitava objetos de data.
- Correção: `format_date` passa a aceitar data ISO. A data agora aparece no formato de cada idioma (01/01/2027, Jan 1, 2027, 01.01.2027…) na assinatura, no aviso de cota e na mensagem 429.

Nenhuma outra falha comprovada. Itens que pareceram falhas na primeira passada eram erros dos meus próprios scripts de teste (seletores, nomes de campos) e foram descartados depois de verificados.

## 3. Testes executados

- Suíte completa: **244 testes, OK** (1 ignorado), em desenvolvimento e no staging.
- 5 testes novos em `tests/test_launch_audit_fixes.py`. Eles falham no código antigo e passam no corrigido.
- Jornada completa no navegador (Playwright), desktop e iPhone 13, incluindo a verificação do caderno: salvar → aviso → recarregar dá 200.
- Varredura dos 12 idiomas, sondas de segurança e isolamento, simulação de falhas da IA, auditoria do painel admin.

## 4. Observações (sem correção, por não serem defeitos ou por risco)

- `/identificar` também mostra o resultado na resposta do POST. Recarregar reenvia a foto, mas o cache devolve o mesmo resultado sem gastar cota. Mudar isso seria alteração estrutural da tela de resultado.
- Erro interno ou tempo esgotado da IA mostra "Não foi possível processar a imagem", que é amigável mas pouco preciso.
- O texto da identificação fica no idioma usado no momento da identificação; trocar o idioma depois não retraduz fichas já salvas (limitação conhecida).

## 5. Pendências que exigem ação humana

1. **Content-Security-Policy**: o site não envia este cabeçalho. Recomendado, mas exige uma decisão e um teste cuidadoso, porque pode quebrar scripts embutidos, o instalador e o Stripe. Não aplicado.
2. **Teste ponta a ponta no Stripe Sandbox (cartão, Pix, cancelamento, troca de plano) no staging**: exige uma conta de teste confirmada com código recebido num e-mail real e o uso dos cartões de teste do Stripe. A lógica está coberta pelas suítes simuladas, mas o teste manual no Sandbox continua recomendado antes do lançamento.
3. **Publicação em produção**: das traduções (c34677c) e desta auditoria (60bacd4). Aguarda sua aprovação.

## 6. Avaliação de prontidão para lançamento

Não encontrei nenhuma falha bloqueante. Os fluxos que envolvem dinheiro, dados de clientes e acesso (cadastro, confirmação, recuperação, limites, checkout, isolamento, painel admin com 2FA) se comportaram corretamente. As duas falhas encontradas eram de experiência de uso e foram corrigidas com testes.

Avaliação: **apto para lançamento comercial no staging atual**, condicionado a:
- (a) executar uma vez o roteiro de pagamento no Stripe Sandbox com uma conta real de teste (pendência 2);
- (b) sua aprovação para publicar em produção.

A CSP é uma melhoria recomendada após o lançamento e não bloqueia.
