# Candidato de staging: `claude/candidato-staging`

Um único ponto de implantação que reúne o código em execução no staging
(`e020763`), os commits revisados da branch `claude/pix-staging-diagnostico` e a
`main` atual. Ele avança `planet-ia-desenvolvimento` e a `main` sem conflito
(fast-forward).

## Conteúdo sobre `e020763`

| Commit | Efeito |
|---|---|
| b49aa23 | Diagnóstico do Pix para a equipe (painel e `/assinatura`), sem segredos |
| 565b3d0 | Recadastro de e-mail não verificado reenvia o código; logs INFO visíveis no staging |
| 38a20ee | Android pronto para a Play (API 36, assinatura, exclusão de conta) |
| 51b1124 | Exclusão de contas só Google com reautenticação de 10 minutos |
| d9cfcb9 | Identificador Android `br.com.planetia` |
| 9fab0b0 | Documentação de lojas, iOS e serviços |
| 1a9868c | `scripts/email_check`: diagnóstico e envio de teste do e-mail |
| (este) | Relógios de teste do Stripe opcionais no staging; roteiro de testes Sandbox |
| 8a059f0 | Merge da `main` (traz apenas d2353cd, comentário oculto no caderno) |

Preços, planos, promoção, franquias e os 12 idiomas não mudam.

## Compatibilidade verificada

- **Banco:** nenhuma tabela, coluna ou índice novo. Ensaio com o mesmo arquivo
  SQLite: `e020763` → candidato → `e020763` → candidato. Os 40 tabelas e o
  esquema ficaram idênticos; login por senha, login Google, `/assinatura`,
  `/privacidade` e `/health` funcionaram em todas as etapas.
- **Dados novos:** apenas tokens temporários `google_reauth` em
  `account_tokens`, que o código antigo ignora e que expiram em 10 minutos.
- **Volume:** mesmo caminho (`/data`, `PLANET_DATA_DIR`); nada é movido.
- **Build:** `ops/staging/Dockerfile`, `railway.toml` e dependências inalterados.
- **Variáveis:** nenhuma nova obrigatória. Opcional: `PLANET_STRIPE_TEST_CLOCKS=1`
  (relógios de teste; ignorada fora do staging e no modo live).
- **Testes:** suíte completa aprovada (ver o relatório da entrega).

## Implantação (exige sua autorização)

Escolha **uma** forma:

1. **Trocar a branch do serviço (recomendado, não altera nenhuma branch):**
   Railway → projeto do staging → serviço → **Settings** → **Source** →
   **Branch** → `claude/candidato-staging`.
2. **Avançar `planet-ia-desenvolvimento`:** com sua autorização, faço o
   fast-forward dessa branch para o candidato.

Antes: Railway → serviço → **Volume** → **Backups** → **Create backup**.

Depois: `/health` responde 200; rode `python -m scripts.email_check` e
`python -m scripts.payment_diagnostics` no shell do serviço.

## Rollback

1. Railway → serviço → **Deployments** → deploy anterior (`e020763`) →
   **⋯** → **Redeploy**. O banco continua compatível; não é preciso restaurar
   backup.
2. Só restaure o backup do volume se houver corrupção de dados, o que não é
   esperado: a restauração descarta pagamentos e cadastros posteriores.
