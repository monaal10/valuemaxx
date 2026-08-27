# valuemaxx.com — static files and nothing else.
#
# No framework and no build step: the landing page is HTML, CSS and one canvas
# script. Shipping a bundler to serve three files would be cost without benefit.

FROM caddy:2-alpine

COPY web/shared /srv/shared
COPY web/landing /srv/landing
COPY fly/landing/Caddyfile /etc/caddy/Caddyfile

EXPOSE 8080
