"""Unit tests for FasterWhisperSpeechProvider — all mocked, no model load.

Covers: lazy model init + caching, the failed-init circuit breaker (no retry
storm), the transcribe happy path (Persian text through the fake model),
empty-transcript handling, decode errors → TranscribeError, and the config
surface (device/compute_type/model_dir/cpu_threads pass-through).
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.assistant.providers import TranscribeError
from app.assistant.whisper_speech import FasterWhisperSpeechProvider, _create_model


@pytest.fixture(autouse=True)
def _reset_model_cache():
    """Each test gets a clean class-level model cache."""
    FasterWhisperSpeechProvider._model = None
    FasterWhisperSpeechProvider._model_failed = False
    yield
    FasterWhisperSpeechProvider._model = None
    FasterWhisperSpeechProvider._model_failed = False


def _fake_model(text: str = "بیست میلیون تومان درآمد فروش") -> MagicMock:
    """A model mock whose transcribe returns a FRESH generator per call.

    faster-whisper returns (generator, info); a single shared iterator would
    be consumed by the first call, so use side_effect to build a new one
    every time (mirrors the real generator behavior).
    """
    model = MagicMock()
    info = MagicMock(language_probability=0.99)

    def _transcribe(*_args, **_kwargs):
        seg = MagicMock(text=f"  {text}  ")
        return iter([seg]), info

    model.transcribe.side_effect = _transcribe
    return model


def test_transcribe_success_lazy_load_and_cache() -> None:
    """The model loads on first transcribe only, then is reused."""
    model = _fake_model()
    with patch("app.assistant.whisper_speech._create_model", return_value=model) as cm:
        provider = FasterWhisperSpeechProvider(model_size="small")
        t1 = provider.transcribe(b"audio-bytes", "audio/webm")
        t2 = provider.transcribe(b"more-bytes", "audio/webm")
    assert t1.text == "بیست میلیون تومان درآمد فروش"
    assert t1.language == "fa"
    assert t2.text == t1.text
    assert cm.call_count == 1  # cached across calls
    # transcription kwargs: forced Persian + VAD for short commands
    kwargs = model.transcribe.call_args.kwargs
    assert kwargs["language"] == "fa"
    assert kwargs["vad_filter"] is True


def test_model_load_failure_raises_and_does_not_retry() -> None:
    """A failed init raises TranscribeError and later calls fail fast."""
    with patch(
        "app.assistant.whisper_speech._create_model",
        side_effect=OSError("no disk space"),
    ) as cm:
        provider = FasterWhisperSpeechProvider(model_size="small")
        with pytest.raises(TranscribeError):
            provider.transcribe(b"audio", "audio/webm")
        # second call: circuit breaker, no second load attempt
        with pytest.raises(TranscribeError):
            provider.transcribe(b"audio", "audio/webm")
    assert cm.call_count == 1


def test_transcribe_decode_error_raises() -> None:
    """A decode failure inside model.transcribe surfaces as TranscribeError."""
    model = MagicMock()
    model.transcribe.side_effect = ValueError("invalid audio")
    with patch("app.assistant.whisper_speech._create_model", return_value=model):
        provider = FasterWhisperSpeechProvider(model_size="small")
        with pytest.raises(TranscribeError):
            provider.transcribe(b"garbage", "audio/webm")


def test_transcribe_empty_transcript_raises() -> None:
    """Silence (VAD strips everything) → TranscribeError, not empty string."""
    model = MagicMock()

    def _transcribe(*_args, **_kwargs):
        return iter([]), MagicMock(language_probability=0.0)

    model.transcribe.side_effect = _transcribe
    with patch("app.assistant.whisper_speech._create_model", return_value=model):
        provider = FasterWhisperSpeechProvider(model_size="small")
        with pytest.raises(TranscribeError):
            provider.transcribe(b"silence", "audio/webm")


def test_create_model_passes_config() -> None:
    """_create_model forwards device/compute_type/download_root/cpu_threads.

    WhisperModel is patched with a plain MagicMock (not ``wraps=``): the real
    constructor downloads model weights, which no unit test should do.
    """
    # a non-/tmp path: S108 flags /tmp usage, and this is only a pass-through
    cache_dir = str(Path.home() / ".cache" / "whisper-test")
    with patch("faster_whisper.WhisperModel") as wm:
        _create_model("small", "cpu", "int8", cache_dir, 8)
        kwargs = wm.call_args.kwargs
        assert kwargs["device"] == "cpu"
        assert kwargs["compute_type"] == "int8"
        assert kwargs["download_root"] == cache_dir
        assert kwargs["cpu_threads"] == 8


def test_create_model_gpu_has_no_cpu_threads() -> None:
    """On cuda, cpu_threads is not passed (CTranslate2 would ignore it anyway)."""
    with patch("faster_whisper.WhisperModel") as wm:
        _create_model("large-v3-turbo", "cuda", "float16", None, 8)
        assert "cpu_threads" not in wm.call_args.kwargs


def test_cpu_threads_pass_through_to_factory() -> None:
    """cpu_threads reaches _create_model (WHISPER_CPU_THREADS → model init)."""
    model = _fake_model("تست")
    with patch("app.assistant.whisper_speech._create_model", return_value=model) as cm:
        provider = FasterWhisperSpeechProvider(model_size="small", cpu_threads=8)
        provider.transcribe(b"audio", "audio/webm")
    assert cm.call_args.kwargs["cpu_threads"] == 8


def test_language_can_be_disabled() -> None:
    """language='' → no language hint sent to the model (auto-detect)."""
    model = _fake_model("test")
    with patch("app.assistant.whisper_speech._create_model", return_value=model):
        provider = FasterWhisperSpeechProvider(model_size="small", language="")
        provider.transcribe(b"audio", "audio/webm")
    assert model.transcribe.call_args.kwargs["language"] is None
