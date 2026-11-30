"""Local configuration for the Studio's AI Assistant.

The assistant can talk to several providers; pick one with ``AI_PROVIDER``.
Gemini uses Google's native REST API; everything else uses the OpenAI-compatible
``/chat/completions`` shape (Mistral, Groq, OpenRouter, Cerebras, a local
Ollama/LM Studio server, ...). Each variable can also be set as an environment
variable (the environment wins when present).

    AI_PROVIDER        "mistral" (current default) | "gemini" | "groq" |
                       "openrouter" | "cerebras" | "openai_compatible" | "local"
    AI_API_KEY         key for the OpenAI-compatible providers (falls back to
                       MISTRAL_API_KEY); ignored by Gemini
    AI_MODEL           model id/slug; a sensible default is used per provider
    AI_BASE_URL        full /chat/completions URL; defaults per provider

    GEMINI_API_KEY     your Google Gemini API key
    GEMINI_MODEL       (optional) default "gemini-3.6-flash"
    MISTRAL_API_KEY    your Mistral API key

The variables are read by gemini_ai.py.
"""

import os

AI_PROVIDER = os.environ.get("AI_PROVIDER", "mistral").strip().lower()

# ── Google Gemini (native REST) ───────────────────────────────────────────────
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.6-flash")

# ── OpenAI-compatible providers (Mistral, Groq, OpenRouter, local, ...) ───────
AI_API_KEY  = os.environ.get("AI_API_KEY", "").strip()
AI_MODEL    = os.environ.get("AI_MODEL", "").strip()
AI_BASE_URL = os.environ.get("AI_BASE_URL", "").strip()

MISTRAL_API_KEY = os.environ.get("MISTRAL_API_KEY",
                                 "").strip()
