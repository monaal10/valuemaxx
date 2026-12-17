#!/usr/bin/env bash
# Assemble valuemaxx.dev for Cloudflare Pages into dist/landing.
#
# No framework and no build step: this only copies files. Named files, not the
# web/landing directory, because that directory also holds the type-check config
# and the geometry's test, and a static host serves whatever it is given.
#
# Deploy: cloudflare/landing/build.sh && npx wrangler@4 pages deploy dist/landing \
#           --project-name valuemaxx-landing --branch main
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/dist/landing"
rm -rf "$OUT" && mkdir -p "$OUT"
cd "$ROOT"

cp web/landing/index.html web/landing/privacy.html web/landing/security.html \
   web/landing/terms.html "$OUT/"
cp web/landing/styles.css web/landing/_page.css "$OUT/"
cp web/landing/landing.js web/landing/graph.js web/landing/acquisition.js "$OUT/"
# The writing. A directory, because posts are added over time.
cp -R web/landing/guides "$OUT/guides"
# styles.css imports ../shared/tokens.css, which from /styles.css is /shared/tokens.css.
cp -R web/shared "$OUT/shared"
# The integration guide from its ONE copy in docs/; _redirects serves it at /integrations.
cp docs/onboarding/INTEGRATIONS.md "$OUT/integrations.md"
cp llms.txt "$OUT/llms.txt"
cp web/landing/robots.txt web/landing/sitemap.xml "$OUT/"

# Pages config and the not-found page. Without a top-level 404.html Pages treats
# the site as a single-page app and answers every unknown path with the homepage.
cp cloudflare/landing/_headers cloudflare/landing/_redirects cloudflare/landing/404.html "$OUT/"
echo "built $OUT"
