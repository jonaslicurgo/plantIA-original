# Finalização do sistema de pagamentos: relatório para auditoria

Branch `claude/planet-ia-finalizacao`, criada a partir de `81cacb4` (`planet-ia-desenvolvimento`). A main e a branch de desenvolvimento não foram alteradas. Nada foi publicado no Railway, nenhuma chamada foi feita à Stripe e nenhuma chave live foi ativada.

Os seis PATCHs mencionados anteriormente não estavam disponíveis: não aparecem em nenhuma branch, no histórico nem em arquivos do repositório. Eles **não** foram aplicados. Nada aqui presume o conteúdo deles.

## Alterações por área

| Área | Arquivos | O que muda |
|---|---|---|
| Cartão | `services/stripe_billing.py` | Checkout somente com cartão e sem Link em todos os modos. Uma sessão aberta com outros meios é encerrada e substituída. Busca de sessões com paginação completa, recusando decidir com histórico parcial (`_list_sessions`). Assinatura de cliente sem vínculo: registra auditoria `stripe.unmapped` e o evento uma vez, sem conceder acesso, e responde 200 em vez de 503 contínuo. Sincronização imediata após cancelar ou retomar (`refresh_after_change`). Detecção de sobreposição cartão/Pix também fora do staging. `INSERT OR IGNORE` em `billing_events`. |
| Troca de plano | `services/plan_changes.py` | Sincroniza o estado local após confirmar, agendar ou desfazer. |
| Pix | `services/pix.py`, `services/pix_changes.py` | `enabled()` em live exige `PLANET_PIX_LIVE_ENABLED=1` além do cartão live. Valida `livemode` pelo modo. Chave idempotente `planet-{modo}-pix-`. Pagamento confirmado após o vencimento da reserva é recuperado. Escolher outro plano encerra o Pix anterior não emitido. Renovação antecipada nos últimos 7 dias (colunas `renews`, `access_start`). `admin_refund` faz reembolso integral com confirmação e recusa pagamentos contestados. |
| Reembolsos | `refunds.py`, `api/support.py`, `support_thread.html` | Estados `awaiting_approval`, `approved` e `rejected`. Nenhum envio à Stripe sem aprovação de administrador. Nova conferência da cobrança antes de pagar. Janela de 20 h contada a partir da aprovação. Chave live própria (`PLANET_REFUNDS_LIVE_ENABLED`). |
| Contestações | `refunds.py` (`dispute_event`), `api/commercial.py`, `commercial_admin.html` | Tabela `payment_disputes` alimentada pelo estado atual consultado na Stripe. Auditoria por mudança de estado. Reembolsos pendentes da mesma cobrança vão para análise. O acesso não muda automaticamente. |
| Painel | `api/commercial.py`, `commercial_admin.html` | Reembolso Pix em conflitos e pagamentos confirmados. Lista de contestações. Cabeçalho de modo de teste ou produção conforme o modo real. |
| SQLite | `database.py` | `journal_mode=WAL`, `busy_timeout=30000`, `synchronous=FULL`, `foreign_keys=ON`. |
| Produção | `scripts/run_production.py` | Valida `PLANET_PIX_LIVE_ENABLED` e `PLANET_REFUNDS_LIVE_ENABLED` (0 ou 1, exigem cartão live). Recusa `PLANET_REFUNDS_SANDBOX_ENABLED`. |
| Traduções | `locales/*.json` | Chaves novas nos 12 idiomas. Corrigidos rótulos ausentes do painel, nomes de plano traduzidos como "prêmio de seguro" ou "anuário", "trial" traduzido como "processo judicial", a marca Stripe traduzida como "faixa", mensagens que diziam "pagamentos de teste" em produção e o lembrete de Pix. |

## Pontos de atenção para a revisão

1. **WAL.** O backup precisa usar a API de backup do SQLite ou copiar os arquivos `-wal` e `-shm` com o serviço parado. A documentação de publicação foi atualizada.
2. **Sincronização imediata.** `refresh_after_change` grava o snapshot da Stripe logo após a mutação. Falhas apenas registram aviso; o webhook converge depois.
3. **Cliente sem vínculo.** Antes, em live, o webhook respondia 503 e a Stripe reenviava por dias e podia desativar o endpoint. Agora o evento é confirmado e auditado. A conta não recebe acesso.
4. **Renovação Pix.** Duas linhas `stripe_pix` ativas coexistem durante a janela. `current_subscription` escolhe a mais recente, que é do mesmo plano. A troca de plano por Pix a partir da renovação só fica disponível quando o novo período começar.
5. **Disputa perdida.** Não revoga o acesso automaticamente. A decisão fica com o administrador, que pode suspender a conta pelo painel.

## Testes

- `tests/test_launch_payments.py`: 23 testes novos, todos com Stripe simulada.
- Testes existentes ajustados porque agora o fluxo exige a resposta completa da Stripe (itens com preço) ou a aprovação administrativa.
- Suíte completa: `python -B -m unittest discover -s tests` com 137 testes aprovados e 1 pulado por padrão (navegador).
- Navegador real (Chromium local): `test_health_browser` com `PLANET_HEALTH_BROWSER_TEST=1` e `tests/pwa_browser.cjs` aprovados.
- **Nenhum teste foi executado no Stripe Sandbox real**, porque não há credenciais nesta sessão. Os roteiros de [homologação integrada](HOMOLOGACAO-COMERCIAL-INTEGRADA.md), [Pix](PIX-STRIPE-STAGING.md) e [reembolsos](REEMBOLSOS-STRIPE.md) continuam obrigatórios.
