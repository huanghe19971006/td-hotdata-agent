# td-hotdata-agent

菲律宾热点数据提取与广告素材参考元素生成服务，支持：

- `POST /hotdata/fetch-news`
- `POST /hotdata/fetch-social`
- `POST /hotdata/fetch-combined`
- `POST /prompts/generate`
- `POST /assets/generate`
- `GET /health`

## 文档

- [API Reference](docs/API.md)
- [Configuration](docs/CONFIGURATION.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Contributing](CONTRIBUTING.md)
- [Security Policy](SECURITY.md)

## 本地启动

```bash
cd td-hotdata-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python entrypoints/server.py
```

服务默认监听：

```bash
http://127.0.0.1:28603
```

Swagger：

```bash
http://127.0.0.1:28603/docs
```

## 前端启动

前端是独立的 Vite React 应用：

```bash
td-hotdata-agent/frontend
```

本地启动：

```bash
cd td-hotdata-agent/frontend
npm install
npm run dev
```

前端默认地址：

```bash
http://127.0.0.1:5173
```

前端直接调用当前 FastAPI 接口，并额外使用：

- `GET /asset-records/{asset_record_id}/content`

## Docker 部署

构建镜像：

```bash
docker build -f td-hotdata-agent/Dockerfile -t td-hotdata-agent:latest ..
```

运行容器：

```bash
docker run --rm \
  --name td-hotdata-agent \
  -p 28603:28603 \
  --env-file td-hotdata-agent/.env \
  -e GOOGLE_SERVICE_ACCOUNT_PATH=/app/secrets/service-account.json \
  -v $(pwd)/td-hotdata-agent/data:/app/td-hotdata-agent/data \
  -v $(pwd)/td-hotdata-agent/secrets/service-account.json:/app/secrets/service-account.json:ro \
  td-hotdata-agent:latest
```

使用 `docker compose`：

```bash
cd td-hotdata-agent
cp docker-compose.example.yml docker-compose.yml
mkdir -p secrets
# 放置你的 Google service account JSON 到 secrets/service-account.json
docker compose up -d --build
```

## Kubernetes 部署

K8s 清单目录：

```bash
deploy/k8s/td-hotdata-agent
```

包含：

- `configmap.yaml`
- `secret.example.yaml`
- `deployment.yaml`
- `service.yaml`
- `kustomization.yaml`

部署步骤：

1. 先复制并编辑 Secret 示例：

```bash
cd deploy/k8s/td-hotdata-agent
cp secret.example.yaml secret.yaml
```

2. 把 `secret.yaml` 里的这些内容替换成真实值：

- `GOOGLE_SERVICE_ACCOUNT_JSON`
- `SCRAPECREATORS_API_KEY`
- 其他模型或图片生成相关 key

3. 确认 `deployment.yaml` 里的镜像占位符会在发布时替换成真实镜像地址：

```yaml
image: registry.example.com/mkt/td-hotdata-agent:latest
```

4. 应用配置：

```bash
kubectl apply -f secret.yaml
kubectl apply -k .
```

5. 如果目标命名空间还没有镜像拉取 Secret，需要额外创建 `docker-registry` 类型的 Secret。
   业务 Deployment 固定配置为下面 3 个镜像拉取 Secret，所以它们都需要预先存在于目标命名空间：

- `td-registry`
- `registry.overseas.southeast`
- `registry-kuainiujinke`

例如：

```bash
kubectl create namespace mkt-mexico --dry-run=client -o yaml | kubectl apply -f -

kubectl create secret docker-registry td-registry \
  -n mkt-mexico \
  --docker-server=registry.kuainiujinke.com \
  --docker-username='<your-registry-username>' \
  --docker-password='<your-registry-password>' \
  --docker-email='<your-email>'
```

检查状态：

```bash
kubectl get pods -n mkt-philippine
kubectl get svc -n mkt-philippine
kubectl logs deploy/td-hotdata-agent -n mkt-philippine
```

## Jenkins 发布

`td-hotdata-agent` 使用独立 Jenkins 脚本：

```bash
td-hotdata-agent/Jenkinsfile
```

这份脚本会做这些事：

- 从 Git 拉代码
- 构建 `td-hotdata-agent/Dockerfile`
- 推送镜像到 `overseas-registry.ap-southeast-1.cr.aliyuncs.com/td/td-hotdata-agent`
- 校验 K8s Secret
  - `td-hotdata-agent-secret`
  - `td-hotdata-agent-last30days-secret`
  - 镜像拉取 Secret
