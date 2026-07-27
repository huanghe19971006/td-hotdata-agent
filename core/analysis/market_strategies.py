from dataclasses import dataclass


@dataclass(frozen=True)
class FacebookMarketStrategy:
    code: str
    aliases: tuple[str, ...]
    country_name_cn: str
    hot_keyword_rule: str
    hot_keyword_schema_hint: str
    system_local_guidance: str
    max_output_tokens: int
    default_output_path: str
    reference_notes: tuple[str, ...] = ()

    def build_system_prompt(self) -> str:
        lines = [
            f"你是一个{self.country_name_cn}信贷广告策略分析器，目标是从 Facebook 帖子提取可直接用于“广告素材生成”的结构化要素。",
            "请严格遵循以下要求：",
            "1) 只输出 JSON 对象，不要输出任何解释、前后缀、Markdown。",
            "2) 输出字段必须完整，字段名必须与 schema 一致。",
            f'3) market 固定输出 "{self.code}"。',
            f"4) {self.hot_keyword_rule}",
        ]
        if self.system_local_guidance:
            lines.append(f"5) {self.system_local_guidance}")
            lines.append('6) 若信息不足，不要留空，输出最合理的 "unknown" 或保守推断。')
            lines.append("7) taboo_keyword 必须是“需要规避”的违规或反感表达，不是推荐文案。")
        else:
            lines.append('5) 若信息不足，不要留空，输出最合理的 "unknown" 或保守推断。')
            lines.append("6) taboo_keyword 必须是“需要规避”的违规或反感表达，不是推荐文案。")
        return "\n".join(lines)

    def build_user_prompt(self, content: str, date_posted: str | None, hashtags: list[str]) -> str:
        hashtag_text = ", ".join(hashtags) if hashtags else "none"
        date_text = date_posted or "unknown"
        reference_text = ""
        if self.reference_notes:
            notes = "\n".join(f"- {note}" for note in self.reference_notes)
            reference_text = f"\n\n{self.country_name_cn}信贷广告参考：\n{notes}"

        return f"""
请根据下面 Facebook 贴文提取“{self.country_name_cn}信贷广告素材生成要素”。
可结合帖文文本、时间和 hashtag 做推断，目标是能直接指导广告文案、素材形式和投放时机。

输出 JSON Schema：
{{
  "market": "{self.code}",
  "hot_keyword": "热门原生关键词（{self.hot_keyword_schema_hint}）",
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
}}{reference_text}

输入信息：
- date_posted: {date_text}
- hashtags: {hashtag_text}
- post_content:
{content}
""".strip()


