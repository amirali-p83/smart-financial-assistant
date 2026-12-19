"""Vira (ivira.ai) speech-to-text provider — Persian STT via the آوانگار API.

Rewritten in v0.7.2 to match the real آوانگار API (documented on
api.ivira.ai/partai/avanegar, geo-restricted to Iranian IPs):

  POST https://partai.gw.isahab.ir/avanegar/v2/avanegar/request
      multipart/form-data
      gateway-token: <token>       (raw token; no Bearer scheme)
      audio=@voice.webm            (multipart field name: ``audio``)
      model=default srt=false inverseNormalizer=false timestamp=false
      spokenPunctuation=false punctuation=false numSpeakers=0 diarize=false
  → 200 {"result": "..."}         (the transcript may already be here)
  → 200 {"id": "..."}             (…or only a job id: then poll
                                    GET <IVIRA_STT_URL>/{id} with the same
                                    token until the text field appears)

The old defaults (``/partai/avanegar/short`` + ``Authorization: Bearer`` +
``file`` field) never existed on the server: that URL answers with the site's
HTML page, which the app surfaced as «پاسخ سرویس تبدیل صدا قابل خواندن نبود».

The real gateway (partai.gw.isahab.ir) wraps every body in an envelope:
``{"data": {"status": ..., "message": ..., "data": {...}}}`` — so text and
job id are located ANYWHERE in the tree (depth-first, up to depth 4). If no
known text key matches, the longest Persian string under a non-metadata key
wins (gateway status messages are excluded explicitly). If still nothing,
the raised error carries the raw payload so the shape can be mapped via
IVIRA_RESPONSE_FIELD without another blind round-trip.
Every part is configurable without touching code:

  IVIRA_STT_URL         — the POST endpoint from the docs page (required).
  IVIRA_AUTH_HEADER     — default "gateway-token".
  IVIRA_AUTH_SCHEME     — "" (raw token) by default; "Bearer" adds the scheme.
  IVIRA_FILE_FIELD      — multipart field carrying the audio ("audio").
  IVIRA_RESPONSE_FIELD  — JSON key holding the text ("result"; "text" and
                           "transcript" are built-in fallbacks, also one
                           level deep, e.g. {"data": {"text": ...}}).
  IVIRA_MAX_POLLS / IVIRA_POLL_INTERVAL — polling budget for the async shape.
"""

from __future__ import annotations

import logging
import time
from typing import Any, ClassVar

import requests

from app.assistant.providers import TranscribeError, Transcript

logger = logging.getLogger(__name__)


# browser MediaRecorder mime → file extension for the upload field name
_MIME_TO_EXT = {
    "audio/webm": "webm",
    "audio/mp4": "m4a",
    "audio/ogg": "ogg",
    "audio/wav": "wav",
    "audio/mpeg": "mp3",
    "audio/x-mpeg": "mp3",
}


def _describe_network_error(exc: requests.RequestException) -> str:
    """A short Persian cause for the generic «ارتباط ناموفق بود» message, so
    the user can tell a timeout from a blocked proxy from a DNS failure
    without reading server logs."""
    from requests import exceptions as rex

    if isinstance(exc, rex.Timeout):
        return "زمان انتظار برای پاسخ سرور به پایان رسید"
    if isinstance(exc, rex.ProxyError):
        return "پروکسی/فیلترشکن اجازه‌ی اتصال نداد"
    if isinstance(exc, rex.SSLError):
        return "اتصال امن (SSL) برقرار نشد"
    if isinstance(exc, rex.ConnectionError):
        # DNS failure nested inside ConnectionError (requests ≥2.x)
        if "NameResolutionError" in str(exc) or "getaddrinfo" in str(exc) or "name or service" in str(exc):
            return "آدرس سرور در اینترنت حل نشد (DNS)"
        if "Connection refused" in str(exc):
            return "سرور اتصال را رد کرد"
        return "اتصال به سرور برقرار نشد"
    return "خطای شبکه"


def _mime_to_ext(mime: str) -> str:
    m = (mime or "").lower().split(";")[0].strip()
    return _MIME_TO_EXT.get(m, "webm")


def _dig(data: Any, key: str, max_depth: int = 4) -> Any:
    """Depth-first lookup of ``key`` anywhere in a nested payload. The isahab
    gateway wraps its bodies as {"data": {"data": {...}}} — one level of
    nesting is not enough."""
    if max_depth < 0 or not isinstance(data, dict):
        return None
    if key in data and data[key] is not None:
        return data[key]
    for v in data.values():
        found = _dig(v, key, max_depth - 1)
        if found is not None:
            return found
    return None


# Gateway metadata keys — never the transcript itself. The isahab envelope
# carries a Persian status *message* ("پردازش موفق بود...") that must not be
# mistaken for the recognized speech.
_META_KEYS = frozenset({
    "status", "message", "msg", "id", "traceId", "requestTime",
    "responseAt", "aiResponseTime", "estimationTime",
})


