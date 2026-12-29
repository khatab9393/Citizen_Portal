"""Local AI through Ollama. Models are configurable with environment variables."""
import base64
import json
import os
import re

import httpx

from .services import SERVICES

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
VL_MODEL = os.environ.get("VL_MODEL", "qwen2.5vl:3b")
TEXT_MODEL = os.environ.get("TEXT_MODEL", "qwen2.5:3b")


class AIError(Exception):
    pass


def _chat(model, messages, fmt=None, timeout=300):
    payload = {"model": model, "messages": messages, "stream": False, "options": {"temperature": 0.1}}
    if fmt:
        payload["format"] = fmt
    try:
        r = httpx.post(f"{OLLAMA_URL}/api/chat", json=payload, timeout=timeout)
    except httpx.ConnectError:
        raise AIError("Could not reach Ollama. Make sure it is running (ollama serve).")
    except httpx.TimeoutException:
        raise AIError("The model took too long to answer. Try a smaller model.")
    if r.status_code != 200:
        raise AIError(f"Model error ({model}): {r.text[:200]}")
    return r.json()["message"]["content"]


def _parse_json(text):
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                pass
    raise AIError("The model could not read that clearly. Try again.")


def _date_or_none(v):
    if not v:
        return None
    m = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(v))
    if not m:
        return None
    y, mo, d = map(int, m.groups())
    if not (1900 <= y <= 2200 and 1 <= mo <= 12 and 1 <= d <= 31):
        return None
    return f"{y:04d}-{mo:02d}-{d:02d}"


EXTRACT_PROMPT = (
    "Read this identity document image and reply with JSON only, using exactly these keys: "
    '{"document_type": "national_id | passport | birth_certificate | driver_license", '
    '"full_name": string or null, "document_number": string or null, '
    '"issue_date": "YYYY-MM-DD" or null, "expiry_date": "YYYY-MM-DD" or null}. '
    "Use null for anything you cannot read. Do not guess."
)


def extract_document(image_bytes):
    b64 = base64.b64encode(image_bytes).decode()
    out = _chat(VL_MODEL, [{"role": "user", "content": EXTRACT_PROMPT, "images": [b64]}], fmt="json")
    data = _parse_json(out)
    dtype = str(data.get("document_type") or "").strip().lower()
    if dtype not in ("national_id", "passport", "birth_certificate", "driver_license"):
        dtype = None
    return dict(document_type=dtype, full_name=data.get("full_name"),
                document_number=data.get("document_number"),
                issue_date=_date_or_none(data.get("issue_date")),
                expiry_date=_date_or_none(data.get("expiry_date")))


def retrieve(question, k=3):
    """Tiny keyword retrieval over the service guides (RAG without a vector DB)."""
    words = set(re.findall(r"[a-z']+", question.lower()))
    scored = sorted(((sum(kw in words for kw in s["keywords"]), key) for key, s in SERVICES.items()), reverse=True)
    top = [key for score, key in scored[:k] if score > 0] or list(SERVICES)[:k]
    return [(SERVICES[key]["name"], SERVICES[key]["needs"]) for key in top]


SYSTEM = (
    "You are the assistant of a citizen services app for documents (national ID, passport, birth certificate, "
    "driver's license). Answer in English, briefly and clearly. Use only the information given below. "
    "If you do not know, say so and suggest visiting the relevant office. Never invent fees or laws. "
    "Do not calculate expiry dates yourself; use the document status given below."
)


def chat(message, history, wallet_text):
    guides = "\n".join(f"* {title}: {needs}" for title, needs in retrieve(message))
    system = f"{SYSTEM}\n\nThe user's documents:\n{wallet_text}\n\nService guides:\n{guides}"
    msgs = [{"role": "system", "content": system}]
    for h in (history or [])[-6:]:
        if h.get("role") in ("user", "assistant") and isinstance(h.get("content"), str):
            msgs.append({"role": h["role"], "content": h["content"][:1000]})
    msgs.append({"role": "user", "content": message[:1000]})
    return _chat(TEXT_MODEL, msgs).strip()
