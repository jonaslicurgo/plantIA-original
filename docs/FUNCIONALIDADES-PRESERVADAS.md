# Funcionalidades aprovadas que devem ser preservadas

Atualizado em 16/12/2026 (auditoria final). Nenhum item desta lista pode ser removido ou ter o comportamento alterado sem três coisas: justificativa técnica, teste de regressão e autorização do proprietário quando a mudança for perceptível pelo cliente.

## Instalação do aplicativo (PWA)

| Comportamento aprovado | Protegido por |
|---|---|
| Um único botão principal, **"Instalar aplicativo"**, traduzido nos 12 idiomas (pedido do proprietário em 16/12) | `tests/test_pwa_install.py::test_install_button_says_install_app_in_all_twelve_languages` |
| Android e computador: o toque espera até 3 s pelo instalador nativo do navegador. Sem ele, aparece o guia ilustrado | `test_tap_waits_for_the_native_prompt_before_the_guide` |
| Painel "Instalando o PLANET-IA" só depois que o cliente aceita na janela do navegador; concluído só pelo evento `appinstalled` | `test_install_progress_follows_the_browser_events` |
| iPhone/iPad: guia compacto de 3 passos, aprovado em aparelho real em 09/12 (d1e0b0e). iOS 26 usa "•••" → Compartilhar → "Adicionar à Tela de Início" com "Abrir como App Web". iOS anterior usa o ícone Compartilhar | `test_iphone_guides_are_the_compact_three_steps_approved_on_09_12` |
| O iOS não tem instalação automática: nenhuma página web abre confirmação de instalação no Safari. Não simular isso | `docs/IOS-ESTUDO.md`, `.claude/memoria/ESTADO.md` (14/12) |
| Navegadores internos (Instagram, Facebook, WhatsApp, TikTok etc.): explicam como abrir no navegador. No Android, há um botão que abre o navegador | `test_platform_detection` |
| App já instalado (modo standalone): nenhuma oferta de instalação | `test_platform_detection` (standalone) |
| Uma oferta de instalação por página; o guia fica só no diálogo | `test_help_page_has_one_install_button`, `test_install_offer_on_public_pages_without_account` |
| Manifest, ícones PLANET-IA e service worker no escopo raiz | `test_manifest_and_icons_carry_the_planet_ia_identity`, `test_service_worker_is_served_from_the_root_scope` |

Isto é instalação PWA, não publicação na App Store ou na Google Play (ver `docs/PLANO-LOJAS.md`).

## Regras comerciais (não alterar sem autorização)

- Preços: Plus R$ 19,90/mês ou R$ 149,90/ano. Premium R$ 39,90/mês (cartão: R$ 29,90 nos 3 primeiros ciclos de uma nova assinatura) ou R$ 199,90/ano. Internacional em US$. Pix sem renovação automática. Detalhes: `docs/PLANOS-E-USO-JUSTO.md`.
- O servidor define o valor, a moeda e o plano; o cliente envia só o identificador do preço. Protegido por `tests/test_auditoria_pagamentos.py`.
- Webhooks: assinatura obrigatória, janela de 300 s, eventos repetidos ignorados e o estado é relido no processador de pagamentos.
- Cancelamento: sem reembolso automático, com acesso até o fim do período pago. Cada reembolso é analisado pela administração.
- Contestações (chargeback) e reembolsos feitos fora do app: o acesso hoje é decidido pelo administrador. A mudança está proposta e aguarda decisão do proprietário (testes `expectedFailure` em `test_auditoria_pagamentos.py`).

## Proteção de custo da IA

- Franquias e cadência são impostas pelo servidor: uma consulta em andamento por conta, 15 envios por hora e 10 diagnósticos ou consultas ao assistente por hora.
- O teto global de IA (`PLANET_AI_GLOBAL_HOURLY`, padrão 120/h) conta **só chamadas que passaram por franquia e imagem** (correção de 16/12). Contas sem franquia não esgotam o serviço dos pagantes. Protegido por `tests/test_auditoria_ia.py`.
- Fotos inconclusivas e falhas do fornecedor não consomem franquia.
- Toxicidade e usos medicinais ou comestíveis vêm só do banco botânico com fontes. Uma identificação por foto nunca é apresentada como garantia de segurança. O aviso existe nos 12 idiomas.

## Segurança

- Limites por visitante usam o endereço público real (`accounts.CLIENT_IP`), nunca o endereço do proxy da plataforma (correção de 16/12 no login com Google e no acesso administrativo). Protegido por `tests/test_auditoria_seguranca.py`.
- O painel administrativo só existe no domínio próprio; no domínio público, `/admin` responde 404 (conferido em produção em 16/12).

## Publicação e rollback

O procedimento completo está em `docs/GUIA-DO-PROPRIETARIO.md` (seções 4 e 7) e `docs/PUBLICACAO-PRODUCAO.md`:

1. backup do volume;
2. suíte completa;
3. staging;
4. avanço da `main`;
5. validação pós-publicação;
6. rollback, voltando a `main` ao commit anterior.

O staging e a produção recebem commits selecionados (cherry-pick) a partir de `planet-ia-desenvolvimento`: os históricos não são mesclados.
