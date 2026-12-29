# Two stages: psutil has no arm64 wheel, and the compiler must not reach the final image
FROM python:3.11-slim AS builder

RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev
COPY requirements.txt .
RUN pip install --prefix=/install --no-cache-dir -r requirements.txt


FROM python:3.11-slim

LABEL description="Linux Server Admin Bot for Telegram (read only)"

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

WORKDIR /app

COPY --from=builder /install /usr/local
COPY bot/ ./bot/
COPY config/ ./config/
COPY main.py healthcheck.py silenzia.py ./

RUN useradd -m -u 1000 botuser && install -d -o botuser /data
USER botuser

HEALTHCHECK --interval=30s --timeout=10s --start-period=60s --retries=3 \
    CMD ["python", "healthcheck.py"]

CMD ["python", "main.py"]