def _looks_like_speech(val: Any) -> bool:
    """A Persian string long enough to be a transcript (trace ids and
    timestamps are ASCII, so the character range alone filters them)."""
    return (
        isinstance(val, str)
        and len(val.strip()) >= 3
        and any(0x0600 <= ord(ch) <= 0x06FF for ch in val)
    )


def _extract_text(data: Any, preferred_field: str) -> str:
    """1) the preferred field and common alternatives, anywhere in the tree;
    2) fallback: the longest Persian string under a non-metadata key — the
    transcript may live under a gateway-specific key we have never seen."""
    seen: set[str] = set()
    for key in (preferred_field, "result", "text", "transcript", "transcription", "output", "value", "content"):
        if key in seen:
            continue
        seen.add(key)
        val = _dig(data, key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    best = ""

    def _walk(node: Any, key: str | None = None) -> None:
        nonlocal best
        if isinstance(node, dict):
            for k, v in node.items():
                _walk(v, k)
        elif key not in _META_KEYS and _looks_like_speech(node) and len(node.strip()) > len(best):
            best = node.strip()

    _walk(data)
    return best


def _extract_id(payload: Any) -> str:
    """Job id from a POST that returns only an id — the polling key.

    Common gateway shapes are tried: ``id`` / ``jobId`` / ``taskId`` and the
    Iranian-gateway style ``trackingCode`` (sometimes under ``data``)."""
    for key in ("id", "jobId", "job_id", "taskId", "task_id", "trackingCode", "tracking_code"):
        val = _dig(payload, key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return str(val)
    return ""


class ViraSpeechProvider:
    """SpeechProvider backed by the ivira.ai آوانگار STT API."""

    def __init__(
        self,
        *,
        api_key: str,
        stt_url: str,
        auth_header: str = "gateway-token",
        auth_scheme: str = "",
        file_field: str = "audio",
        response_field: str = "result",
        max_polls: int = 20,
        poll_interval: float = 1.5,
        timeout: float = 30.0,
        max_audio_bytes: int = 25 * 1024 * 1024,
    ) -> None:
        self._api_key = api_key
        self._stt_url = stt_url
        self._auth_header = auth_header
        self._auth_scheme = auth_scheme
        self._file_field = file_field
        self._response_field = response_field
        self._max_polls = max(1, max_polls)
        self._poll_interval = max(0.2, poll_interval)
        self._timeout = timeout
        self._max_audio_bytes = max_audio_bytes

    # ------------------------------------------------------------------ helpers
    def _headers(self) -> dict[str, str]:
        cred = f"{self._auth_scheme} {self._api_key}" if self._auth_scheme else self._api_key
        return {"Accept": "application/json", self._auth_header: cred}

    def _job_url(self, job_id: str) -> str:
        return f"{self._stt_url.rstrip('/')}/{job_id}"

    # Known gateway `meta.code` values → short Persian cause. The gateway
    # envelope is {"data": {"message": {"fa": …, "en": …}}, "meta": {"code": …}}
    # and its 400s (bad/oversized audio, wrong field, bad param value) carry a
    # specific code the user can act on — surface it instead of a bare "400".
    _GATEWAY_CODES: ClassVar[dict[str, str]] = {
        "tokenNotProvided": "توکن gateway ارسال نشده است (IVIRA_AUTH_HEADER را بررسی کنید).",
        "invalidToken": "توکن gateway معتبر نیست — از پنل بازارچه توکن جدید بگیرید.",
        "fileNotProvided": "فایل صوتی به درگاه نرسید — نام فیلد (IVIRA_FILE_FIELD) یا خود فایل مشکل دارد.",
        "fileTooLarge": "حجم فایل صوتی بیش از حد مجاز درگاه است — ویس کوتاه‌تر بفرستید.",
        "invalidFileFormat": "فرمت فایل صوتی پشتیبانی نمی‌شود (webm/mp4/wav/ogg/mp3).",
        "invalidParameterValue": "یکی از مقادیر پارامترها (model, srt, …) برای درگاه نامعتبر است.",
        "requestEntityTooLarge": "حجم درخواست بیش از حد مجاز درگاه است.",
        "quotaExceeded": "سهمیه/اعتبار توکن به پایان رسیده است.",
    }

    def _decode_json(self, resp: requests.Response, stage: str) -> dict[str, Any]:
        if resp.status_code >= 400:
            body = resp.text[:500]
            logger.warning("ivira_stt_http_%s stage=%s body=%s", resp.status_code, stage, body)
            raise TranscribeError(self._http_error_message(resp))
        try:
            return resp.json()
        except ValueError:
            # An HTML page with HTTP 200 (e.g. a wrong URL hitting the site
            # frontend) — exactly the v0.7.1 "قابل خواندن نبود" failure.
            logger.warning("ivira_stt_non_json stage=%s body=%s", stage, resp.text[:500])
            raise TranscribeError("پاسخ سرویس تبدیل صدا قابل خواندن نبود.") from None

    def _http_error_message(self, resp: requests.Response) -> str:
        """A 4xx/5xx from the gateway: pull its Persian message (the isahab
        envelope puts it at data.message.fa, sometimes plain data.message) and
        the meta code, so the user sees WHY it failed, not just the number."""
        try:
            payload = resp.json()
        except ValueError:
            return f"سرویس تبدیل صدا خطای {resp.status_code} داد."
        fa_msg = _dig(payload, "fa")
        en_msg = _dig(payload, "en")
        meta_code = _dig(payload, "code")
        known = self._GATEWAY_CODES.get(meta_code or "", "")
        # meta.code of the envelope, not the gateway status message
        detail = known or (fa_msg if isinstance(fa_msg, str) and fa_msg.strip() else "")
        if not detail and isinstance(en_msg, str) and en_msg.strip():
            detail = en_msg
        if detail:
            return f"سرویس تبدیل صدا خطای {resp.status_code} داد: {detail}"
        return f"سرویس تبدیل صدا خطای {resp.status_code} داد. پاسخ درگاه: {str(payload)[:300]}"

    # ------------------------------------------------------------------ public
    def transcribe(self, audio: bytes, mime: str) -> Transcript:
        # v0.7.2.4: fail fast with a clear Persian reason on the audio we can
        # check ourselves — these all surface as gateway HTTP 400s otherwise.
        if not audio:
            raise TranscribeError("فایل صوتی خالی است — دوباره ضبط کنید.")
        if len(audio) > self._max_audio_bytes:
            raise TranscribeError(
                f"حجم ویس بیشتر از {self._max_audio_bytes // (1024 * 1024)} مگابایت است؛"
                " ویس کوتاه‌تر بفرستید."
            )

        ext = _mime_to_ext(mime)
        files = {self._file_field: (f"voice.{ext}", audio, mime or "audio/webm")}
        # Exactly the fields of the documented curl (POST to
        # partai.gw.isahab.ir/avanegar/v2/avanegar/request), with the
        # documented defaults — the gateway may expect all of them explicitly.
        data = {
            "model": "default",
            "srt": "false",
            "inverseNormalizer": "false",
            "timestamp": "false",
            "spokenPunctuation": "false",
            "punctuation": "false",
            "numSpeakers": "0",
            "diarize": "false",
        }
        started = time.perf_counter()

        logger.info(
            "ivira_stt_request url=%s bytes=%d mime=%s",
            self._stt_url,
            len(audio),
            mime,
        )
        try:
            resp = requests.post(
                self._stt_url, files=files, data=data, headers=self._headers(), timeout=self._timeout
            )
        except requests.RequestException as exc:
            logger.warning("ivira_stt_network_error: %s", exc)
            raise TranscribeError(
                f"ارتباط با سرویس تبدیل صدا ناموفق بود — {_describe_network_error(exc)}."
            ) from exc

        payload = self._decode_json(resp, stage="post")

        text = _extract_text(payload, self._response_field)
        if text:
            logger.info(
                "ivira_stt_ok len=%d stage=post ms=%d", len(text), int((time.perf_counter() - started) * 1000)
            )
            return Transcript(text=text, language="fa")

        # Async shape: the POST returned only a job id → poll GET {url}/{id}.
        job_id = _extract_id(payload)
        if not job_id:
            # Surface the raw payload so the user can see which key holds the
            # text (or the id) — then map it via IVIRA_RESPONSE_FIELD / code.
            snippet = str(payload)[:1500]
            logger.warning("ivira_stt_no_text_no_id payload=%s", str(payload)[:500])
            raise TranscribeError(
                "سرویس صدا جوابی داد که اپ نمی‌شناسد. پاسخ واقعی برای پشتیبانی: " + snippet
            )

        for attempt in range(1, self._max_polls + 1):
            try:
                poll = requests.get(self._job_url(job_id), headers=self._headers(), timeout=self._timeout)
            except requests.RequestException as exc:
                logger.warning("ivira_poll_network_error attempt=%d: %s", attempt, exc)
                raise TranscribeError(
                    f"ارتباط با سرویس تبدیل صدا ناموفق بود — {_describe_network_error(exc)}."
                ) from exc
            poll_payload = self._decode_json(poll, stage=f"poll{attempt}")
            text = _extract_text(poll_payload, self._response_field)
            if text:
                logger.info(
                    "ivira_stt_ok len=%d stage=poll%d ms=%d",
                    len(text),
                    attempt,
                    int((time.perf_counter() - started) * 1000),
                )
                return Transcript(text=text, language="fa")
            time.sleep(self._poll_interval)

        logger.warning("ivira_stt_timeout id=%s polls=%d", job_id, self._max_polls)
        raise TranscribeError("سرویس تبدیل صدا در زمان مقرر نتیجه نداد.")
