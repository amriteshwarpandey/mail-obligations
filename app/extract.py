import base64
import json
from datetime import date
from typing import Any, Optional, Tuple

import fitz  # PyMuPDF
from openai import OpenAI

from app.config import settings
from app.models import ActionItem, MailExtraction, MoneyItem


def _pdf_text_and_maybe_image(data: bytes) -> Tuple[str, Optional[bytes]]:
    """Return extracted text; if text is thin, render first page as PNG for vision."""
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        parts: list[str] = []
        for i in range(min(doc.page_count, 8)):
            parts.append(doc.load_page(i).get_text("text") or "")
        text = "\n".join(parts).strip()
        image_png: Optional[bytes] = None
        if len(text) < 80 and doc.page_count > 0:
            page = doc.load_page(0)
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            image_png = pix.tobytes("png")
        return text, image_png
    finally:
        doc.close()


EXTRACTION_INSTRUCTIONS = """You are an assistant for a mail-to-obligations product.
Given postal mail or a scan, extract structured obligations.

Rules:
- Never invent legal outcomes; flag uncertainty in red_flags.
- Parse amounts and currencies when visible; otherwise use empty amounts array.
- due_dates: use ISO 8601 (YYYY-MM-DD) only when a calendar date is reasonably inferable.
  If ambiguous, omit from due_dates and mention in reminders_suggested.
- urgency: critical for shutoff/eviction/court; high for taxes and insurance lapses;
  medium for routine bills; low for FYI notices.
- action_items: concrete tasks (pay, appeal, send documents, call).
Output a single JSON object with these exact keys:
sender (string|null), document_type (string|null), subject_or_reference (string|null),
summary (string), amounts (array of {amount, currency, description}),
due_dates (array of strings), urgency (string),
action_items (array of {title, due_date, priority}),
reminders_suggested (array of strings), red_flags (array of strings).
"""


def extract_from_document(
    *,
    filename: str,
    mime: str,
    raw: bytes,
    client: Optional[OpenAI] = None,
) -> MailExtraction:
    if not settings.openai_api_key:
        return _mock_extraction(filename)

    oai = client or OpenAI(api_key=settings.openai_api_key)
    text_body = ""
    image_b64: Optional[str] = None
    vision_mime: Optional[str] = None

    lower = filename.lower()
    if lower.endswith(".pdf") or mime == "application/pdf":
        text_body, png = _pdf_text_and_maybe_image(raw)
        if png:
            image_b64 = base64.standard_b64encode(png).decode("ascii")
            vision_mime = "image/png"
    elif mime.startswith("image/") or lower.endswith((".png", ".jpg", ".jpeg", ".webp")):
        image_b64 = base64.standard_b64encode(raw).decode("ascii")
        if mime.startswith("image/"):
            vision_mime = mime.split(";")[0].strip()
        elif lower.endswith(".png"):
            vision_mime = "image/png"
        elif lower.endswith(".webp"):
            vision_mime = "image/webp"
        else:
            vision_mime = "image/jpeg"
    else:
        text_body = raw.decode("utf-8", errors="replace")[:20000]

    user_content: str | list[dict[str, Any]]
    if image_b64:
        mime_for_img = vision_mime or "image/png"
        parts: list[dict[str, Any]] = [
            {
                "type": "image_url",
                "image_url": {"url": f"data:{mime_for_img};base64,{image_b64}"},
            },
        ]
        if text_body:
            parts.append({"type": "text", "text": f"Filename: {filename}\n---\n{text_body}"})
        else:
            parts.append({"type": "text", "text": f"Filename: {filename}"})
        user_content = parts
    else:
        user_content = f"Filename: {filename}\n---\n{text_body or '(no text extracted)'}"

    resp = oai.chat.completions.create(
        model=settings.openai_model,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": EXTRACTION_INSTRUCTIONS},
            {"role": "user", "content": user_content},
        ],
    )
    raw_json = resp.choices[0].message.content or "{}"
    data = json.loads(raw_json)
    return MailExtraction.model_validate(data)


def _mock_extraction(filename: str) -> MailExtraction:
    today = date.today().isoformat()
    return MailExtraction(
        sender="Demo Sender (set OPENAI_API_KEY for real extraction)",
        document_type="demo_notice",
        subject_or_reference=filename,
        summary="Demo mode: add OPENAI_API_KEY in .env to run GPT extraction on your upload.",
        amounts=[MoneyItem(amount="120.00", currency="USD", description="Example amount")],
        due_dates=[today],
        urgency="medium",
        action_items=[
            ActionItem(
                title="Review uploaded mail",
                due_date=today,
                priority="high",
            )
        ],
        reminders_suggested=["Configure API key, then re-upload this file."],
        red_flags=["Demo extraction is not authoritative."],
    )
