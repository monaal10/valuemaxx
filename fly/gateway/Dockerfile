# The capture gateway. Deliberately its own image and its own app: this is the only
# thing on the customer's request path, so it must be deployable, scalable and
# rollback-able without touching the backend — and a bad backend deploy must not be
# able to take it down.

# ---- stage 1: resolve and install ----------------------------------------------------
FROM ghcr.io/astral-sh/uv:0.5-python3.12-bookworm-slim AS build

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv

# The workspace closure is resolved from the lock rather than listed by hand.
# Hand-listing it broke the first time this image was built: valuemaxx-capture
# pulls in valuemaxx-capabilities, which pulls in more, and that list would rot
# silently every time a package gained a dependency.
COPY . .
# --no-editable matters: without it uv installs the workspace packages as links
# back to /app/apps/*, which do not exist in the runtime stage — the container
# starts and immediately dies with "No module named 'valuemaxx'".
RUN uv sync --frozen --no-dev --no-editable --package valuemaxx-gateway

# ---- stage 2: runtime ---------------------------------------------------------------
FROM python:3.12-slim-bookworm AS runtime

RUN useradd --create-home --uid 10001 valuemaxx

# Copied to the SAME path it was built at: a virtualenv's scripts carry absolute
# paths, so moving it elsewhere gives you a venv whose python points at nothing.
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"

WORKDIR /home/valuemaxx
USER valuemaxx

ENV VALUEMAXX_GATEWAY_HOST=0.0.0.0 \
    VALUEMAXX_GATEWAY_PORT=8080

EXPOSE 8080
CMD ["python", "-m", "valuemaxx.gateway"]
