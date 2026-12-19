"""Local speech-to-text with faster-whisper (no internet, no cloud, no keys).

Runs OpenAI's Whisper models locally via the CTranslate2 re-implementation
(``faster-whisper``): ~4x faster than openai-whisper on CPU with the same
accuracy, works offline, and is immune to geo-blocking. Persian (``fa``) is
well supported by the ``small``/``medium``/``large-v3`` models.

The model is loaded once at startup (thread-safe via a lock — model load is
not thread-safe in faster-whisper) and reused for every request. Audio bytes
from the browser (MediaRecorder: webm/opus, mp4/aac, ogg/opus, wav) are
decoded by faster-whisper's bundled PyAV decoder, so no ffmpeg install is
needed on the host.

Enable with ``WHISPER_MODEL=small`` (or another size) in ``.env``. If unset,
the app falls back to ``FakeSpeechProvider`` (CI/dev). First use downloads
the model from Hugging Face (~460MB for small); set ``WHISPER_MODEL_DIR`` to
keep it in a project-local folder. After the first download it is fully
offline.
"""

from __future__ import annotations

import io
import logging
import threading
from typing import Any

from app.assistant.providers import TranscribeError, Transcript

logger = logging.getLogger(__name__)

# Whisper model sizes: tiny/base/small/medium/large-v3-turbo.
# Persian accuracy on real speech (measured on the public YouTube-Persian ASR
# set, scripts/check_whisper_persian.py): small ≈ 40-60%, medium ≈ 55-80%,
# large-v3-turbo ≈ 70-90% word overlap — and it transcribes a ~10s clip in
# ~6.5s on one CPU core with int8. large-v3-turbo is the default because the
# accuracy gap on Persian is large; use "small" (~460MB, ~3x faster) on weak
# CPUs or when startup RAM matters.
_DEFAULT_MODEL = "large-v3-turbo"

_LOAD_LOCK = threading.Lock()


def _create_model(
    model_size: str,
    device: str,
    compute_type: str,
    model_dir: str | None,
    cpu_threads: int = 4,
) -> Any:
    """Import faster_whisper lazily and build the model (raises on failure).

    Importing at module level would make faster-whisper a hard dependency of
    every process that touches this module (including CI), so it stays lazy.
    """
    from faster_whisper import WhisperModel  # lazy: heavy import

    kwargs: dict[str, Any] = {
        "device": device,
        "compute_type": compute_type,
    }
    if device == "cpu":
        # CTranslate2 defaults to 4 CPU threads; using all physical cores is
        # worth up to ~2x decode speed on modern CPUs at identical accuracy.
        kwargs["cpu_threads"] = cpu_threads
    if model_dir:
        kwargs["download_root"] = model_dir
    return WhisperModel(model_size, **kwargs)


class FasterWhisperSpeechProvider:
    """SpeechProvider backed by a local faster-whisper model.

    The heavy WhisperModel object is created lazily on first use (importing
    faster_whisper + loading weights takes seconds) and cached on the
    instance. A class-level lock guards the lazy init because faster-whisper
    model loading is not thread-safe and uvicorn may serve concurrent
    requests in one process.
    """

    _model: Any = None  # cached WhisperModel (untyped: lazy import)
    _model_failed: bool = False  # remember init failure → 503, not a crash loop

    def __init__(
        self,
        *,
        model_size: str = _DEFAULT_MODEL,
        device: str = "cpu",
        compute_type: str = "int8",
        model_dir: str | None = None,
        cpu_threads: int = 4,
        language: str = "fa",
    ) -> None:
        self._model_size = model_size
        self._device = device
        self._compute_type = compute_type
        self._model_dir = model_dir
        self._cpu_threads = cpu_threads
        self._language = language or None

    # -- model lifecycle ----------------------------------------------------

    def _get_model(self) -> Any:
        if self._model is not None:
            return self._model
        if FasterWhisperSpeechProvider._model_failed:
            # Already failed once in this process: raise the same error
            # instead of re-attempting a multi-second model load per request.
            raise TranscribeError("مدل تبدیل صدا در این سرور در دسترس نیست.")
        with _LOAD_LOCK:
            if self._model is None:
                logger.info(
                    "whisper_load_start model=%s device=%s compute=%s",
                    self._model_size,
                    self._device,
                    self._compute_type,
                )
                try:
                    FasterWhisperSpeechProvider._model = _create_model(
                        self._model_size,
                        self._device,
                        self._compute_type,
                        self._model_dir,
                        cpu_threads=self._cpu_threads,
                    )
                except Exception as exc:
                    FasterWhisperSpeechProvider._model_failed = True
                    logger.warning("whisper_load_failed: %s", exc)
                    raise TranscribeError(
                        "مدل تبدیل صدا بارگذاری نشد (بار اول نیاز به اینترنت دارد)."
                    ) from exc
                logger.info("whisper_load_ok model=%s", self._model_size)
        return FasterWhisperSpeechProvider._model

    # -- SpeechProvider -----------------------------------------------------

    def transcribe(self, audio: bytes, mime: str) -> Transcript:
        model = self._get_model()
        try:
            segments, info = model.transcribe(
                io.BytesIO(audio),
                language=self._language,
                beam_size=1,  # short commands: greedy is fast and enough
                vad_filter=True,  # trims leading/trailing silence
                vad_parameters={"min_silence_duration_ms": 300},
            )
            # faster-whisper returns a generator; consume it now so decode
            # errors surface inside this try-block.
            text = "".join(seg.text for seg in segments).strip()
        except Exception as exc:
            logger.warning(
                "whisper_transcribe_failed bytes=%d mime=%s: %s",
                len(audio),
                mime,
                exc,
            )
            raise TranscribeError("تبدیل صدا ناموفق بود.") from exc

        logger.info(
            "whisper_transcribe_ok bytes=%d mime=%s lang_prob=%.2f len=%d",
            len(audio),
            mime,
            getattr(info, "language_probability", 0.0) or 0.0,
            len(text),
        )
        if not text:
            raise TranscribeError("صدایی برای تبدیل شنیده نشد.")
        return Transcript(text=text, language=self._language or "fa")
