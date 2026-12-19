"""Unit tests for GroqSpeechProvider — Groq's OpenAI-compatible Whisper STT.

requests.post is mocked so no network call is made. Covers the happy path,
the OpenAI request shape (model/language/Bearer auth/multipart file), HTTP
errors, empty transcripts, network failures, and a custom model override.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from app.assistant.groq_speech import GroqSpeechProvider
from app.assistant.providers import TranscribeError


def _provider(**overrides) -> GroqSpeechProvider:
    defaults = {"api_key": "gsk-test-key-abc"}
    defaults.update(overrides)
    return GroqSpeechProvider(**defaults)


def test_transcribe_success_returns_persian_text() -> None:
    """A 200 with {"text": "..."} returns the transcript."""
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"text": "بیست میلیون تومان درآمد فروش از حساب صندوق"}
    resp.text = '{"text": "..."}'
    with patch("app.assistant.groq_speech.requests.post", return_value=resp) as mock_post:
        provider = _provider()
        t = provider.transcribe(b"audio-bytes", "audio/webm")
    assert t.text == "بیست میلیون تومان درآمد فروش از حساب صندوق"
    assert t.language == "fa"
    # OpenAI-compatible request shape
    _, kwargs = mock_post.call_args
    assert "files" in kwargs and "file" in kwargs["files"]
    assert kwargs["data"]["model"] == "whisper-large-v3-turbo"
    assert kwargs["data"]["language"] == "fa"
    assert kwargs["data"]["response_format"] == "json"
    # Bearer auth
    assert kwargs["headers"]["Authorization"] == "Bearer gsk-test-key-abc"


def test_transcribe_strips_whitespace() -> None:
    """Leading/trailing whitespace from the model is stripped."""
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"text": "  هزینه برق سیصد هزار تومان  \n"}
    resp.text = '{"text": "..."}'
    with patch("app.assistant.groq_speech.requests.post", return_value=resp):
        provider = _provider()
        t = provider.transcribe(b"audio", "audio/webm")
    assert t.text == "هزینه برق سیصد هزار تومان"


def test_transcribe_http_error_raises() -> None:
    """A 4xx/5xx from Groq raises TranscribeError (→ 503 in the service layer)."""
    resp = MagicMock(status_code=401)
    resp.text = '{"error": {"message": "invalid api key"}}'
    with patch("app.assistant.groq_speech.requests.post", return_value=resp):
        provider = _provider()
        with pytest.raises(TranscribeError):
            provider.transcribe(b"audio", "audio/webm")


def test_transcribe_empty_transcript_raises() -> None:
    """A 200 with empty text raises TranscribeError."""
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"text": ""}
    resp.text = '{"text": ""}'
    with patch("app.assistant.groq_speech.requests.post", return_value=resp):
        provider = _provider()
        with pytest.raises(TranscribeError):
            provider.transcribe(b"audio", "audio/webm")


def test_transcribe_missing_text_field_raises() -> None:
    """A 200 without a 'text' field raises TranscribeError."""
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"unexpected": "shape"}
    resp.text = '{"unexpected": "shape"}'
    with patch("app.assistant.groq_speech.requests.post", return_value=resp):
        provider = _provider()
        with pytest.raises(TranscribeError):
            provider.transcribe(b"audio", "audio/webm")


def test_transcribe_network_error_raises() -> None:
    """A connection failure raises TranscribeError."""
    with patch(
        "app.assistant.groq_speech.requests.post",
        side_effect=requests.ConnectionError("timeout"),
    ):
        provider = _provider()
        with pytest.raises(TranscribeError):
            provider.transcribe(b"audio", "audio/webm")


def test_transcribe_non_json_response_raises() -> None:
    """A non-JSON body raises TranscribeError."""
    resp = MagicMock(status_code=200)
    resp.json.side_effect = ValueError("not json")
    resp.text = "<html>error</html>"
    with patch("app.assistant.groq_speech.requests.post", return_value=resp):
        provider = _provider()
        with pytest.raises(TranscribeError):
            provider.transcribe(b"audio", "audio/webm")


def test_custom_model_override() -> None:
    """A custom model (e.g. whisper-large-v3) is sent in the request."""
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"text": "مانده حساب پنجاه میلیون است"}
    resp.text = '{"text": "..."}'
    with patch("app.assistant.groq_speech.requests.post", return_value=resp) as mock_post:
        provider = _provider(model="whisper-large-v3")
        t = provider.transcribe(b"audio", "audio/mp4")
    assert t.text == "مانده حساب پنجاه میلیون است"
    _, kwargs = mock_post.call_args
    assert kwargs["data"]["model"] == "whisper-large-v3"
    # mp4 mime → m4a extension in the uploaded filename
    fname = kwargs["files"]["file"][0]
    assert fname.endswith(".m4a")


def test_language_disabled_when_empty() -> None:
    """An empty language string omits the language hint from the request."""
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"text": "test"}
    resp.text = '{"text": "test"}'
    with patch("app.assistant.groq_speech.requests.post", return_value=resp) as mock_post:
        provider = _provider(language="")
        provider.transcribe(b"audio", "audio/webm")
    _, kwargs = mock_post.call_args
    assert "language" not in kwargs["data"]
