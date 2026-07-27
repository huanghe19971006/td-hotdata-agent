# Deployment

## Docker Compose

```bash
cp .env.example .env
mkdir -p secrets
# Put your Google service account JSON at secrets/service-account.json
docker compose -f docker-compose.example.yml up -d --build
```

The compose file mounts:

```text
./secrets/service-account.json -> /app/secrets/service-account.json
```

Do not commit the `secrets/` directory.

## Docker

```bash
docker build -f td-hotdata-agent/Dockerfile -t td-hotdata-agent:latest ..
docker run --rm \
  --name td-hotdata-agent \
  -p 28603:28603 \
  --env-file td-hotdata-agent/.env \
  -e GOOGLE_SERVICE_ACCOUNT_PATH=/app/secrets/service-account.json \
  -v "$(pwd)/td-hotdata-agent/data:/app/td-hotdata-agent/data" \
  -v "$(pwd)/td-hotdata-agent/secrets/service-account.json:/app/secrets/service-account.json:ro" \
  td-hotdata-agent:latest
```

## Kubernetes

Use the deployment manifests for your environment and store all credentials in Kubernetes Secrets. Avoid committing rendered `secret.yaml` files.

Required secret classes usually include:

- Service account JSON for Vertex AI or Gemini.
- Image provider API keys.
- Database credentials.
- `last30days` integration credentials.

If persistent output is required, replace temporary `emptyDir` volumes with a `PersistentVolumeClaim`.
