"""Groq speech-to-text provider — fast Persian transcription via Whisper.

Groq hosts OpenAI's Whisper models on LPU hardware, exposing an
OpenAI-compatible transcription endpoint at
``https://api.groq.com/openai/v1/audio/transcriptions``. It offers a permanent
free tier (no credit card) that supports Persian well, which makes it the
recommended STT provider for this assistant.

The request is a multipart/form-data POST with the audio file, the model name,
and an optional ``language=fa`` hint (improves accuracy on short Persian
utterances). The response is the standard OpenAI shape ``{"text": "..."}``.

Get a free API key at https://console.groq.com (sign in with Google/GitHub).
Set ``GROQ_API_KEY`` in ``.env`` to activate this provider; if unset, the app
falls back to ``FakeSpeechProvider`` (or ``ViraSpeechProvider`` if
``IVIRA_API_KEY`` is set).
"""

from __future__ import annotations

import logging

import requests

from app.assistant.providers import TranscribeError, Transcript

logger = logging.getLogger(__name__)

# Groq-hosted Whisper models. whisper-large-v3-turbo is the fastest and matches
# large-v3 quality on Persian; whisper-large-v3 is the fallback.
_DEFAULT_MODEL = "whisper-large-v3-turbo"
_DEFAULT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"

# browser MediaRecorder mime → file extension for the upload field name
_MIME_TO_EXT = {
    "audio/webm": "webm",
    "audio/mp4": "m4a",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/mpeg": "mp3",
    "audio/x-mpeg": "mp3",
}


def _mime_to_ext(mime: str) -> str:
    m = (mime or "").lower().split(";")[0].strip()
    return _MIME_TO_EXT.get(m, "webm")


class GroqSpeechProvider:
    """SpeechProvider backed by Groq's OpenAI-compatible Whisper endpoint."""

    def __init__(
        self,
        *,
        api_key: str,
        stt_url: str = _DEFAULT_URL,
        model: str = _DEFAULT_MODEL,
        language: str = "fa",
        timeout: float = 30.0,
    ) -> None:
        self._api_key = api_key
        self._stt_url = stt_url
        self._model = model
        self._language = language
        self._timeout = timeout

    def transcribe(self, audio: bytes, mime: str) -> Transcript:
        ext = _mime_to_ext(mime)
        files = {"file": (f"voice.{ext}", audio, mime or "audio/webm")}
        data: dict[str, str] = {
            "model": self._model,
            "response_format": "json",
        }
        if self._language:
            data["language"] = self._language
        headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {self._api_key}",
        }

        logger.info(
            "groq_stt_request url=%s model=%s bytes=%d mime=%s",
            self._stt_url,
            self._model,
            len(audio),
            mime,
        )
        try:
            resp = requests.post(
                self._stt_url,
                files=files,
                data=data,
                headers=headers,
                timeout=self._timeout,
            )
        except requests.RequestException as exc:
            logger.warning("groq_stt_network_error: %s", exc)
            raise TranscribeError("ارتباط با سرویس تبدیل صدا ناموفق بود.") from exc

        if resp.status_code >= 400:
            logger.warning("groq_stt_http_%s body=%s", resp.status_code, resp.text[:500])
            raise TranscribeError(f"سرویس تبدیل صدا خطای {resp.status_code} داد.")

        try:
            payload = resp.json()
        except ValueError:
            logger.warning("groq_stt_non_json body=%s", resp.text[:500])
            raise TranscribeError("پاسخ سرویس تبدیل صدا قابل خواندن نبود.")

        text = payload.get("text")
        if not isinstance(text, str) or not text.strip():
            logger.warning("groq_stt_empty_transcript payload=%s", str(payload)[:500])
            raise TranscribeError("متن از سرویس صدا دریافت نشد.")

        text = text.strip()
        logger.info("groq_stt_ok len=%d", len(text))
        return Transcript(text=text, language="fa")
