# td-hotdata-agent

多市场热点数据提取与广告素材生成服务。当前前端正在使用的是一条完整生产链路：

1. 选择市场、数据来源和时间范围。
2. 从 Google Trends、TikTok Creative Center、Meta/Facebook 等前端可选来源抓取并沉淀热点记录。
3. 在历史任务中筛选、查看和删除记录。
4. 进入热点详情，生成/编辑创意 Prompt。
5. 选择图片生成服务，批量生成广告素材。

## 在线部署

- 海外节点（新加坡，可访问 GPT/Gemini）：http://agent.riverhuang.me/
- 国内节点（成都，IP 访问）：http://8.137.52.73/

公开演示节点保留 AI 生成交互，但默认不实际调用大模型；生成按钮会展示加载状态并提示当前演示环境缺少 AI key。

## 当前前端链路

前端是一个 Vite React 生产台，入口统一指向 `ProductionPage`。它主要使用以下接口：

- `GET /app/state`：加载最近的热点任务、Prompt 任务和素材任务状态。
- `POST /hotdata/fetch`：按市场、来源、话题和时间范围抓取热点数据，当前前端链路覆盖 Google、TikTok、Meta/Facebook 和 X。
- `GET /hotdata/jobs`：分页查询历史热点任务，支持筛选、排序和关键词搜索。
- `GET /hotdata/jobs/{job_id}`：读取某次热点任务详情。
- `GET /hotdata/jobs/{job_id}/records/{post_id}`：读取单条热点记录详情。
- `POST /hotdata/jobs/{job_id}/state`：保存选中记录、当前记录等前端状态。
- `POST /hotdata/jobs/{job_id}/records/delete`：删除热点任务中的指定记录。
- `POST /prompts/generate-async`：基于选中的热点记录异步生成 Prompt。
- `POST /prompts/save`：保存前端编辑后的 Prompt。
- `POST /prompt-jobs/{job_id}/state`：保存 Prompt 选择状态。
- `POST /assets/generate-async`：基于 Prompt 异步生成图片素材。
- `GET /tasks/{task_id}`：轮询异步任务结果。

## 支持的前端选择

市场不是写死的，前端通过 `market` 参数传递。当前界面内置选项包括：

- `ph`
- `mx`
- `pk`
- `th`
- `id`

数据来源由前端通过 `platforms` 传递。当前前端链路会把用户选择映射到这些来源：

- `google`：Google Trends 热点与分类趋势。
- `tiktok`：TikTok Creative Center 趋势、话题和创意线索。
- `facebook`：Meta/Facebook 相关公开趋势和素材线索。
- `x`：X 平台公开趋势线索。

不同来源会影响可选时间范围和话题分类，例如 Google Trends 分类、TikTok Creative Center 分类、Meta/Facebook 公开趋势维度等。

## 功能截图

### 热点素材生产台

![热点素材生产台](docs/screenshots/td-hotdata-production-console.png)

生产台支持按市场、来源平台、时间范围、内容类型、风险和广告适配度筛选热点；可以从 Google Trends、TikTok Creative Center、Meta/Facebook 等来源沉淀热点记录，并继续生成 Prompt 和图片素材。

## 本地启动

后端：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python entrypoints/server.py
```

后端默认监听：

```text
http://127.0.0.1:28603
```

前端：

```bash
cd frontend
npm install
npm run dev
```

前端默认地址：

```text
http://127.0.0.1:5173
```

如果前后端分开启动，可以在 `frontend/.env` 中配置：

```env
VITE_API_BASE=http://127.0.0.1:28603
```

## 核心配置

复制示例配置：

```bash
cp .env.example .env
```

至少需要根据你的运行环境配置：

```env
API_HOST=0.0.0.0
API_PORT=28603
DB_ACTIVE_PROFILE=local
GOOGLE_SERVICE_ACCOUNT_PATH=/absolute/path/to/service-account.json
DEFAULT_IMAGE_PROVIDER=gemini-3.1-flash-image-preview
HOT_COMBINED_OUTPUT_DIR=data/processed/hot_combined
```

图片生成服务、数据库、趋势来源和社媒来源的凭据都应放在本地 `.env`、运行环境变量或本地 ignored `secrets/` 目录中，不要提交到仓库。

## 凭据声明

项目运行时可能需要以下外部凭据。仓库只声明变量名和用途，不包含任何真实 key：

| 用途 | 环境变量 | 说明 |
| --- | --- | --- |
| Google Vertex/Gemini | `GOOGLE_SERVICE_ACCOUNT_PATH` | Google Cloud service account JSON 文件路径，用于通用 Gemini/Vertex 调用。 |
| Gemini 图片生成 | `GEMINI_IMAGE_SERVICE_ACCOUNT_PATH` | Gemini 图片生成使用的 service account JSON 文件路径；未配置时默认复用 `GOOGLE_SERVICE_ACCOUNT_PATH`。 |
| OpenAI / ChatGPT 图片生成 | `OPENAI_IMAGE_API_KEY` | 使用 OpenAI GPT Image 生成素材时需要。 |
| 即梦图片生成 | `JIMENG_API_KEY`、`JIMENG_ACCESS_KEY_ID`、`JIMENG_SECRET_ACCESS_KEY`、`JIMENG_SECURITY_TOKEN` | 仅在启用即梦图片生成 provider 时需要。 |
| last30days / 社媒来源 | `LAST30DAYS_CONFIG_DIR`、`SCRAPECREATORS_API_KEY` | 仅在启用外部社媒趋势集成时需要。 |
| 数据库 | `DB_*_USER`、`DB_*_PASSWORD` | 根据 `DB_ACTIVE_PROFILE` 选择 local/test/prod 对应配置。 |

真实凭据应通过运行环境变量、本地 ignored `.env` 或 ignored `secrets/` 目录提供，不应提交到 GitHub。

## 项目结构

```text
api/          FastAPI routers and schemas
core/         热点抓取、Prompt 生成、素材生成、任务状态和数据库逻辑
sources/      数据来源适配器
frontend/     当前正在使用的 Vite React 生产台
docs/         前端链路 API 和配置说明
doc/          业务和实现过程说明
```

## 文档

- [Frontend API](docs/API.md)
- [Configuration](docs/CONFIGURATION.md)
- [Contributing](CONTRIBUTING.md)
- [Security Policy](SECURITY.md)

## License

MIT
