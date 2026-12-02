"""Convert Gemini prompt parts into OpenAI-style message content."""
import base64


def _get(value, key):
    return value.get(key) if isinstance(value, dict) else getattr(value, key, None)


def parts_to_openai(items):
    converted = []
    for item in items:
        if isinstance(item, str):
            if item:
                converted.append({"type": "text", "text": item})
            continue
        nested = _get(item, "parts")
        if nested is not None:
            converted.extend(parts_to_openai(nested))
            continue
        text = _get(item, "text")
        if isinstance(text, str) and text:
            converted.append({"type": "text", "text": text})
            continue
        inline = _get(item, "inline_data")
        mime = _get(inline, "mime_type")
        data = _get(inline, "data")
        if isinstance(mime, str) and mime.startswith("image/") and data:
            encoded = base64.b64encode(data).decode("ascii") if isinstance(data, bytes) else data
            converted.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}})
            continue
        raise ValueError("Provider could not convert an unsupported prompt part.")
    return converted
