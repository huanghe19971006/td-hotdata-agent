import re
from dataclasses import dataclass


@dataclass(frozen=True)
class SizeSpec:
    label: str
    width: int
    height: int


def build_consistency_instruction(prompt: str, size_spec: SizeSpec) -> str:
    return (
        f"{prompt} 保持同一个主视觉，并适配为 {size_spec.width}x{size_spec.height}。"
    ).strip()


def build_size_instruction(prompt: str, size_spec: SizeSpec) -> str:
    return f"{prompt} 目标画面比例：{size_spec.label.replace('_', ':')}。".strip()


def build_safe_margin_instruction(prompt: str) -> str:
    return (
        f"{prompt} 按固定版式组织画面：业务文案、人物、手机和关键主体都放在安全区域内。"
        "顶部约 22% 区域必须是连续自然背景，不要形成任何横向分隔、遮罩、横条、色块、面板或留白块；"
        "这段顶部区域不放任何文案、人物头脸、手机或关键主体；"
        "所有重要元素必须完整可见、互不遮挡；"
        "四周边缘保持干净低细节，便于后续补边。"
    ).strip()


def build_complete_text_instruction(prompt: str) -> str:
    quoted_texts = extract_quoted_texts(prompt)
    if not quoted_texts:
        return prompt.strip()
    checklist = " ".join(f'"{text}"' for text in quoted_texts)
    return (
        f"{prompt} 文案完整性是硬性要求：必须完整呈现这些引号内文案：{checklist}。"
        "不得裁切、遮挡、漏字、截断或溢出；空间不足时优先缩小字号、换行或使用独立文案区。"
    ).strip()


def build_gemini_scene_prompt(
    scene_prompt: str,
    overlay_texts: list[str],
    hotspot_overlay_text: str | None = None,
) -> str:
    safe_scene_prompt = " ".join((scene_prompt or "").replace('"', "“").split())
    unique_overlay_texts = list(dict.fromkeys(text.strip() for text in overlay_texts if text.strip()))
    overlay_block = "\n".join(f'- "{text}"' for text in unique_overlay_texts) or "- 无额外业务文案"
    hotspot_text = (hotspot_overlay_text or "").strip()
    hotspot_block = f'- "{hotspot_text}"' if hotspot_text else "- 无热点文案"
    return (
        "下面的 <SCENE_DIRECTION> 内容只用于指导人物、场景、构图、道具、光线和氛围，"
        "绝对不能作为图片中的可见文字渲染，也不能逐字抄写到图上。\n\n"
        f"<SCENE_DIRECTION>\n{safe_scene_prompt}\n</SCENE_DIRECTION>\n\n"
        f"BUSINESS_OVERLAY:\n{overlay_block}\n\n"
        f"HOTSPOT_OVERLAY:\n{hotspot_block}"
    ).strip()


def build_size_prompt(
    prompt: str,
    size_spec: SizeSpec,
    *,
    include_text_integrity: bool = True,
    include_layout_safety: bool = True,
) -> str:
    size_prompt = build_size_instruction(
        build_consistency_instruction(prompt, size_spec),
        size_spec,
    )
    if include_layout_safety:
        size_prompt = build_safe_margin_instruction(size_prompt)
    if include_text_integrity:
        return build_complete_text_instruction(size_prompt)
    return size_prompt


def build_phone_physics_instruction(prompt: str) -> str:
    return (
        f"{prompt} 人物完整性是硬性要求：如果画面中出现人物，必须是身体归属清楚的完整人物，"
        "至少完整呈现头脸、躯干以及自然连接的手臂/手；不要只生成一只手、半截身体、无归属手臂或局部肢体。"
        "如果画面出现手机，不要展示手机正面 UI；只允许展示手机背面、边框或侧面，且不要遮挡业务文案。"
    ).strip()


def is_landscape_ad_size(size_spec: SizeSpec | None) -> bool:
    if size_spec is None:
        return False
    return size_spec.width / size_spec.height > 1.5


def extract_quoted_texts(prompt: str) -> list[str]:
    quoted_texts = re.findall(r'"([^"]+)"', prompt)
    return list(dict.fromkeys(text.strip() for text in quoted_texts if text.strip()))


