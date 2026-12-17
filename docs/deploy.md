# Deploying

Three Fly apps and one Neon project. Everything below has been run locally against
the real Neon database and the real images; what has not been run is `fly deploy`
itself, because that creates billable resources and public endpoints.

## Before the first deploy

Four things need a human. Nothing else is outstanding.

1. **A GitHub OAuth app.** Neon has a shared Google app but no shared GitHub one, so
   sign-in-with-GitHub needs your own client id and secret. Google and email already
   work.
2. **`VALUEMAXX_SECRETS_KEY`.** 32 random bytes, base64url. It encrypts customers'
   stored provider keys and must live outside the database. Generate one with

   ```
   uv run python -c "from valuemaxx.auth.secrets import generate_master_key as g; print(g())"
   ```

   Leave it unset and the provider-key routes are simply absent — better a missing
   feature than customer credentials under a default key. **Losing it makes every
   stored provider key unrecoverable**, so put it somewhere you would put a
   production database password.
3. **A domain — done, 2026-09-02.** `valuemaxx.dev` is delegated to Cloudflare
   (`archer`/`meadow` nameservers) with A + AAAA records, proxy OFF, pointing at the Fly
   apps below. All four certificates are issued.

   | Host | Fly app | A | AAAA |
   |---|---|---|---|
   | `valuemaxx.dev` | `valuemaxx-landing` | `66.241.124.96` | `2a09:8280:1::17d:c02f:0` |
   | `app.valuemaxx.dev` | `valuemaxx-app` | `66.241.124.108` | `2a09:8280:1::17d:c02d:0` |
   | `api.valuemaxx.dev` | `valuemaxx-app` | `66.241.124.108` | `2a09:8280:1::17d:c02d:0` |
   | `gw.valuemaxx.dev` | `valuemaxx-gw` | `66.241.124.109` | `2a09:8280:1::17d:c02e:0` |

   **A + AAAA, not CNAME.** A CNAME to the bare `<app>.fly.dev` hostname resolves to the
   right IP but Fly will not validate a certificate against it — the cert sits at
   `Not verified` indefinitely. Fly's own `certs setup` offers either A/AAAA (its
   recommendation) or a CNAME to a per-app `<hash>.<app>.fly.dev` target. Use A/AAAA.

   **Proxy must stay off (grey cloud).** With Cloudflare proxying on, Cloudflare
   terminates TLS and Fly's ACME challenge never completes. `gw` should stay unproxied
   permanently — it is the only thing on the customer request path and does not need a
   second hop that can fail.

   The zone lives in a personal Cloudflare account, not Alt Inc. Move it.
4. **Rotate `NEON_API_KEY`.** It was pasted into a chat transcript during setup.

Also outstanding, and not blocking a deploy: counsel review of `/privacy`, a real
`/terms` (the page says plainly that it is a placeholder), and
`docs.valuemaxx.dev`, which the landing nav links to and which does not exist. Also the
`security@` / `privacy@` contacts — `/privacy`, `/security` and `/terms` currently link a
personal Gmail address.

## The apps

| Fly app | What it is | Why it is separate |
|---|---|---|
| `valuemaxx-app` | backend + console, one origin | not on the customer request path |
| `valuemaxx-gw` | the capture gateway | the ONLY thing on the request path; must be deployable and rollback-able without touching the backend, and a bad backend deploy must not be able to take it down |
| `valuemaxx-landing` | static marketing site | no build step, suspends when idle |

## First deploy

```bash
# 1. Create the apps (once).
fly apps create valuemaxx-app
fly apps create valuemaxx-gw
fly apps create valuemaxx-landing

# 2. Secrets. Never in fly.toml, never in git.
fly secrets set -a valuemaxx-app \
  VALUEMAXX_DATABASE_URL='postgresql://…@…neon.tech/neondb' \
  VALUEMAXX_SECRETS_KEY='…' \
  VALUEMAXX_NEON_AUTH_BASE_URL='https://….neonauth….neon.tech/neondb/auth' \
  VALUEMAXX_WEBHOOK_SECRET='…'

# The DATABASE_URL may be pasted straight from the Neon console — the sslmode and
# channel_binding parameters it carries are stripped and translated automatically.
# Without that the app would not boot at all: asyncpg rejects both outright.

# 3. Deploy. The app's release_command runs migrations ONCE, before any machine
#    starts — a first migration against Neon took ~40s against a 10s health-check
#    grace, and with more than one machine every boot would race the others through
#    an unlocked alembic upgrade.
fly deploy -c fly/app/fly.toml
fly deploy -c fly/gateway/fly.toml

# 4. Certificates.
fly certs add -a valuemaxx-app     app.valuemaxx.dev
fly certs add -a valuemaxx-app     api.valuemaxx.dev
fly certs add -a valuemaxx-gw      gw.valuemaxx.dev
```

