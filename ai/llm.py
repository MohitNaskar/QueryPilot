"""The Gemini model cascade.

The models are tried in this order. Each one is created with max_retries=0 on purpose: when a model is
rate limited, out of quota or unavailable, retrying the same model would only add waiting time, so the
call moves straight to the next model in the list. The order and the list are fixed.
"""

from __future__ import annotations

from langchain_core.runnables import Runnable
from langchain_google_genai import ChatGoogleGenerativeAI

FREE_MODEL_NAMES = [
    "gemini-4-hydrogen",     # Gemini 4, 5 RPM / 20 RPD
    "gemini-helium",         # Gemini 4 Helium, 5 RPM / 20 RPD
    "gemini-3.8-flash",      # 5 RPM / 20 RPD
    "gemini-3.6-flash",      # 5 RPM / 20 RPD
    "gemini-3.5-flash-lite", # 15 RPM / 500 RPD
    "gemini-3.1-flash-lite", # 15 RPM / 500 RPD
    "gemini-3-flash",        # 5 RPM / 20 RPD
    "gemini-2.5-flash-lite", # 10 RPM / 20 RPD
]


def build_llm(api_key: str) -> Runnable:
    """Build the cascade once and reuse it. Raises RuntimeError if there is no API key."""
    if not api_key:
        raise RuntimeError("GOOGLE_API_KEY is not set.")
    models = [
        ChatGoogleGenerativeAI(
            model=name,
            google_api_key=api_key,
            max_retries=0,
            timeout=30,
        )
        for name in FREE_MODEL_NAMES
    ]
    primary = models[0]
    # Any exception (rate limit, quota, model unavailable, timeout) moves on to the next model.
    return primary.with_fallbacks(models[1:], exceptions_to_handle=(Exception,))
