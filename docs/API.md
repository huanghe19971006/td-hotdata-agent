# API Reference

The FastAPI service defaults to `http://127.0.0.1:28603`.

Interactive documentation is available at:

```text
http://127.0.0.1:28603/docs
```

## Health

### `GET /health`

Returns service health.

## Hot Data

### `POST /hotdata/fetch-news`

Fetches and normalizes news trends for the configured market.

### `POST /hotdata/fetch-social`

Fetches social trends through the configured social source integration.

### `POST /hotdata/fetch-combined`

Combines news, public trend, and social sources into one ranked hotdata set.

## Prompt Generation

### `POST /prompts/generate`

Generates creative prompts from selected hotdata records, market profile, platform, and asset type.

## Asset Generation

### `POST /assets/generate`

Generates image assets from prompt records through the configured image provider.

## Asset Records

### `GET /asset-records/{asset_record_id}/content`

Returns generated asset content for frontend preview or download.

## Notes

Exact request and response schemas are exported by FastAPI OpenAPI at:

```text
http://127.0.0.1:28603/openapi.json
```
