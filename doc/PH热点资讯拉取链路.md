# 菲律宾热点资讯拉取链路

## 目标

为菲律宾现金信贷广告素材生产补齐前置数据链路：

1. 拉取最近 N 天菲律宾金融、消费、娱乐、科技热点新闻。
2. 去重、过滤、按热点分排序，默认输出近 3 天 Top 10。
3. 将每条资讯映射为现有广告素材要素结构，并直接写入当前数据库链路。
4. 后续直接进入 Prompt 生成和素材生成链路。

## 数据源

当前默认使用 Google News RSS，无需 API Key。

默认配置：

```env
HOT_NEWS_DEFAULT_LOOKBACK_DAYS=3
HOT_NEWS_DEFAULT_LIMIT=10
HOT_NEWS_DEFAULT_CATEGORIES=finance,consumption,entertainment,technology
HOT_NEWS_GOOGLE_NEWS_LOCALE=en-PH
HOT_NEWS_GOOGLE_NEWS_REGION=PH
HOT_NEWS_GOOGLE_NEWS_CEID=PH:en
```

类别覆盖：

| category | 关注点 | 信贷素材用途 |
| --- | --- | --- |
| `finance` | BSP、通胀、汇率、电子钱包、贷款、金融科技 | 应急周转、透明费用、移动申请 |
| `consumption` | 油价、学费、购物节、交通和日常消费 | 发薪日前现金缺口、分期消费、通勤支出 |
| `entertainment` | 演出、电影、P-pop、娱乐事件、体育粉丝热点 | 小额生活消费、barkada 场景、FOMO |
| `technology` | AI、手机、通信、App、创业和数字经济 | 手机升级、线上工作、数字钱包用户 |

## 热度分逻辑

热点排序由以下信号合成：

1. 类别权重：金融和消费对信贷广告更直接，权重更高。
2. 近 3 天新鲜度：发布时间越近，分数越高。
3. 信贷相关关键词：loan、credit、GCash、Maya、inflation、fuel、tuition、payday 等。
4. 来源优先级：BusinessWorld、Philstar、Inquirer、Rappler、GMA、ABS-CBN 等菲律宾主流来源加权。

## CLI 用法

```bash
cd td-hotdata-agent
.venv/bin/python entrypoints/main.py --fetch-news --market ph --days 3 --limit 10
```

指定类别：

```bash
cd td-hotdata-agent
.venv/bin/python entrypoints/main.py \
  --fetch-news \
  --market ph \
  --days 3 \
  --limit 8 \
  --categories finance,consumption,technology
```

输出记录已经包含：

```json
{
  "rank": 1,
  "platform": "news",
  "post_id": "news-...",
  "url": "https://news.google.com/...",
  "date_posted": "2026-06-01T10:00:00+00:00",
  "source_name": "GMA News Online",
  "source_content": "资讯标题、摘要、类别和来源",
  "hot_score": 82.5,
  "category": "finance",
  "ad_material_elements": {
    "market": "PH",
    "hot_keyword": "Inflation / Presyo",
    "context": "Household budgets affected by prices, peso, and rate news - reference news: ...",
    "emotion": "Cautious budgeting",
    "target_group": "Salary workers, families, micro-entrepreneurs",
    "demand_type": "Emergency Cash Loan",
    "pain_point": "Daily expenses rise faster than available cash",
    "hot_time_window": "News cycle plus next salary cutoff",
    "language_tone": "Trust-building Taglish with clear-cost framing",
    "convert_incentive": "Transparent fees, no collateral, quick review",
    "content_form": "Bills and grocery-budget explainer graphic",
    "user_budget_level": "Small-Medium 1k-30k PHP",
    "taboo_keyword": "100% approved, no checking, free money, guaranteed loan, hidden fee",
    "spread_motivation": "Shared cost-of-living pressure"
  }
}
```

## API 用法

```http
POST /hotdata/fetch-news
Content-Type: application/json

{
  "market": "ph",
  "days": 3,
  "limit": 10,
  "categories": ["finance", "consumption", "entertainment", "technology"]
}
```

响应会返回 `records` 和数据库引用形式的 `output_path`。

## 下游衔接

拉取输出直接进入当前 Prompt 生成链路：

```python
from core.workflows.generate_prompts import generate_image_prompts_records

prompt_job_id, prompts, output_path = generate_image_prompts_records(
    input_ref="db://hotdata-jobs/123",
    records=[...],
    market="ph",
)
```

## 社媒热点补充

新闻链路负责“发生了什么”，社媒链路负责“大家怎么讨论”。社媒链路复用 `$last30days` 引擎，输出同样可直接进入当前 DB 驱动的 Prompt 生成链路的数据。

默认配置：

```env
HOT_SOCIAL_DEFAULT_LOOKBACK_DAYS=3
HOT_SOCIAL_DEFAULT_LIMIT=10
HOT_SOCIAL_DEFAULT_TOPIC=Philippines inflation fuel GCash Maya entertainment technology trends for credit loan advertising inspiration
HOT_SOCIAL_DEFAULT_SOURCES=x,tiktok,instagram,youtube,reddit
HOT_SOCIAL_LAST30DAYS_SCRIPT_PATH=/Users/pengshanxiu/.agents/skills/last30days/scripts/last30days.py
HOT_SOCIAL_LAST30DAYS_PYTHON=python3.14
HOT_SOCIAL_LAST30DAYS_SAVE_DIR=data/processed/last30days
HOT_SOCIAL_OUTPUT_DIR=data/processed/hot_social
HOT_SOCIAL_RUN_TIMEOUT_SECONDS=300
HOT_SOCIAL_QUICK_MODE=true
```

CLI：

```bash
cd td-hotdata-agent
.venv/bin/python3.14 entrypoints/main.py \
  --fetch-social \
  --market ph \
  --days 3 \
  --limit 10 \
  --sources x,tiktok,instagram,youtube,reddit
```

API：

```http
POST /hotdata/fetch-social
Content-Type: application/json

{
  "market": "ph",
  "days": 3,
  "limit": 10,
  "sources": ["x", "tiktok", "instagram", "youtube", "reddit"]
}
```

社媒源凭据不放在 `td-hotdata-agent/.env`，而是放在 `$last30days` 的配置里：

```bash
mkdir -p ~/.config/last30days
cat > ~/.config/last30days/.env <<'EOF'
XAI_API_KEY=
SCRAPECREATORS_API_KEY=
BRAVE_API_KEY=
EOF
chmod 600 ~/.config/last30days/.env
```

也可以安装 `yt-dlp` 启用 YouTube：

```bash
brew install yt-dlp
```