MARKET_STRATEGIES: dict[str, FacebookMarketStrategy] = {
    "mx": FacebookMarketStrategy(
        code="MX",
        aliases=("mx", "mexico", "墨西哥"),
        country_name_cn="墨西哥",
        hot_keyword_rule="hot_keyword 优先输出墨西哥用户常见西语关键词；其余字段可中西混合但要清晰可执行。",
        hot_keyword_schema_hint="墨西哥西语优先",
        system_local_guidance=(
            "围绕墨西哥本地语境做保守推断，例如 beca、tesis、universidad、quincena、"
            "Coppel、Oxxo、SPEI、emergencia、gastos escolares、remesas 等。"
        ),
        max_output_tokens=4096,
        default_output_path="output/MX-facebook-analysis.json",
        reference_notes=(
            "常见需求：学费/论文/毕业支出、医疗急用、发薪日前周转、小微生意周转、家电/手机分期、汇款到账前过桥。",
            "本地时机：quincena 前后、开学季、返校/毕业季、Buen Fin、圣诞/年末、Semana Santa、母亲节、突发公共事件。",
            "转化诱因：rápido、sin aval、sin buró abusivo、SPEI、Oxxo pago、pagos quincenales、plazos flexibles、costos claros。",
            '合规避雷：规避“100% aprobado”“sin revisar buró”“dinero gratis”“cero interés absoluto”“sin contrato”等过度承诺。',
        ),
    ),
    "pk": FacebookMarketStrategy(
        code="PK",
        aliases=("pk", "pakistan", "巴基斯坦"),
        country_name_cn="巴基斯坦",
        hot_keyword_rule="优先输出乌尔都语/英文高频本地关键词到 hot_keyword；其余字段可中英混合但要清晰可执行。",
        hot_keyword_schema_hint="乌尔都语/英文优先",
        system_local_guidance=(
            "围绕巴基斯坦本地语境做保守推断，例如 mehngai、petrol、bill、school fee、"
            "Easypaisa、JazzCash、salary、remittance、PSL、mobile recharge 等。"
        ),
        max_output_tokens=4096,
        default_output_path="output/PK-facebook-analysis.json",
        reference_notes=(
            "常见需求：账单周转、学费/补习费、工资日前现金缺口、医疗急用、小生意补货、手机与数据支出。",
            "本地时机：发薪日前后、开学缴费期、斋月/开斋节、婚礼季、板球赛事热度期、突发公共事件。",
            "转化诱因：快速审核、费用清晰、分期灵活、移动端申请、到账明确、无抵押流程简化。",
            '合规避雷：规避“100% approved”“free money”“instant guaranteed loan”“zero cost”等过度承诺。',
        ),
    ),
    "th": FacebookMarketStrategy(
        code="TH",
        aliases=("th", "thailand", "泰国"),
        country_name_cn="泰国",
        hot_keyword_rule="优先输出泰语/英文高频本地关键词到 hot_keyword；其余字段可中英混合但要清晰可执行。",
        hot_keyword_schema_hint="泰语/英文优先",
        system_local_guidance=(
            "围绕泰国本地语境做保守推断，例如 baht、PromptPay、ค่าไฟ、ค่าครองชีพ、"
            "ผ่อน、เงินเดือน、หนี้ครัวเรือน、7-Eleven、school expense 等。"
        ),
        max_output_tokens=4096,
        default_output_path="output/TH-facebook-analysis.json",
        reference_notes=(
            "常见需求：生活费周转、账单缴费、学费支出、手机分期、小商贩备货、旅游与节庆前现金缺口。",
            "本地时机：发薪日、开学期、宋干节、年末促销、演唱会/赛事售票、突发民生新闻。",
            "转化诱因：流程简单、费用透明、分期灵活、移动端操作、到账快、适合小额周转。",
            '合规避雷：规避“guaranteed approval”“no review”“free money”“0% forever”等误导表达。',
        ),
    ),
    "ph": FacebookMarketStrategy(
        code="PH",
        aliases=("ph", "philippines", "philippine", "菲律宾"),
        country_name_cn="菲律宾",
        hot_keyword_rule="优先输出 Taglish/英文关键词到 hot_keyword；其余字段可中英混合但要清晰可执行。",
        hot_keyword_schema_hint="Taglish/英文优先",
        system_local_guidance="",
        max_output_tokens=2200,
        default_output_path="output/ph-facebook-analysis.json",
    ),
    "id": FacebookMarketStrategy(
        code="ID",
        aliases=("id", "indonesia", "印尼", "印度尼西亚"),
        country_name_cn="印尼",
        hot_keyword_rule="优先输出印尼语/英文高频本地关键词到 hot_keyword；其余字段可中英混合但要清晰可执行。",
        hot_keyword_schema_hint="印尼语/英文优先",
        system_local_guidance=(
            "围绕印尼本地语境做保守推断，例如 inflasi、BBM、sembako、gaji、tagihan、"
            "pinjol、OVO、DANA、GoPay、motor、anak sekolah 等。"
        ),
        max_output_tokens=4096,
        default_output_path="output/ID-facebook-analysis.json",
        reference_notes=(
            "常见需求：日常周转、账单缴费、学费支出、手机/摩托相关支出、小店补货、节庆采购前资金缺口。",
            "本地时机：发薪日前后、开学期、开斋节前后、双11/双12、电商大促、突发民生新闻。",
            "转化诱因：申请快、费用透明、分期灵活、移动端操作、适合小额应急与消费周转。",
            '合规避雷：规避“pasti cair”“100% approved”“tanpa cek apapun”“uang gratis”等夸张承诺。',
        ),
    ),
}

MARKET_ALIASES = {
    alias: key
    for key, strategy in MARKET_STRATEGIES.items()
    for alias in strategy.aliases
}


def get_market_strategy(market: str) -> FacebookMarketStrategy:
    normalized = (market or "").strip().lower()
    key = MARKET_ALIASES.get(normalized)
    if not key:
        supported = ", ".join(sorted(MARKET_ALIASES))
        raise ValueError(f"Unsupported market: {market}. Supported markets: {supported}")
    return MARKET_STRATEGIES[key]
