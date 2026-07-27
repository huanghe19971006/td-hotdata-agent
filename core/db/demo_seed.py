from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from config.settings import FeatureConfig
from core.db.mysql import connect_mysql
from core.db.repository import (
    create_hotdata_job,
    create_prompt_job,
    insert_hotdata_records,
    make_hotdata_job_ref,
    replace_prompt_records,
    update_hotdata_job_ui_state,
    update_prompt_job_ui_state,
)


logger = logging.getLogger(__name__)

DEMO_TOPIC = "demo-ai-key-missing"


def _iso_days_ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


def _demo_records() -> list[dict[str, Any]]:
    return [
        {
            "post_id": "demo-google-traffic-growth",
            "title": "Mobile wallet search interest rises in Indonesia",
            "source_content": "Google Trends sample signal showing renewed interest in digital wallet and micro-loan searches.",
            "source_type": "ai_public",
            "source_platform": "google",
            "platform": "google",
            "market": "id",
            "source_name": "Google Trends Demo",
            "source_url": "https://trends.google.com/",
            "category": "technology",
            "hot_score": 88,
            "date_posted": _iso_days_ago(1),
            "published_at": _iso_days_ago(1),
            "topic_tag": "金融科技",
            "freshness_label": "今日新增",
            "ad_fit_label": "推荐",
            "content_type": "数字金融",
            "market_tag": "INA",
            "risk_level": "low",
            "risk_reason": "示例热点仅用于产品演示，不含真实投放建议。",
            "production_status": "prompts_generated",
            "hotspot_cn": {
                "title": "印尼移动钱包搜索热度上升",
                "summary": "演示数据：用于展示热点筛选、详情抽屉和 Prompt 工作流。",
            },
            "creative_reference_elements": {
                "news_title": "Mobile wallet search interest rises in Indonesia",
                "social_title": "People are comparing wallet apps and small emergency loans",
            },
            "ad_material_elements": {
                "market": "id",
                "hot_keyword": "mobile wallet emergency cash",
                "target_audience": "Young salaried users comparing app-based financial tools",
                "pain_point": "Need a clear, fast way to understand short-term cash options",
                "selling_point": "Simple steps, transparent reminder, mobile-first experience",
                "tone": "trustworthy, practical, lightweight",
                "cta": "Check options in the app",
            },
            "ad_material_elements_cn": {
                "hot_keyword": "移动钱包与应急现金",
                "target_audience": "正在比较数字金融工具的年轻上班族",
                "pain_point": "需要快速理解短期资金周转选择",
                "selling_point": "步骤清晰、提醒透明、适合移动端",
                "tone": "可信、实用、轻量",
                "cta": "打开应用查看可选方案",
            },
            "source_metadata": {
                "approx_traffic": "50K+",
                "demo": True,
            },
        },
        {
            "post_id": "demo-tiktok-budget-phone",
            "title": "Budget phone upgrade clips gain attention",
            "source_content": "TikTok-style demo trend around affordable phone upgrades and app performance.",
            "source_type": "social",
            "source_platform": "tiktok",
            "platform": "tiktok",
            "market": "id",
            "source_name": "TikTok Creative Center Demo",
            "source_url": "https://ads.tiktok.com/business/creativecenter/",
            "category": "technology",
            "hot_score": 76,
            "date_posted": _iso_days_ago(2),
            "published_at": _iso_days_ago(2),
            "topic_tag": "手机升级",
            "freshness_label": "上升中",
            "ad_fit_label": "推荐",
            "content_type": "科技数码",
            "market_tag": "INA",
            "risk_level": "low",
            "risk_reason": "演示短视频热点，适合展示素材生产流程。",
            "production_status": "prompts_generated",
            "hotspot_cn": {
                "title": "平价手机升级内容获得关注",
                "summary": "演示数据：展示从社媒热点到广告要素、Prompt 的生产链路。",
            },
            "creative_reference_elements": {
                "social_title": "Budget phone upgrade before-after clips",
            },
            "ad_material_elements": {
                "market": "id",
                "hot_keyword": "budget phone upgrade",
                "target_audience": "Students and young workers using older Android phones",
                "pain_point": "Phone feels slow when running finance or shopping apps",
                "selling_point": "Lightweight app flow with clear progress feedback",
                "tone": "energetic, modern, helpful",
                "cta": "Try the quick check",
            },
            "ad_material_elements_cn": {
                "hot_keyword": "平价手机升级",
                "target_audience": "使用旧安卓手机的学生和年轻上班族",
                "pain_point": "运行金融或购物应用时手机卡顿",
                "selling_point": "轻量流程、进度反馈清晰",
                "tone": "有活力、现代、实用",
                "cta": "立即体验快速检测",
            },
            "source_metadata": {
                "views": "1.2M",
                "demo": True,
            },
        },
        {
            "post_id": "demo-facebook-family-budget",
            "title": "Family budgeting discussions trend in community groups",
            "source_content": "Facebook demo topic about household budgeting, bill reminders, and app-based planning.",
            "source_type": "social",
            "source_platform": "facebook",
            "platform": "facebook",
            "market": "id",
            "source_name": "Facebook Demo",
            "source_url": "https://www.facebook.com/",
            "category": "finance",
            "hot_score": 69,
            "date_posted": _iso_days_ago(3),
            "published_at": _iso_days_ago(3),
            "topic_tag": "家庭预算",
            "freshness_label": "稳定",
            "ad_fit_label": "谨慎",
            "content_type": "民生财务",
            "market_tag": "INA",
            "risk_level": "medium",
            "risk_reason": "涉及家庭预算和资金压力，演示时需强调合规表达。",
            "production_status": "prompts_generated",
            "hotspot_cn": {
                "title": "家庭预算讨论在社群中升温",
                "summary": "演示数据：适合展示风险标签和人工确认流程。",
            },
            "creative_reference_elements": {
                "social_title": "Family budgeting and bill reminder threads",
            },
            "ad_material_elements": {
                "market": "id",
                "hot_keyword": "family budget reminder",
                "target_audience": "Parents managing monthly bills and household expenses",
                "pain_point": "Hard to keep bills, school fees, and daily spending organized",
                "selling_point": "Calendar-style reminders and simple budget overview",
                "tone": "calm, family-oriented, responsible",
                "cta": "Plan this month",
            },
            "ad_material_elements_cn": {
                "hot_keyword": "家庭预算提醒",
                "target_audience": "管理每月账单和家庭支出的家长",
                "pain_point": "账单、学费和日常支出难以统筹",
                "selling_point": "日历式提醒和简洁预算概览",
                "tone": "沉稳、家庭化、负责任",
                "cta": "规划本月预算",
            },
            "source_metadata": {
                "engagement": "18K interactions",
                "demo": True,
            },
        },
    ]


