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
