FROM node:22-bookworm-slim AS frontend-builder

WORKDIR /app/frontend

COPY td-hotdata-agent/frontend/ ./

RUN npm install && npm run build


FROM python:3.12-slim

ARG PIP_INDEX_URL=https://pypi.org/simple
ARG PIP_TRUSTED_HOST=pypi.org
ARG ENCRYPTOR_PASSWORD=""

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_INDEX_URL=${PIP_INDEX_URL} \
    PIP_TRUSTED_HOST=${PIP_TRUSTED_HOST} \
    PIP_CACHE_DIR=/root/.cache/pip \
    PIP_DEFAULT_TIMEOUT=120 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    ENCRYPTOR_PASSWORD=${ENCRYPTOR_PASSWORD} \
    API_HOST=0.0.0.0 \
    API_PORT=28603

WORKDIR /app/td-hotdata-agent

COPY td-hotdata-agent/requirements.txt /tmp/requirements.txt
RUN pip install --prefer-binary --retries 5 -r /tmp/requirements.txt
RUN python -m playwright install --with-deps chromium && \
    chmod -R a+rX /ms-playwright

COPY td-hotdata-agent/ /app/td-hotdata-agent
COPY --from=frontend-builder /app/frontend/dist /app/td-hotdata-agent/frontend/dist

RUN useradd -m -u 10001 appuser && \
    mkdir -p /app/td-hotdata-agent/data/processed \
             /app/td-hotdata-agent/data/runtime \
             /app/td-hotdata-agent/frontend/dist && \
    chown -R appuser:appuser /app

USER appuser

EXPOSE 28603

CMD ["python", "entrypoints/server.py"]
