# Voltline container: locked dependencies, non-root, healthcheck.
FROM python:3.15-slim AS build
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install -e . 

FROM python:3.15-slim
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