def build_gemini_ad_production_prompt(
    prompt: str,
    *,
    size_spec: SizeSpec | None,
    has_anchor_reference: bool,
) -> str:
    quoted_texts = extract_quoted_texts(prompt)
    constraints = [
        "成品广告规则：",
        "- 生成一张完整的付费社交广告成品图：一个清晰场景和一个清晰产品信息。",
        "- 不要添加额外贷款事实、保证下款、二维码、银行名称、政府标识、第三方 logo、赞助标识、名人、贫困剥削、赌博、酒精、武器、奢侈炫耀或现金堆。",
        "",
        "版式优先级规则：",
        "- 顶部约 22% 区域必须是连续自然背景，不要形成任何横向分隔、遮罩、横条、色块、面板或留白块，也不要放任何文案、人物头脸、手机或关键主体。",
        "- 热点短文案必须放在画面垂直中部约 38%-62% 高度范围内的干净区域，不得进入顶部区域；业务叠加文案放在中下部或侧边干净区域，主体、人物和手机避开文案区域。",
        "",
        "文字规则：",
        "- 图上只允许出现引号内业务文案和热点短文案；不要生成品牌字标、logo、图标、水印或额外文字。",
        "- 引号内文案必须逐字保留并全部出现，不得翻译、改写、漏字、拼错、新增、裁切、遮挡或溢出。",
        "- 文字必须清晰可读；空间不足时优先换行、缩小字号或使用独立文案区，宁可留白也不要生成伪字、乱码或额外文字。",
        "",
        "真实感规则：",
        "- 如果画面中出现人物，必须是身体归属清楚的完整人物，至少完整呈现头脸、躯干以及自然连接的手臂/手；不要只生成一只手、半截身体、无归属手臂或局部肢体。",
        "- 场景必须符合真实世界的物理、人体结构、透视和物体交互逻辑；手、手指、手腕、握手机方式、视线方向、身体姿态和物体尺度都必须合理。",
        "- 如果画面出现手机，不要展示手机正面 UI；只允许展示手机背面、边框或侧面，且不要遮挡业务文案。",
        "- 不要拉伸、挤压、扭曲人物、手机或背景物体。",
        "- 不要生成任何 logo、品牌字标或图标。",
    ]
    if quoted_texts:
        mandatory_copy = "\n".join(
            f'  {index}. "{text}"'
            for index, text in enumerate(quoted_texts, start=1)
        )
        constraints.extend(
            [
                "",
                "必需叠加文案清单：",
                mandatory_copy,
                "- 每一项都必须出现一次，所有尺寸使用同一份清单。",
            ]
        )
    if has_anchor_reference:
        constraints.extend(
            [
                "",
                "适配规则：",
                "- 将第一张生成图作为源主视觉；其他尺寸保持相同场景、主体、产品信息和必需文案。",
                "- 只允许改变裁切、间距、文字位置和背景延展，以适配画面比例。",
            ]
        )
    else:
        constraints.extend(
            [
                "",
                "适配规则：",
                "- 构建干净可延展的主版式，顶部约 22% 区域和四周保留可自然补边的背景余量；顶部约 22% 区域必须是连续自然背景，不要形成任何横向分隔、遮罩、横条、色块、面板或留白块，也不要放任何文案。",
                "- 主体、手机和必需文案都要便于适配其他尺寸，避免极端近景、复杂人群和异常角度。",
            ]
        )
    if is_landscape_ad_size(size_spec):
        constraints.extend(
            [
                "",
                "横版规则：",
                "- 额外横向空间用于干净的文案区域，不要新增主体；优先使用左侧或右侧文案栏，并保证能容纳全部必需文案。",
            ]
        )
    if size_spec is not None and size_spec.height / size_spec.width > 1.5:
        constraints.extend(
            [
                "",
                "竖版规则：",
                "- 保持一个清晰主主体，使用上下留白适配竖版，不要拉伸人物或放大手机。",
                "- 在安全区域内把必需文案拆成短且可读的多行；裁切文字前必须先缩小字号。",
            ]
        )
    constraints.append("")
    constraints.append("只返回图片结果。")
    return f"{prompt}\n\n" + "\n".join(constraints)
