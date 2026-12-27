FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY run_panel.py .

RUN adduser --disabled-password --gecos "" axomai && \
    mkdir -p /app/storage && \
    chown -R axomai:axomai /app

USER axomai

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/system-health', timeout=3)" || exit 1

CMD ["uvicorn", "axomai.api.app:app", "--host", "0.0.0.0", "--port", "8080"]
