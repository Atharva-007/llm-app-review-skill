import base64
import json

import anthropic

from app.pricing import price_for_defects
from app.storage import save_marks

client = anthropic.Anthropic(timeout=60, max_retries=2)
MODEL = "claude-sonnet-4-5-20250929"
PROMPT = (
    "Count the knots and cracks in this wooden slab photo. "
    'Return JSON {"knots": int, "cracks": int, "boxes": [[x, y, w, h], ...]}.'
)


def analyse_slab(photo_bytes: bytes, customer_id: str) -> dict:
    # photo straight from the customer's phone upload
    img = base64.b64encode(photo_bytes).decode()
    resp = client.messages.create(
        model=MODEL,
        max_tokens=800,
        temperature=0,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": img}},
            {"type": "text", "text": PROMPT},
        ]}],
    )
    result = json.loads(resp.content[0].text)
    quote = price_for_defects(result["knots"], result["cracks"])  # repair price shown to the customer
    save_marks(customer_id, result["boxes"])                     # drawn on the photo in the UI
    return {"quote": quote, "boxes": result["boxes"]}
