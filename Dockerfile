FROM python:3.13-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1

# The libraries change less often than the code, so they get their own layer.
COPY pyproject.toml README.md ./
RUN mkdir snake && touch snake/__init__.py \
    && pip install --no-cache-dir . && pip uninstall -y snake

COPY snake ./snake
COPY web ./web

RUN useradd --no-create-home game
USER game

ENV HOST=0.0.0.0 PORT=8200
EXPOSE 8200
HEALTHCHECK --interval=15s --timeout=3s --start-period=15s \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://localhost:8200/healthz')"]
CMD ["python", "-m", "snake.app"]
