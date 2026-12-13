import os
import re
import io
import base64
from PIL import Image
from groq import Groq, APIStatusError
from dotenv import load_dotenv

load_dotenv()

groq_client = Groq(api_key=os.getenv("GROQ_API_KEY"))

# Preferred vision models, in order of preference.
# The first one your API key actually has access to will be used.
VISION_MODEL_CANDIDATES = [
    "qwen/qwen3.8-27b",
    "qwen/qwen3.6-27b",
    "meta-llama/llama-4-scout-17b-16e-instruct",
    "meta-llama/llama-4-maverick-17b-128e-instruct",
]

MAX_DIMENSION = 1024

_resolved_model = None  # cached after first successful lookup


def get_available_vision_model():
    """Ask Groq which models this API key can actually access, and return
    the first one from our candidate list that's available. Falls back to
    the first candidate if the list call itself fails (network issue etc.),
    so we still attempt a request and get a clear error rather than silently
    doing nothing."""
    global _resolved_model
    if _resolved_model:
        return _resolved_model

    try:
        available_ids = {m.id for m in groq_client.models.list().data}
    except Exception:
        # Can't check — just try the first candidate and let the real
        # request surface whatever the actual problem is.
        _resolved_model = VISION_MODEL_CANDIDATES[0]
        return _resolved_model

    for candidate in VISION_MODEL_CANDIDATES:
        if candidate in available_ids:
            _resolved_model = candidate
            return _resolved_model

    # None of our candidates are available on this key.
    raise RuntimeError(
        "No known vision-capable model is available on this Groq API key. "
        f"Checked: {VISION_MODEL_CANDIDATES}. "
        f"Models this key can access: {sorted(available_ids)}"
    )


def normalize_image(path):
    """Resize and flatten the image to plain RGB JPEG bytes.
    This avoids alpha-channel/metadata quirks that can confuse the vision model."""
    img = Image.open(path)
    img = img.convert("RGB")

    if max(img.size) > MAX_DIMENSION:
        img.thumbnail((MAX_DIMENSION, MAX_DIMENSION))

    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def strip_thinking(text):
    """Remove <think>...</think> reasoning blocks. Handles both closed and
    unclosed tags (in case the model runs out of tokens mid-reasoning)."""
    if "<think>" in text:
        if "</think>" in text:
            text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
        else:
            return "I started analyzing the image but didn't finish forming an answer — try asking again."
    return text.strip()


def analyze_image(question, image_path):
    """Send an image + question to a vision-capable LLM and return the answer."""
    try:
        model = get_available_vision_model()
    except RuntimeError as e:
        return None, str(e)

    try:
        image_bytes = normalize_image(image_path)
        b64_image = base64.b64encode(image_bytes).decode("utf-8")

        response = groq_client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": question},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{b64_image}"}
                        }
                    ]
                }
            ],
            temperature=0.2,
            max_completion_tokens=2048
        )
        raw_answer = response.choices[0].message.content
        clean_answer = strip_thinking(raw_answer)
        return clean_answer, None

    except APIStatusError as e:
        # Auth / access / model-not-found type errors land here with a real
        # status code, instead of getting lumped into a generic message.
        return None, f"Vision API error ({e.status_code}) using model '{model}': {e.message}"
    except FileNotFoundError:
        return None, f"Image file not found: {image_path}"
    except Exception as e:
        return None, f"Could not analyze the image: {e}"


if __name__ == "__main__":
    # Quick standalone test — run `python vision.py path/to/image.png "your question"`
    import sys
    if len(sys.argv) < 3:
        print("Usage: python vision.py <image_path> <question>")
    else:
        answer, error = analyze_image(sys.argv[2], sys.argv[1])
        print("MODEL USED:", _resolved_model)
        print("ANSWER:", answer or error)