# valuemaxx.com — static files and nothing else.
#
# No framework and no build step: the landing page is HTML, CSS and one canvas
# script. Shipping a bundler to serve three files would be cost without benefit.

FROM caddy:2-alpine

# The landing page IS the site root. It used to live at /srv/landing with Caddy
# rewriting / to /landing/index.html — but a rewrite does not change the browser's
# URL, so the page's own `./styles.css` and `./field.js` resolved against / and
# 404'd. The page shipped unstyled, in Times, with no canvas. Serving it at the
# root removes the class of bug rather than patching the paths.
COPY web/landing /srv
# Alongside, not inside: styles.css imports ../shared/tokens.css, which from
# /styles.css resolves to /shared/tokens.css. The same three files the console
# uses, so the two surfaces cannot drift apart.
COPY web/shared /srv/shared
# The integration guide is served from its ONE copy in docs/, not a duplicate kept
# beside the landing page. An onboarding agent fetches it at /integrations, and a
# second copy would drift from the provider templates the tooling test binds it to.
COPY docs/onboarding/INTEGRATIONS.md /srv/integrations.md
COPY fly/landing/Caddyfile /etc/caddy/Caddyfile

EXPOSE 8080
