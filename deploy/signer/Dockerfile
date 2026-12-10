# The signer is the only process allowed to hold the GitHub App private key.
# The key is never copied into this image; mount it read-only at run time.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH="/opt/venv/bin:${PATH}" \
    CHANGE_HARNESS_SIGNER_HOST=0.0.0.0 \
    CHANGE_HARNESS_SIGNER_PORT=8770

WORKDIR /opt/change-harness

RUN groupadd --system --gid 10002 signer \
    && useradd --system --uid 10002 --gid 10002 \
        --home-dir /home/signer --create-home signer \
    && python -m venv /opt/venv \
    && /opt/venv/bin/python -m pip install --upgrade pip

COPY services/signer ./services/signer
RUN /opt/venv/bin/python -m pip install ./services/signer

USER 10002:10002

EXPOSE 8770

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8770/healthz', timeout=2)"]

CMD ["change-harness-signer"]
