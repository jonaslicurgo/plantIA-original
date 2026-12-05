# Homologação comercial integrada em staging

O serviço de teste é `lucky-vitality`. O ponto de recuperação anterior à alteração é o snapshot privado de 545 MB, criado em 05/12/2026 às 18h48, horário de Brasília, conforme confirmação do operador. O código anterior é `ddc81da`. A restauração do snapshot deve ser ensaiada em um volume separado. Evite restaurar dados sobre o serviço em funcionamento, pois isso descartaria os eventos processados desde a cópia.

## Homologação com a Stripe Sandbox

1. Cadastre uma conta de teste, confirme o e-mail e verifique as três consultas gratuitas. Consuma três, conclua o primeiro Plus e confira 50 disponíveis, com o histórico anterior preservado.
2. Valide as quatro ofertas por cartão e Pix. Em cartão, confira recorrência, ausência do Link e promoção aplicável somente a novas assinaturas Premium Mensal. Em Pix, confira BRL, os valores sem cupom e a data final de 30 dias ou 12 meses.
3. Numa conta descartável, abandone uma sessão aberta de cartão e escolha Pix. Em outra, abandone um Pix antes da emissão do código e escolha cartão. Confirme na Stripe a expiração da primeira sessão e uma única sessão pagável. Depois de emitir o código Pix, confirme que o cartão fica bloqueado enquanto o Pix puder ser pago.
4. Confira pagamento confirmado antes da entrega do webhook, reentrega e eventos em ordem invertida. Verifique que a conciliação recupera o estado do provedor, mantém uma cobrança por tentativa e evita ativação em duplicidade. Não desative globalmente o webhook de staging para ensaiar atraso.
5. Em cartão, valide upgrade com prévia proporcional, downgrade na renovação, anual para mensal no fim do período, cancelamento e reativação. Em Pix, confirme que a gestão recorrente fica oculta e que uma nova compra fica disponível ao vencer o acesso.
6. No Sandbox, confira que um Pix totalmente reembolsado perde o acesso associado e que um Pix confirmado em conflito aparece em `PLANET-IA ADMIN → Comercial`. Resolva casos em conflito pelo procedimento administrativo aprovado. A aplicação não autoriza reembolso automático nesses casos.

Mantenha o destino de teste e os eventos listados em [Pix Stripe staging](PIX-STRIPE-STAGING.md). São necessárias as permissões atuais de consulta a sessões, clientes, assinaturas, Payment Intents e cobranças. Nenhuma etapa requer mudar configurações live.
