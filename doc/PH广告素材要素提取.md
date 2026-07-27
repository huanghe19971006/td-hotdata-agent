# 菲律宾Facebook热门帖 → 信贷广告素材要素提取方案
## 一、核心思路
菲律宾本土信贷广告类型：学费贷、应急贷、消费分期、灾后贷、小微经营贷。

从菲律宾**Facebook热门消费/金融利率帖子+评论区**，挖掘**原生热门关键词、社会节点、用户情绪、真实痛点、人群、贷款需求、营销时机、文案风格、转化诱因**，结构化沉淀成广告素材生产要素，**直接用来写广告文案、定配图、选投放时段、圈选人群**，精准提升曝光+转化率。

---

## 二、素材提取要素
| 字段 | 含义 & 菲律宾落地用途 |
|---------|----------------------|
| `market` | 目标市场，固定为：PH |
| `hot_keyword` | 热门关键词：学费、应急和救灾等 |
| `context` | 背景：开学、台风、电商大促、通胀涨价 |
| `emotion` | 情绪：焦虑、欲望、恐惧等 |
| `target_group` | 精准目标人群：大学生、职场上班族、单亲家庭、街边小店主、台风受灾居民、零工自由职业者 |
| `demand_type` | 信贷需求类型：学费贷款、医疗应急贷、日常消费分期、灾后建房贷、小微生意周转、电商大促分期 |
| `pain_point` | 具象痛点（比emotion更落地）：一次性付不起学费、发薪日前资金缺口、银行贷款门槛太高、害怕高利息被坑、台风后无钱修房 |
| `hot_time_window` | 社媒热门时间窗口：6月开学季、5-10月台风季、6.6/11.11电商大促、12月圣诞年货季、每月发薪前3天 |
| `language_tone` | 本土文案语气：Taglish混搭共情风、直白接地气吐槽、温柔安抚式、福利促销式、避坑科普式 |
| `convert_incentive` | 用户最吃的转化诱因：0%分期、低年化利率、无抵押、GCash秒到账、无需银行卡、快速审批、隐藏费用全包 |
| `content_form` | 高曝光素材形式：走心图文、生活场景实拍、口语口播、清单科普、网友共鸣问答 |
| `user_budget_level` | 借款预算层级：小额1k-5k比索、中额5k-50k比索、大额50k+比索 |
| `taboo_keyword` | 合规避雷词（菲律宾BSP/SEC监管）：规避“100%获批、零审核、无脑下款”等违规词，从社媒负面评论提取用户反感话术 |
| `spread_motivation` | 高传播动机：共情共鸣、省钱避坑、福利分享、生活刚需，用来做易转发的广告素材 |

---

## 三、统一最终标准要素结构
```json
{
  "market": "PH",
  "hot_keyword": "热门原生关键词（Taglish/英文）",
  "context": "社会时事/生活场景背景",
  "emotion": "用户核心情绪",
  "target_group": "精准目标人群",
  "demand_type": "信贷需求品类",
  "pain_point": "具体资金痛点",
  "hot_time_window": "热门营销时间窗口",
  "language_tone": "广告文案适配语气",
  "convert_incentive": "转化刺激卖点",
  "content_form": "高曝光素材形式",
  "user_budget_level": "用户借款预算层级",
  "taboo_keyword": "合规避雷敏感词",
  "spread_motivation": "素材传播共情点"
}
```

---

## 四、从Facebook帖子提取的简易规则
1. **hot_keyword**：提取帖子高频词、标签，如 `Tuition Fee、High Interest、Calamity Loan、0% Installment`
2. **context**：抓取帖子时事背景——开学、台风、电商大促、通胀涨价
3. **emotion**：从文案/评论抓取情绪：Anxiety焦虑、Worried担忧、Excited期待、Frustrated无奈、Trust谨慎
4. **target_group**：帖子评论自曝身份：学生、Employee、SME Owner、Housewife
5. **hot_time_window**：从帖子时间+话题，锁定季节性节点
6. **language_tone**：模仿热门高赞帖子的Taglish口语风格，不用书面英语

---

## 五、3条菲律宾真实提取示例
### 示例1：开学季学费信贷
```json
{
  "market": "PH",
  "hot_keyword": "Tuition Fee",
  "context": "Opening of classes in June",
  "emotion": "Anxiety",
  "target_group": "College Students & Parents",
  "demand_type": "Education Loan",
  "pain_point": "Cannot pay full tuition at one time",
  "hot_time_window": "June School Opening Season",
  "language_tone": "Empathetic Taglish",
  "convert_incentive": "Low interest, flexible monthly installment",
  "content_form": "Life scene graphic post",
  "user_budget_level": "Medium 5k-50k PHP",
  "taboo_keyword": "Instant approve, no check",
  "spread_motivation": "Parenting & education empathy"
}
```

### 示例2：台风季自然灾害应急信贷
```json
{
  "market": "PH",
  "hot_keyword": "Calamity Loan",
  "context": "Typhoon season hits Luzon",
  "emotion": "Helpless",
  "target_group": "Affected Residents, Home Owner",
  "demand_type": "Disaster Emergency Loan",
  "pain_point": "No money for house repair and daily supplies",
  "hot_time_window": "May-Oct Typhoon Season",
  "language_tone": "Warm & reassuring",
  "convert_incentive": "No collateral, fast disbursement",
  "content_form": "Real scene short video",
  "user_budget_level": "Medium-Large 20k-100k PHP",
  "taboo_keyword": "Super low interest gimmick",
  "spread_motivation": "Disaster relief public empathy"
}
```

### 示例3：电商大促利率分期消费
```json
{
  "market": "PH",
  "hot_keyword": "0% Installment",
  "context": "Lazada 6.6 Big Sale",
  "emotion": "Excited",
  "target_group": "Young Office Workers, Online Shoppers",
  "demand_type": "Consumption Installment",
  "pain_point": "Want to buy gadgets but short of cash",
  "hot_time_window": "6.6 / 11.11 Shopping Festival",
  "language_tone": "Promotional Taglish",
  "convert_incentive": "0% interest for 12 months, no hidden fee",
  "content_form": "Discount list graphic",
  "user_budget_level": "Small-Medium 1k-30k PHP",
  "taboo_keyword": "Free loan",
  "spread_motivation": "Shopping discount benefit sharing"
}
```

