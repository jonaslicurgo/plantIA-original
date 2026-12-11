# Página de vendas do PLANET-IA: site estático servido pelo Caddy.
# Serviço separado do aplicativo; não usa variáveis, segredos nem banco de dados.
FROM caddy:2.8-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY site /srv