## Landing page (valuemaxx.dev)

Static files on Cloudflare Pages, project `valuemaxx-landing`, free tier. No
server and no build step: `build.sh` copies the served files into `dist/landing`.

```sh
cloudflare/landing/build.sh
npx wrangler@4 pages deploy dist/landing --project-name valuemaxx-landing --branch main
```

Headers (CSP, cache rules) live in `cloudflare/landing/_headers`, the `/integrations`
rewrite in `_redirects`. The custom domains `valuemaxx.dev` and `www.valuemaxx.dev`
are attached to the Pages project.

## Social sign-in

Providers are enabled in the **Neon console** (project → Auth → Providers), not in
this repo — nothing here holds a client id or secret. Two separate things have to
be true before anyone can sign in at all:

1. **The origin must be trusted.** Add every origin the console is served from
   (`https://app.valuemaxx.dev`, later `https://app.valuemaxx.dev`) to Neon
   Auth's trusted origins. Until then EVERY method fails, email sign-up included —
   the error is `INVALID_ORIGIN`, which reads like an OAuth problem and is not.
2. **The provider must be enabled**, with credentials from an OAuth app you own.
   A provider that is off returns `PROVIDER_NOT_SUPPORTED`.

### Registering the GitHub OAuth app

github.com/settings/developers → OAuth Apps → New OAuth App:

| Field | Value |
|---|---|
| Homepage URL | `https://app.valuemaxx.dev` |
| Authorization callback URL | `<NEON_AUTH_BASE_URL>/callback/github` |

`NEON_AUTH_BASE_URL` is the Neon Auth endpoint in `.env` — the callback belongs to
**Neon's** Better Auth instance, not to us. That is why moving to
`app.valuemaxx.dev` needs no change here: a GitHub OAuth app allows exactly one
callback URL, and ours never moves.

Then generate a client secret (shown once) and paste the id and secret into the
Neon console.

To check what is actually wired, ask the deployed app rather than the dashboard:

```bash
curl -s -X POST https://app.valuemaxx.dev/api/auth/sign-in/social \
  -H 'content-type: application/json' -H 'Origin: https://app.valuemaxx.dev' \
  -d '{"provider":"github","callbackURL":"https://app.valuemaxx.dev/"}'
```

A configured provider answers with `{"url": …, "redirect": true}`.

## After the domain is live

Neon refuses any origin it does not trust, so sign-in fails until the console's
origin is registered. `https://app.valuemaxx.dev` is already added and verified; add
any other origin the console is served from:

```bash
npx neon@latest neon-auth domain add "https://app.valuemaxx.dev" \
  --project-id "$NEON_PROJECT_ID" --api-key "$NEON_API_KEY"
```

## Checking it worked

The same walk that has been run against the images locally:

1. `valuemaxx.dev` loads with its hero figure animating — a blank frame captioned
   RUNNING means the CSP is blocking `boot.js`.
2. Start free → sign up → name a workspace → issue a key.
3. Onboarding sits on "no calls captured yet" until you send one. If it advances
   before you do, it is not watching real traffic.
4. Point a client at `https://gw.valuemaxx.dev/openai/v1` with `x-vmx-key` and make
   one call. Onboarding advances on its own.
5. The dashboard shows cost per outcome once you report one.

## What migrations do on deploy

`release_command` runs `python -m valuemaxx.server.migrate`, which exits non-zero on
failure so a deploy that cannot migrate never starts machines against a schema that
is not there. Machines boot with `VALUEMAXX_RUN_MIGRATIONS=false` and never migrate
themselves.
