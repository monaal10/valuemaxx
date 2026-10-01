# valuemaxx-app — the FastAPI backend and the console SPA, one image, one origin.
#
# One origin is deliberate. The console, the capability routes and the Neon Auth
# proxy all answer on app.<domain>, which is what keeps the session cookie
# first-party. Split them across hosts and sign-in breaks in Safari.
#
#   fly deploy -c fly/app/fly.toml

# ---- stage 1: the console bundle ----------------------------------------------------
FROM oven/bun:1 AS console

WORKDIR /web
# Lockfile first so a source-only change does not re-resolve the dependency tree.
COPY web/console/package.json web/console/bun.lock ./console/
RUN cd console && bun install --frozen-lockfile

COPY web/shared ./shared
COPY web/console ./console
RUN cd console && bun run build

# ---- stage 2: the python wheel ------------------------------------------------------
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS build

WORKDIR /src
COPY . .
RUN uv run python scripts/bundle_for_release.py --target=backend \
    && uv build --wheel --package valuemaxx -o /dist

# The locked versions, as pip constraints for the runtime stage. Without them pip takes
# the newest release inside each pyproject range, so a dependency release changes
# production with no change here: SQLAlchemy 2.1 switched its default Postgres driver
# and every deploy died in its migration step. Constraints pin versions without adding
# packages, so the [server] extra still decides what gets installed.
RUN uv export --frozen --package valuemaxx --extra server --no-hashes \
        --no-emit-workspace --no-header --no-annotate -o /dist/constraints.txt

# ---- stage 3: runtime ---------------------------------------------------------------
FROM python:3.12-slim-bookworm AS runtime

RUN useradd --create-home --uid 10001 valuemaxx
WORKDIR /home/valuemaxx

COPY --from=build /dist/*.whl /dist/constraints.txt /tmp/
RUN pip install --no-cache-dir -c /tmp/constraints.txt "$(ls /tmp/valuemaxx-*.whl)[server]" \
    && rm -rf /tmp/*.whl /tmp/constraints.txt

# The built console. `mount_console` no-ops when this is absent, so the image still
# works if the frontend fails to build — the API keeps serving.
COPY --from=console /web/console/dist /home/valuemaxx/console

USER valuemaxx

ENV VALUEMAXX_HOST=0.0.0.0 \
    VALUEMAXX_PORT=8080 \
    VALUEMAXX_CONSOLE_DIST=/home/valuemaxx/console

EXPOSE 8080
CMD ["python", "-m", "valuemaxx.server"]