- 应用
  - `deploy/k8s/td-hotdata-agent/configmap.yaml`
  - `deploy/k8s/td-hotdata-agent/service.yaml`
  - `deploy/k8s/td-hotdata-agent/deployment.yaml`

Jenkins 运行时需要传这些变量：

- `ref`
- `namespace`
- `dockerRegistryCredentialId`
- `dbProfile`
- `ingressHost`（可选，优先级高于 `dbProfile`）

业务 Deployment 会固定 patch 成以下 3 个镜像拉取 Secret：

- `td-registry`
- `registry.overseas.southeast`
- `registry-kuainiujinke`

这 3 个 Secret 都需要预先存在于目标命名空间。
如果存在 `deploy/k8s/td-hotdata-agent/ingress.yaml`，流水线会把其中的 `host: ingress.example.com` 替换成最终的 Ingress 域名再 apply。
默认规则是使用 `ad-hotdata-agent.iloanmotor.com`。

如果显式传了 `ingressHost`，则以 `ingressHost` 为准。

这套 K8s 方案里，`last30days` 仍然保持外挂方式，不跟业务代码一起打进镜像。部署时会通过 `initContainer` 拉取技能仓库，挂到主容器里，然后主容器通过：

```bash
HOT_SOCIAL_LAST30DAYS_SCRIPT_PATH=/opt/last30days/scripts/last30days.py
```

调用。

`last30days` 的凭据在本地开发时仍然可以放在 `~/.config/last30days/.env`；如果是 K8s 部署，则通过 `td-hotdata-agent-last30days-secret` 挂载成文件，并由：

```bash
LAST30DAYS_CONFIG_DIR=/var/run/last30days-config
```

告诉 `last30days` 去哪个目录读 `.env`。

注意：

- 当前 K8s 清单默认 `data` 使用 `emptyDir`
- 如果你需要持久化 `data/processed/*` 输出，请把 `deployment.yaml` 里的 `emptyDir` 改成 `PersistentVolumeClaim`
- 当前默认社媒源不包含 `x`，这样可以避免额外的 Node.js 运行时依赖
- K8s 模板里不再硬编码 namespace，建议通过 `kubectl apply -n <namespace>` 或 Jenkins 发布时注入

## 社媒源部署说明

新闻接口开箱即用。社媒接口依赖外挂形式的 `last30days` skill。

相关环境变量：

```bash
HOT_SOCIAL_LAST30DAYS_SCRIPT_PATH=/opt/last30days/scripts/last30days.py
HOT_SOCIAL_LAST30DAYS_PYTHON=python
```

如果是 `Kubernetes` 部署，`last30days` 的认证配置通过 `td-hotdata-agent-last30days-secret` 挂载到 `LAST30DAYS_CONFIG_DIR=/var/run/last30days-config`。

## 推荐环境变量

至少配置：

```bash
API_HOST=0.0.0.0
API_PORT=28603
GOOGLE_SERVICE_ACCOUNT_PATH=/app/secrets/service-account.json
VERTEX_AI_REGION=us-central1
VERTEX_AI_MODEL=gemini-2.5-flash
HOT_COMBINED_OUTPUT_DIR=data/processed/hot_combined
```

社媒补充配置参考：

```bash
HOT_SOCIAL_DEFAULT_TOPIC=Philippines inflation fuel GCash Maya entertainment technology trends for credit loan advertising inspiration
HOT_SOCIAL_DEFAULT_SOURCES=tiktok,instagram,youtube,reddit
```

## 接口示例

健康检查：

```bash
curl http://127.0.0.1:28603/health
```

拉新闻：

```bash
curl -X POST http://127.0.0.1:28603/hotdata/fetch-news \
  -H "Content-Type: application/json" \
  -d '{
    "market": "ph",
    "days": 3,
    "limit": 10,
    "categories": ["finance", "consumption", "entertainment", "technology"]
  }'
```

拉社媒：

```bash
curl -X POST http://127.0.0.1:28603/hotdata/fetch-social \
  -H "Content-Type: application/json" \
  -d '{
    "market": "ph",
    "days": 3,
    "limit": 10,
    "sources": ["tiktok", "instagram", "youtube", "reddit"]
  }'
```

拉统一热点榜：

```bash
curl -X POST http://127.0.0.1:28603/hotdata/fetch-combined \
  -H "Content-Type: application/json" \
  -d '{
    "market": "ph",
    "days": 3,
    "limit": 30,
    "categories": ["finance", "consumption", "entertainment", "technology"],
    "sources": ["tiktok", "instagram", "youtube", "reddit"]
  }'
```

## License

MIT