def _demo_prompts(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    prompts: list[dict[str, Any]] = []
    for record in records:
        title = str(record.get("hotspot_cn", {}).get("title") or record.get("title") or "")
        post_id = str(record.get("post_id") or "")
        elements = record.get("ad_material_elements_cn") or {}
        prompts.append(
            {
                "post_id": post_id,
                "source_title": record.get("title"),
                "image_prompt_dimension_id": "feed_square",
                "image_prompt_dimension_name": "社媒方图",
                "general_image_prompt": (
                    f"方形社媒广告图，主题为“{title}”。画面包含手机应用界面、清晰的信息卡片、"
                    f"可信赖的现代生活场景。突出文案“{elements.get('hot_keyword', '演示热点')}”，"
                    "整体风格明亮、干净、适合移动端金融科技产品展示。"
                ),
                "prompt_cn": {
                    "summary": f"围绕“{title}”生成的演示 Prompt。",
                    "editable_prompt": (
                        f"请生成一张方形广告素材：{title}。主体为手机界面与真实生活场景结合，"
                        "强调可信、清晰、轻量的产品体验。"
                    ),
                    "risk_notice": record.get("risk_reason", ""),
                },
            }
        )
    return prompts


def _delete_existing_demo_data() -> None:
    with connect_mysql() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM hot_material_hotdata_job WHERE topic=%s",
                (DEMO_TOPIC,),
            )
            job_ids = [int(row["id"]) for row in cursor.fetchall() if row.get("id") is not None]
            if not job_ids:
                connection.commit()
                return
            placeholders = ", ".join(["%s"] * len(job_ids))
            cursor.execute(
                f"SELECT id FROM hot_material_hotdata_record WHERE job_id IN ({placeholders})",
                tuple(job_ids),
            )
            hotdata_record_ids = [int(row["id"]) for row in cursor.fetchall() if row.get("id") is not None]
            cursor.execute(
                f"SELECT id FROM hot_material_prompt_job WHERE input_ref IN ({', '.join(['%s'] * len(job_ids))})",
                tuple(make_hotdata_job_ref(job_id) for job_id in job_ids),
            )
            prompt_job_ids = [int(row["id"]) for row in cursor.fetchall() if row.get("id") is not None]
            if prompt_job_ids:
                prompt_placeholders = ", ".join(["%s"] * len(prompt_job_ids))
                cursor.execute(f"DELETE FROM hot_material_prompt_record WHERE prompt_job_id IN ({prompt_placeholders})", tuple(prompt_job_ids))
                cursor.execute(f"DELETE FROM hot_material_prompt_job WHERE id IN ({prompt_placeholders})", tuple(prompt_job_ids))
            if hotdata_record_ids:
                record_placeholders = ", ".join(["%s"] * len(hotdata_record_ids))
                cursor.execute(f"DELETE FROM hot_material_ad_element_record WHERE hotdata_record_id IN ({record_placeholders})", tuple(hotdata_record_ids))
                cursor.execute(f"DELETE FROM hot_material_hotdata_record WHERE id IN ({record_placeholders})", tuple(hotdata_record_ids))
            cursor.execute(f"DELETE FROM hot_material_hotdata_job WHERE id IN ({placeholders})", tuple(job_ids))
        connection.commit()


def ensure_demo_data() -> None:
    if not FeatureConfig.DEMO_DATA_ENABLED:
        return
    try:
        _delete_existing_demo_data()
        records = _demo_records()
        selected_post_ids = [str(records[0]["post_id"])]
        job_id = create_hotdata_job(
            job_type="combined",
            market="id",
            status="completed",
            days=7,
            item_limit=len(records),
            categories=["technology", "finance", "social"],
            topic=DEMO_TOPIC,
            sources=["google", "tiktok", "facebook"],
            item_count=len(records),
            news_count=1,
            social_count=2,
            warnings=["演示数据：AI 生成入口不会实际调用大模型。"],
        )
        insert_hotdata_records(job_id, records, "combined", "id")
        update_hotdata_job_ui_state(
            job_id,
            selected_post_ids=selected_post_ids,
            active_post_id=selected_post_ids[0],
        )
        prompt_job_id = create_prompt_job(
            market="id",
            asset_type="image",
            input_ref=make_hotdata_job_ref(job_id),
            prompt_count=len(records),
        )
        replace_prompt_records(prompt_job_id, _demo_prompts(records))
        update_prompt_job_ui_state(prompt_job_id, selected_prompt_indices=[0])
        logger.info("Demo hotdata seed completed. hotdata_job_id=%s prompt_job_id=%s", job_id, prompt_job_id)
    except Exception:
        logger.exception("Failed to seed demo hotdata data.")
