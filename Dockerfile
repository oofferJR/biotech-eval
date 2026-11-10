# Biotech evaluation tool: batch runs, backtests and the read-only API.
#   docker build -t biotech-eval .
#   docker run --rm -e SEC_USER_AGENT="Acme Research ops@acme.com" -e TIINGO_API_KEY=... \
#       -v biotech-data:/data biotech-eval biotech-eval --batch test_sets/biotech_10.csv --report
#   docker run -p 8000:8000 -e BIOTECH_API_KEYS=change-me -v biotech-data:/data biotech-eval
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MPLBACKEND=Agg \
    BIOTECH_CONFIG=/app/config.yaml \
    BIOTECH_CACHE_DIR=/data/cache \
    BIOTECH_DB_PATH=/data/biotech_data.db \
    BIOTECH_OUTPUT_DIR=/data/output

WORKDIR /app

# Licensed deployments: market data comes from Tiingo, so yfinance is not installed.
COPY pyproject.toml README.md ./
COPY main.py ./
COPY data_pipeline ./data_pipeline
COPY processing ./processing
COPY analysis ./analysis
COPY output/*.py ./output/
COPY storage ./storage
COPY api ./api
COPY test_sets ./test_sets
COPY config.example.yaml ./config.yaml
RUN pip install ".[api,dashboard]"

RUN useradd --create-home --uid 10001 app && mkdir -p /data && chown -R app /data
USER app
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')" || exit 1
CMD ["biotech-eval-api", "--host", "0.0.0.0", "--port", "8000"]
