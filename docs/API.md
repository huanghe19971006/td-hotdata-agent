# Frontend API

当前文档只描述前端正在使用的接口链路。完整 OpenAPI 仍可在运行服务后访问：

```text
http://127.0.0.1:28603/openapi.json
```

## 应用状态

### `GET /app/state`

前端启动时调用，用于恢复最近的热点任务、Prompt 任务和素材任务状态。

## 热点数据

### `POST /hotdata/fetch`

前端点击抓取时调用。当前前端链路会把用户选择的来源传给后端，覆盖 Google、TikTok、Meta/Facebook 和 X：

- `google`：Google Trends 热点与分类趋势。
- `tiktok`：TikTok Creative Center 趋势、话题和创意线索。
- `facebook`：Meta/Facebook 相关公开趋势和素材线索。
- `x`：X 平台公开趋势线索。

请求示例：

```json
{
  "market": "frontend_selected_market",
  "country": "mapped_country_code",
  "platforms": ["google", "tiktok", "facebook"],
  "limit": 10,
  "topic": "google_category:business",
  "days": 7
}
```

说明：

- `market` 由前端市场选择决定，不写死国家。
- `country` 根据 `market` 映射后传给后端。
- `platforms` 当前支持 `google`、`tiktok`、`facebook`、`x`，其中 `facebook` 对应 Meta/Facebook 链路。
- `topic` 可为空，也可以是普通主题、Google Trends 分类、TikTok Creative Center 分类或 Meta/Facebook 相关主题。

### `GET /hotdata/jobs`

分页读取历史热点任务。前端表格会传筛选、排序和关键词参数。

常见查询参数：

- `page`
- `page_size`
- `source_platform`
- `freshness_label`
- `ad_fit_label`
- `content_type`
- `market_tag`
- `risk_level`
- `start_time`
- `end_time`
- `keyword`
- `sort_by`
- `sort_order`

### `GET /hotdata/jobs/{job_id}`

读取某次热点任务和记录列表。

### `GET /hotdata/jobs/{job_id}/records/{post_id}`

读取单条热点记录详情，用于详情抽屉。

### `POST /hotdata/jobs/{job_id}/state`

保存前端状态，例如选中记录和当前记录。

### `POST /hotdata/jobs/{job_id}/records/delete`

删除指定热点记录。

请求示例：

```json
{
  "postIds": ["post_1", "post_2"]
}
```

## Prompt

### `POST /prompts/generate-async`

基于热点任务和选中记录异步生成 Prompt。

请求示例：

```json
{
  "market": "frontend_selected_market",
  "asset_type": "image",
  "input_path": "data/processed/hot_combined/example.json",
  "selected_post_ids": ["post_1"]
}
```

### `POST /prompts/save`

保存前端编辑后的 Prompt。

### `POST /prompt-jobs/{job_id}/state`

保存 Prompt 选择状态，例如前端勾选了哪些 Prompt 用于生成素材。

## 素材生成

### `POST /assets/generate-async`

基于 Prompt 异步生成图片素材。

请求示例：

```json
{
  "prompts_json_path": "data/processed/prompts/example.json",
  "provider": "gemini-3.1-flash-image-preview",
  "prompt_indices": [0, 2]
}
```

## 异步任务

### `GET /tasks/{task_id}`

前端轮询异步任务状态。`/prompts/generate-async` 和 `/assets/generate-async` 都会返回 `task_id`。
