# Security Policy

## Supported Versions

The `main` branch receives security fixes.

## Reporting a Vulnerability

Please contact the repository owner directly or open a private report. Include:

- Affected endpoint, workflow, provider, or deployment mode.
- Steps to reproduce.
- Whether credentials, generated assets, database records, or third-party content are exposed.

## Secrets

Never commit:

- `.env` or frontend `.env` files.
- Google service account JSON files.
- API keys for OpenAI, Vertex AI, Jimeng, ScrapeCreators, databases, or proxies.
- Generated images, hotdata exports, database dumps, or logs that contain private or third-party content.

Use `.env.example`, Kubernetes Secrets, Docker secrets, or a local `secrets/` directory ignored by git.
