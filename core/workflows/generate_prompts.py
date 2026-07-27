import logging

from core.db.repository import create_prompt_job, make_prompt_job_ref, replace_prompt_records
from core.prompt_generation.image_prompts import generate_image_prompt_items

logger = logging.getLogger(__name__)

def generate_image_prompts_records(input_ref: str, records: list[dict], market: str) -> tuple[int, list[dict], str]:
    from core.gemini_client import GeminiClient

    prompts = generate_image_prompt_items(records, market, client=GeminiClient())
    prompt_job_id = create_prompt_job(
        market=market,
        asset_type="image",
        input_ref=input_ref,
        prompt_count=len(prompts),
    )
    replace_prompt_records(prompt_job_id, prompts)
    output_ref = make_prompt_job_ref(prompt_job_id)
    logger.info(
        "Image prompts generated. market=%s input_ref=%s prompt_job_id=%s prompt_count=%s output_ref=%s",
        market,
        input_ref,
        prompt_job_id,
        len(prompts),
        output_ref,
    )
    return prompt_job_id, prompts, output_ref
