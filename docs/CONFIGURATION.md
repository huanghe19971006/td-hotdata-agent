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
DEFAULT_IMAGE_PROVIDER=gemini-3.1-flash-image-preview
HOT_COMBINED_OUTPUT_DIR=data/processed/hot_combined
```

市场由前端传入 `market`，不是在文档或代码说明中写死到某一个国家。当前前端内置了多个市场选项，后端根据请求参数处理对应市场数据。

## Providers

Image providers are selected with:

```env
DEFAULT_IMAGE_PROVIDER=gemini-3.1-flash-image-preview
SUPPORTED_IMAGE_PROVIDERS=gpt-image-2,openai,openai_images,jimeng,gemini-3.1-flash-image-preview,vertex_gemini,vertex_gemini_images
```

Provider-specific credentials must stay outside git. Use `.env`, runtime environment variables, or a local ignored `secrets/` directory.

## Credentials

This repository does not contain real API keys, tokens, service account JSON files, or database passwords. Provide credentials at runtime through environment variables, a local ignored `.env`, or files under a local ignored `secrets/` directory.

### Required for Gemini / Vertex

| Variable | Required when | Description |
| --- | --- | --- |
| `GOOGLE_SERVICE_ACCOUNT_PATH` | Gemini/Vertex text or enrichment calls are enabled | Absolute path to a Google Cloud service account JSON file. |
| `GEMINI_IMAGE_SERVICE_ACCOUNT_PATH` | Gemini image provider is used | Absolute path to the Google Cloud service account JSON file for image generation. If omitted, the service falls back to `GOOGLE_SERVICE_ACCOUNT_PATH`. |
| `VERTEX_AI_REGION` | Gemini/Vertex is used | Vertex AI region for text/enrichment calls. |
| `GEMINI_IMAGE_REGION` | Gemini image provider is used | Vertex/Gemini image generation region. |

Example:

```env
GOOGLE_SERVICE_ACCOUNT_PATH=/absolute/path/to/service-account.json
GEMINI_IMAGE_SERVICE_ACCOUNT_PATH=/absolute/path/to/service-account.json
```

### Required for OpenAI / ChatGPT Image Generation

| Variable | Required when | Description |
| --- | --- | --- |
| `OPENAI_IMAGE_API_KEY` | `gpt-image-2`, `openai`, or `openai_images` provider is used | OpenAI API key for GPT Image generation. |
| `OPENAI_IMAGE_BASE_URL` | Optional | OpenAI-compatible API base URL. Defaults to `https://api.openai.com/v1`. |
| `OPENAI_IMAGE_MODEL` | Optional | Image model name. Defaults to `gpt-image-2`. |

Example:

```env
OPENAI_IMAGE_API_KEY=your_openai_image_api_key
OPENAI_IMAGE_BASE_URL=https://api.openai.com/v1
OPENAI_IMAGE_MODEL=gpt-image-2
```

### Optional Provider Credentials

| Variable | Required when | Description |
| --- | --- | --- |
| `JIMENG_API_KEY` | Jimeng API-key mode is used | Jimeng bearer/API token. |
| `JIMENG_ACCESS_KEY_ID` | Jimeng AK/SK signing mode is used | Jimeng access key ID. |
| `JIMENG_SECRET_ACCESS_KEY` | Jimeng AK/SK signing mode is used | Jimeng secret access key. |
| `JIMENG_SECURITY_TOKEN` | Temporary Jimeng credentials are used | Jimeng temporary security token. |
| `SCRAPECREATORS_API_KEY` | External social trend source requires it | API key for supported external social data provider. |
| `LAST30DAYS_CONFIG_DIR` | `last30days` integration is enabled | Local directory containing the integration's credential config. |

### Database Credentials

Set the active profile with `DB_ACTIVE_PROFILE`, then configure the matching profile values:

```env
DB_ACTIVE_PROFILE=local
DB_LOCAL_USER=root
DB_LOCAL_PASSWORD=
```

For non-local environments, use `DB_TEST_*` or `DB_PROD_*` variables. Do not commit real database usernames, passwords, tokens, service account JSON files, or generated credential files.

## Social Sources

社媒来源可以通过外部 `last30days` 集成提供：

```env
HOT_SOCIAL_LAST30DAYS_SCRIPT_PATH=/absolute/path/to/last30days/scripts/last30days.py
HOT_SOCIAL_LAST30DAYS_PYTHON=python3.12
LAST30DAYS_CONFIG_DIR=/Users/yourname/.config/last30days
```

At runtime, point `LAST30DAYS_CONFIG_DIR` to the local directory that stores the integration credentials.

## Runtime Output

Generated records, provider responses, and assets are written below `data/` by default. The directory is ignored by git because it can contain generated or third-party content.
