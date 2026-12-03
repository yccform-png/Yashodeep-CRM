import base64
import json
import logging
from typing import Any, Dict, Optional
import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


async def verify_payment_screenshot_with_ai(
    image_bytes: bytes,
    mime_type: str = "image/jpeg",
    caption: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Sends a compressed verification screenshot to Gemini Vision and extracts structured
    payment/transaction details as JSON.
    """
    api_key = settings.GEMINI_API_KEY
    if not api_key:
        logger.warning("[AIVerifier] GEMINI_API_KEY is not configured; skipping AI verification.")
        return {
            "configured": False,
            "is_payment_screenshot": False,
            "payment_status": "UNKNOWN",
            "remarks": "AI verification is not configured on the server yet (missing GEMINI_API_KEY).",
        }

    model = settings.GEMINI_VISION_MODEL or "gemini-2.0-flash"
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

    b64_image = base64.b64encode(image_bytes).decode("ascii")
    prompt = (
        "You are an institute fee verification assistant for Yashodeep Coaching Classes. "
        "Analyze this image and determine if it is a payment/UPI/bank transfer screenshot. "
        "Extract the exact details accurately. Respond ONLY with valid JSON matching this schema:\n"
        "{\n"
        '  "is_payment_screenshot": boolean,\n'
        '  "payment_status": "SUCCESS" | "PENDING" | "FAILED" | "UNKNOWN",\n'
        '  "amount": number | null,\n'
        '  "utr_or_reference": string | null,\n'
        '  "transaction_date": string | null,\n'
        '  "recipient_name_or_upi": string | null,\n'
        '  "remarks": string\n'
        "}"
    )
    if caption:
        prompt += f"\nUser caption: {caption}"

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {
                        "inline_data": {
                            "mime_type": mime_type,
                            "data": b64_image,
                        }
                    },
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }

    async with httpx.AsyncClient(timeout=25.0) as client:
        response = await client.post(endpoint, json=payload)
        if response.status_code >= 400:
            logger.error(f"[AIVerifier] Gemini API error ({response.status_code}): {response.text}")
            raise RuntimeError(f"AI Vision API returned HTTP {response.status_code}")

        data = response.json()
        raw_text = (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "{}")
        )
        parsed = json.loads(raw_text)
        parsed["configured"] = True
        return parsed


def format_ai_verification_reply(result: Dict[str, Any]) -> str:
    """Formats the AI verification JSON into a clean WhatsApp reply message."""
    if not result.get("configured", True):
        return (
            "📸 *Screenshot Received*\n"
            "Thank you! Our administration team will review your screenshot shortly."
        )

    if not result.get("is_payment_screenshot"):
        return (
            "⚠️ *Unable to Verify Payment*\n"
            f"{result.get('remarks') or 'The image does not appear to be a payment receipt screenshot.'}\n"
            "Please send a clear UPI / bank payment screenshot showing the Amount and UTR/Reference number."
        )

    status_val = result.get("payment_status", "UNKNOWN")
    amount = result.get("amount")
    utr = result.get("utr_or_reference") or "Not visible"
    tx_date = result.get("transaction_date") or "Not visible"
    recipient = result.get("recipient_name_or_upi") or "Not visible"

    status_icon = "✅" if status_val == "SUCCESS" else ("⏳" if status_val == "PENDING" else "❌")
    amount_str = f"₹{amount:,.2f}" if isinstance(amount, (int, float)) else "Not detected"

    return (
        f"{status_icon} *Payment Screenshot Analyzed*\n\n"
        f"• *Status:* {status_val}\n"
        f"• *Amount:* {amount_str}\n"
        f"• *UTR / Ref No:* `{utr}`\n"
        f"• *Date/Time:* {tx_date}\n"
        f"• *Paid To:* {recipient}\n\n"
        "Our accounts desk has received these details for final ledger confirmation."
    )
