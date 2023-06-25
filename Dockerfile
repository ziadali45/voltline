# Voltline container: locked dependencies, non-root, healthcheck.
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.12-slim
RUN useradd --create-home --uid 10001 voltline \
    && mkdir -p /data && chown voltline:voltline /data
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    VOLTLINE_DB=/data/voltline.db
USER voltline
VOLUME ["/data"]
HEALTHCHECK --interval=60s --timeout=10s --retries=3 \
    CMD voltline healthcheck || exit 1
ENTRYPOINT ["voltline"]
CMD ["--help"]
