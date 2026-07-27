from io import BytesIO
from pathlib import Path

from config.settings import BASE_DIR


def _resolve_path(path: str) -> Path:
    resolved = Path(path).expanduser()
    if not resolved.is_absolute():
        base_dir_resolved = BASE_DIR / resolved
        if base_dir_resolved.exists():
            return base_dir_resolved
        resolved = Path.cwd() / resolved
    return resolved


def overlay_logo_top_left(
    image_bytes: bytes,
    logo_path: str,
    *,
    width_ratio: float = 0.09,
    padding_ratio: float = 0.022,
) -> bytes:
    if not logo_path.strip():
        return image_bytes

    from PIL import Image

    resolved_logo_path = _resolve_path(logo_path)
    if not resolved_logo_path.exists():
        raise FileNotFoundError(f"Logo file not found: {resolved_logo_path}")

    with Image.open(BytesIO(image_bytes)) as base_image:
        canvas = base_image.convert("RGBA")
    with Image.open(resolved_logo_path) as logo_image:
        logo = logo_image.convert("RGBA")

    target_width = max(1, int(round(canvas.width * width_ratio)))
    scale = target_width / logo.width
    target_height = max(1, int(round(logo.height * scale)))
    logo = logo.resize((target_width, target_height), Image.LANCZOS)

    padding = max(1, int(round(canvas.width * padding_ratio)))
    canvas.alpha_composite(logo, (padding, padding))

    output = BytesIO()
    canvas.save(output, format="PNG")
    return output.getvalue()


def _load_notice_font(font_size: int):
    from PIL import ImageFont

    font_candidates = [
        "/Library/Fonts/Arial Unicode.ttf",
        "/System/Library/Fonts/ThonburiUI.ttc",
        "/System/Library/Fonts/SFNS.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for font_path in font_candidates:
        path = Path(font_path)
        if path.exists():
            return ImageFont.truetype(str(path), font_size)
    return ImageFont.load_default()


def _split_notice_into_two_lines(text: str) -> tuple[str, str]:
    normalized = " ".join(text.split())
    if not normalized:
        return "", ""

    words = normalized.split(" ")
    if len(words) > 1:
        total = sum(len(word) for word in words)
        target = total / 2
        best_index = 1
        best_delta = float("inf")
        running = 0
        for index, word in enumerate(words[:-1], start=1):
            running += len(word)
            delta = abs(running - target)
            if delta < best_delta:
                best_delta = delta
                best_index = index
        return " ".join(words[:best_index]), " ".join(words[best_index:])

    split_at = max(1, len(normalized) // 2)
    return normalized[:split_at], normalized[split_at:]


def overlay_risk_notice_top_right(
    image_bytes: bytes,
    risk_notice: str | None,
    *,
    width_ratio: float = 0.46,
    padding_ratio: float = 0.018,
    font_size_ratio: float = 0.021,
) -> bytes:
    if not risk_notice or not risk_notice.strip():
        return image_bytes

    from PIL import Image, ImageDraw

    with Image.open(BytesIO(image_bytes)) as base_image:
        canvas = base_image.convert("RGBA")

    line_one, line_two = _split_notice_into_two_lines(risk_notice)
    text = f"{line_one}\n{line_two}".strip()
    if not text:
        return image_bytes

    font_size = max(12, int(round(canvas.width * font_size_ratio)))
    font = _load_notice_font(font_size)
    draw = ImageDraw.Draw(canvas)

    max_width = int(round(canvas.width * width_ratio))
    padding = max(1, int(round(canvas.width * padding_ratio)))
    line_spacing = max(2, int(round(font_size * 0.16)))
    stroke_width = max(1, int(round(font_size * 0.08)))

    bbox = draw.multiline_textbbox(
        (0, 0),
        text,
        font=font,
        spacing=line_spacing,
        stroke_width=stroke_width,
        align="right",
    )
    text_width = bbox[2] - bbox[0]
    while text_width > max_width and font_size > 12:
        font_size -= 1
        font = _load_notice_font(font_size)
        line_spacing = max(2, int(round(font_size * 0.16)))
        stroke_width = max(1, int(round(font_size * 0.08)))
        bbox = draw.multiline_textbbox(
            (0, 0),
            text,
            font=font,
            spacing=line_spacing,
            stroke_width=stroke_width,
            align="right",
        )
        text_width = bbox[2] - bbox[0]

    x = max(padding, canvas.width - padding - text_width)
    y = padding
    draw.multiline_text(
        (x, y),
        text,
        font=font,
        fill=(255, 255, 255, 245),
        spacing=line_spacing,
        align="right",
        stroke_width=stroke_width,
        stroke_fill=(0, 0, 0, 120),
    )

    output = BytesIO()
    canvas.save(output, format="PNG")
    return output.getvalue()
