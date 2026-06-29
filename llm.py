import json
import re


def call_llm(query: str) -> str:
    """Stub — replace with real LLM implementation."""
    raise NotImplementedError("call_llm not implemented")


def extract_json(text: str):
    """Parse JSON from LLM output, stripping markdown code fences if present."""
    text = text.strip()
    match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if match:
        text = match.group(1).strip()
    return json.loads(text)
