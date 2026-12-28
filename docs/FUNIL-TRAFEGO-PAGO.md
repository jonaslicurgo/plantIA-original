# Funil para tráfego pago — documento interno

## Experimentar sem cadastro (`/experimentar`)
- Desligado por padrão (`PLANET_TRIAL=1` liga). Desligado, o endereço leva ao cadastro grátis, mantendo UTM.
- Limites: `PLANET_TRIAL_DEVICE_LIMIT` (1), `PLANET_TRIAL_IP_DAILY_CAP` (3), `PLANET_TRIAL_DAILY_CAP` (150), `PLANET_TRIAL_TTL_HOURS` (24).
- O IP não é gravado em claro pelo teste: HMAC com sal do dia, apagado no dia seguinte. (O limite geral de requisições, anterior a esta versão, usa o IP por até um minuto.)
- Foto e resultado sem conta são apagados após o prazo; ficam só contadores (dia, mercado, campanha).
- Cadastro no mesmo aparelho (e-mail ou Google) leva a planta para a conta e conta como 1 das 3 do mês.

## Medição
- Relatório: painel `/admin/central/funil` (só administradores) e CSV.
- Compra: visão `purchase_origin` (campanha da conta e mercado). A oposição do titular apaga a campanha.
- Eventos da Meta somente após "Aceitar".

## Tabelas novas (aditivas)
`trials`, `trial_ip_daily`, `trial_keys`, `account_market`, `account_first_identification`, `checkout_starts`,
`origin_visits_market`, `origin_login_flows`, visão `purchase_origin`.

## Reverter
Voltar o código à versão anterior; as tabelas novas são ignoradas. Para desligar só o teste: remover `PLANET_TRIAL`.

## Pendente antes de publicar
A Política de Privacidade ainda não descreve o teste sem conta (foto de visitante, cookie antiabuso `planet_trial`,
resumo cifrado do IP por um dia, retenção de 24 h).
