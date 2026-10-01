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
# Named files, not the directory. The directory also holds the type-check config
# and the geometry's test, and a static server hands out whatever is under its
# root — a test file on the marketing site is a small leak of how the thing
# works and an invitation to poke at it.
COPY web/landing/index.html web/landing/privacy.html web/landing/security.html \
     web/landing/terms.html /srv/
COPY web/landing/styles.css web/landing/_page.css /srv/
COPY web/landing/landing.js web/landing/graph.js web/landing/acquisition.js \
     web/landing/analytics.js /srv/
# The writing. A directory, because posts are added over time and the alternative is
# editing this file for every one. These pages are already live: they were deployed
# from a separate worktree and never copied back, so an image built from this repo
# alone would have 404'd all of them.
COPY web/landing/guides /srv/guides
# Alongside, not inside: styles.css imports ../shared/tokens.css, which from
# /styles.css resolves to /shared/tokens.css. The same three files the console
# uses, so the two surfaces cannot drift apart.
COPY web/shared /srv/shared
# The integration guide is served from its ONE copy in docs/, not a duplicate kept
# beside the landing page. An onboarding agent fetches it at /integrations, and a
# second copy would drift from the provider templates the tooling test binds it to.
COPY docs/onboarding/INTEGRATIONS.md /srv/integrations.md
# Machine-readable surfaces. llms.txt is generated from the capability registry,
# so an agent asked "how do I track cost per resolved ticket" can read what this
# actually does without crawling the source or guessing from marketing copy. It
# existed in the repo and was never served, which meant every one of those
# requests got a 404.
COPY llms.txt /srv/llms.txt
COPY web/landing/robots.txt web/landing/sitemap.xml /srv/

COPY fly/landing/Caddyfile /etc/caddy/Caddyfile

EXPOSE 8080
