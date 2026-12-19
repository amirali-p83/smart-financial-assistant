"""The AI assistant module (docs/07).

The LLM is a *suggester*: it turns Persian text into a structured suggestion,
and the backend resolves every field deterministically (amount, date, names)
before showing a preview. No write ever happens without an explicit user
confirm, and previews expire after 10 minutes.
"""

from app.assistant.external_llm import ExternalLLMProvider
from app.assistant.groq_speech import GroqSpeechProvider
from app.assistant.providers import (
    Answer,
    FakeLLMProvider,
    FakeSpeechProvider,
    LLMProvider,
    ParseContext,
    ParsedCommand,
    SpeechProvider,
    TranscribeError,
    Transcript,
)
from app.assistant.vira_speech import ViraSpeechProvider
from app.assistant.whisper_speech import FasterWhisperSpeechProvider

__all__ = [
    "Answer",
    "ExternalLLMProvider",
    "FakeLLMProvider",
    "FakeSpeechProvider",
    "FasterWhisperSpeechProvider",
    "GroqSpeechProvider",
    "LLMProvider",
    "ParseContext",
    "ParsedCommand",
    "SpeechProvider",
    "TranscribeError",
    "Transcript",
    "ViraSpeechProvider",
]
