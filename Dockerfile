# Ask EBI API. The stats snapshot and retrieval index are baked in (build them first with
# `python -m askebi.data.build` and `python -m askebi.retrieval.index`).
# Hosted runs use the Messages API: set ASKEBI_PROVIDERS=anthropic and ANTHROPIC_API_KEY (or run on AWS with Bedrock).
FROM python:3.12-slim

COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:0.9.1 /lambda-adapter /opt/extensions/lambda-adapter
COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PORT=8080 AWS_LWA_PORT=8080 \
    ASKEBI_PROVIDERS=anthropic ASKEBI_DATA=/app/data FASTEMBED_CACHE_PATH=/app/data/cache/fastembed
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra serve --extra api --extra otel --no-install-project
COPY askebi ./askebi
COPY data/askebi.db data/index.db ./data/
COPY data/cache/fastembed ./data/cache/fastembed
RUN uv sync --frozen --no-dev --extra serve --extra api --extra otel

RUN useradd --uid 10001 --no-create-home app && chown -R app /app
USER 10001
EXPOSE 8080
CMD ["uv", "run", "--no-sync", "uvicorn", "askebi.api:app", "--host", "0.0.0.0", "--port", "8080"]
