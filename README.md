# td-hotdata-agent

多市场热点数据提取与广告素材生成服务。当前前端正在使用的是一条完整生产链路：

1. 选择市场、数据来源和时间范围。
2. 从 Google Trends、TikTok Creative Center、Meta/Facebook 等前端可选来源抓取并沉淀热点记录。
3. 在历史任务中筛选、查看和删除记录。
4. 进入热点详情，生成/编辑创意 Prompt。
5. 选择图片生成服务，批量生成广告素材。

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

图片生成服务、数据库、趋势来源和社媒来源的凭据都应放在本地 `.env`、Docker/Kubernetes Secret 或本地 ignored `secrets/` 目录中，不要提交到仓库。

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
- [Deployment](docs/DEPLOYMENT.md)
- [Contributing](CONTRIBUTING.md)
- [Security Policy](SECURITY.md)

## License

MIT
