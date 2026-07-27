# Configuration

Copy the example file before running locally:

```bash
cp .env.example .env
```

## Required Local Values

At minimum configure:

```env
API_HOST=0.0.0.0
API_PORT=28603
DB_ACTIVE_PROFILE=local
GOOGLE_SERVICE_ACCOUNT_PATH=/absolute/path/to/service-account.json
VERTEX_AI_REGION=us-central1
VERTEX_AI_MODEL=gemini-2.5-flash
HOT_COMBINED_OUTPUT_DIR=data/processed/hot_combined
```

## Providers

Image providers are selected with:

```env
DEFAULT_IMAGE_PROVIDER=gemini-3.1-flash-image-preview
SUPPORTED_IMAGE_PROVIDERS=gpt-image-2,openai,openai_images,jimeng,gemini-3.1-flash-image-preview,vertex_gemini,vertex_gemini_images
```

Provider-specific credentials must stay outside git. Use `.env`, Docker/Kubernetes secrets, or a local ignored `secrets/` directory.

## Social Trends

Social hotdata uses an external `last30days` integration:

```env
HOT_SOCIAL_LAST30DAYS_SCRIPT_PATH=/absolute/path/to/last30days/scripts/last30days.py
HOT_SOCIAL_LAST30DAYS_PYTHON=python3.12
LAST30DAYS_CONFIG_DIR=/Users/yourname/.config/last30days
```

In Kubernetes, mount credentials into `LAST30DAYS_CONFIG_DIR`.

## Runtime Output

Generated records, provider responses, and assets are written below `data/` by default. The directory is ignored by git because it can contain generated or third-party content.
