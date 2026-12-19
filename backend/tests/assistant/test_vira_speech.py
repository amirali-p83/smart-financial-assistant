"""Unit tests for ViraSpeechProvider — the ivira.ai آوانگار STT client.

Rewritten for the v0.7.2 API shape (gateway-token header, `audio` multipart
field, optional job-id + polling). requests.post/requests.get are mocked so
no network call is made. Covers: direct-text POST, job-id + polling, HTTP
errors, empty transcripts, network failures, HTML-instead-of-JSON, custom
field/header overrides, and the polling timeout.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from app.assistant.vira_speech import TranscribeError, ViraSpeechProvider


def _provider(**overrides) -> ViraSpeechProvider:
    defaults = {
        "api_key": "test-key-123",
        "stt_url": "https://api.example.com/stt",
        "max_polls": 3,
        "poll_interval": 0.0,  # tests must not actually sleep
    }
    defaults.update(overrides)
    return ViraSpeechProvider(**defaults)


def _resp(status: int = 200, json: object | None = None, text: str = "") -> MagicMock:
    r = MagicMock(status_code=status)
    if json is not None:
        r.json.return_value = json
    else:
        r.json.side_effect = ValueError("not json")
    r.text = text or (str(json) if json is not None else "")
    return r


# --------------------------------------------------------------------- happy path
def test_transcribe_success_returns_persian_text() -> None:
    """A 200 with {"result": "..."} returns the transcript directly."""
    resp = _resp(json={"result": "بیست میلیون تومان درآمد فروش", "status": "ok"})
    with patch("app.assistant.vira_speech.requests.post", return_value=resp) as mock_post:
        provider = _provider()
        t = provider.transcribe(b"audio-bytes", "audio/webm")
    assert t.text == "بیست میلیون تومان درآمد فروش"
    assert t.language == "fa"
    _, kwargs = mock_post.call_args
    # audio goes in the `audio` multipart field (real API, v0.7.2)
    assert "audio" in kwargs["files"]
    assert "file" not in kwargs["files"]
    fname = kwargs["files"]["audio"][0]
    assert fname.endswith(".webm")
    # gateway-token header with the raw token (no Bearer scheme)
    assert kwargs["headers"]["gateway-token"] == "test-key-123"
    assert "Authorization" not in kwargs["headers"]
    # form fields exactly as the documented curl sends them (v0.7.2)
    assert kwargs["data"] == {
        "model": "default",
        "srt": "false",
        "inverseNormalizer": "false",
        "timestamp": "false",
        "spokenPunctuation": "false",
        "punctuation": "false",
        "numSpeakers": "0",
        "diarize": "false",
    }


def test_transcribe_alternate_response_shape_data_nested() -> None:
    """A response like {"data": {"result": "..."}} is also parsed."""
    resp = _resp(json={"data": {"result": "مانده حساب پنجاه میلیون است"}, "meta": {}})
    with patch("app.assistant.vira_speech.requests.post", return_value=resp):
        provider = _provider()
        t = provider.transcribe(b"audio", "audio/webm")
    assert t.text == "مانده حساب پنجاه میلیون است"


def test_config_override_auth_header_and_field() -> None:
    """A custom auth header (api-key), scheme, file field and response field are honored."""
    resp = _resp(json={"text": "هزینه برق سیصد هزار تومان"})
    with patch("app.assistant.vira_speech.requests.post", return_value=resp) as mock_post:
        provider = _provider(
            auth_header="api-key",
            auth_scheme="",
            file_field="file",
            response_field="text",
        )
        t = provider.transcribe(b"audio", "audio/mp4")
    assert t.text == "هزینه برق سیصد هزار تومان"
    _, kwargs = mock_post.call_args
    assert kwargs["headers"]["api-key"] == "test-key-123"
    # custom file field + mp4 mime → m4a extension
    assert "file" in kwargs["files"]
    assert kwargs["files"]["file"][0].endswith(".m4a")


# ------------------------------------------------------------------- async shape
def test_job_id_polling_returns_text() -> None:
    """POST returns only an id → polls GET {url}/{id} until text appears."""
    post_resp = _resp(json={"id": "job-789"})
    poll_pending = _resp(json={"status": "processing"})
    poll_done = _resp(json={"result": "خرید نان دو هزار تومان"})
    with patch("app.assistant.vira_speech.requests.post", return_value=post_resp) as mock_post:
        with patch(
            "app.assistant.vira_speech.requests.get",
            side_effect=[poll_pending, poll_done],
        ) as mock_get:
            provider = _provider()
            t = provider.transcribe(b"audio", "audio/webm")
    assert t.text == "خرید نان دو هزار تومان"
    # GET hit the documented URL pattern {stt_url}/{id} with the same token
    called_url = mock_get.call_args[0][0]
    assert called_url == "https://api.example.com/stt/job-789"
    assert mock_get.call_args[1]["headers"]["gateway-token"] == "test-key-123"
    # exactly two polls were made (1 pending + 1 done)
    assert mock_get.call_count == 2
    assert mock_post.call_count == 1


def test_job_id_polling_timeout_raises() -> None:
    """Polling exhausts max_polls without text → TranscribeError."""
    post_resp = _resp(json={"id": "job-1"})
    pending = _resp(json={"status": "processing"})
    with patch("app.assistant.vira_speech.requests.post", return_value=post_resp):
        with patch("app.assistant.vira_speech.requests.get", return_value=pending):
            provider = _provider(max_polls=2, poll_interval=0.0)
            with pytest.raises(TranscribeError):
                provider.transcribe(b"audio", "audio/webm")


def test_numeric_job_id_is_stringified_for_poll_url() -> None:
    """A numeric id (e.g. 12345) is still usable in the GET URL."""
    post_resp = _resp(json={"id": 12345})
    poll_done = _resp(json={"result": "سلام"})
    with patch("app.assistant.vira_speech.requests.post", return_value=post_resp):
        with patch("app.assistant.vira_speech.requests.get", return_value=poll_done) as mock_get:
            provider = _provider()
            t = provider.transcribe(b"audio", "audio/webm")
    assert t.text == "سلام"
    assert mock_get.call_args[0][0].endswith("/12345")


# --------------------------------------------------------------------- failures
def test_transcribe_http_error_raises() -> None:
    """A 5xx from Vira raises TranscribeError (→ 503 in the service layer)."""
    resp = _resp(status=502, text="bad gateway")
    with patch("app.assistant.vira_speech.requests.post", return_value=resp):
        provider = _provider()
        with pytest.raises(TranscribeError):
            provider.transcribe(b"audio", "audio/webm")


def test_transcribe_http_401_raises() -> None:
    """A 401 (bad/missing gateway token) raises TranscribeError."""
    resp = _resp(status=401, text="unauthorized")
    with patch("app.assistant.vira_speech.requests.post", return_value=resp):
        provider = _provider()
        with pytest.raises(TranscribeError):
            provider.transcribe(b"audio", "audio/webm")


def test_transcribe_empty_transcript_raises() -> None:
    """A 200 with no recognizable text field AND no id raises TranscribeError."""
    resp = _resp(json={"unrelated": "field"})
    with patch("app.assistant.vira_speech.requests.post", return_value=resp):
        provider = _provider()
        with pytest.raises(TranscribeError):
            provider.transcribe(b"audio", "audio/webm")


def test_transcribe_network_error_raises() -> None:
    """A connection failure raises TranscribeError."""
    with patch(
        "app.assistant.vira_speech.requests.post",
        side_effect=requests.ConnectionError("timeout"),
    ):
        provider = _provider()
        with pytest.raises(TranscribeError):
            provider.transcribe(b"audio", "audio/webm")


def test_transcribe_non_json_response_raises() -> None:
    """A non-JSON body (the v0.7.1 'قابل خواندن نبود' failure: HTML with 200)."""
    resp = _resp(text="<html>site page</html>")
    with patch("app.assistant.vira_speech.requests.post", return_value=resp):
        provider = _provider()
        with pytest.raises(TranscribeError):
            provider.transcribe(b"audio", "audio/webm")


def test_poll_non_json_response_raises() -> None:
    """A non-JSON body during polling also raises TranscribeError."""
    post_resp = _resp(json={"id": "job-2"})
    poll_html = _resp(text="<html>error</html>")
    with patch("app.assistant.vira_speech.requests.post", return_value=post_resp):
        with patch("app.assistant.vira_speech.requests.get", return_value=poll_html):
            provider = _provider()
            with pytest.raises(TranscribeError):
                provider.transcribe(b"audio", "audio/webm")


def test_unrecognized_payload_message_includes_raw_response() -> None:
    """v0.7.2.1: the no-text-no-id error carries the raw payload so the user
    can see which key actually holds the text/id."""
    resp = _resp(json={"unrelated": "field"})
    with patch("app.assistant.vira_speech.requests.post", return_value=resp):
        provider = _provider()
        with pytest.raises(TranscribeError) as exc:
            provider.transcribe(b"audio", "audio/webm")
    assert "پاسخ واقعی برای پشتیبانی" in str(exc.value)
    assert "unrelated" in str(exc.value)


def test_tracking_code_is_recognized_as_job_id() -> None:
    """v0.7.2.1: Iranian gateways often return trackingCode — it is polled
    like any other job id."""
    post_resp = _resp(json={"trackingCode": "TC-123"})
    poll_resp = _resp(json={"result": "هزینه برق سیصد هزار تومان"})
    with patch("app.assistant.vira_speech.requests.post", return_value=post_resp):
        with patch("app.assistant.vira_speech.requests.get", return_value=poll_resp) as mock_get:
            provider = _provider()
            t = provider.transcribe(b"audio", "audio/webm")
    assert t.text == "هزینه برق سیصد هزار تومان"
    assert mock_get.call_args.args[0].endswith("/TC-123")


# ------------------------------------------------- real isahab gateway envelope
def test_gateway_envelope_text_found_without_polling() -> None:
    """The real isahab envelope {"data": {"data": {...}}} — text under a known
    key at depth 2 is returned directly; the status message never leaks."""
    resp = _resp(json={
        "data": {"status": "success", "message": "پردازش موفق بود و نتیجه آماده است",
                 "data": {"id": "6b23b45c", "traceId": "ff00", "text": "بیست میلیون تومان درآمد فروش"}},
    })
    with patch("app.assistant.vira_speech.requests.post", return_value=resp):
        with patch("app.assistant.vira_speech.requests.get") as mock_get:
            t = _provider().transcribe(b"audio", "audio/webm")
    assert t.text == "بیست میلیون تومان درآمد فروش"
    mock_get.assert_not_called()


def test_gateway_envelope_unknown_text_key_fallback() -> None:
    """Text under a gateway-specific key (asrResult) is found by the
    Persian-string fallback; the longer status message is excluded."""
    resp = _resp(json={
        "data": {"status": "success", "message": "پردازش موفق بود و نتیجه آماده است",
                 "data": {"id": "6b23b45c", "traceId": "ff00", "asrResult": "هزینه برق سیصد هزار تومان"}},
    })
    with patch("app.assistant.vira_speech.requests.post", return_value=resp):
        t = _provider().transcribe(b"audio", "audio/webm")
    assert t.text == "هزینه برق سیصد هزار تومان"


def test_gateway_envelope_id_at_depth_two_is_polled() -> None:
    """An id nested at data.data still triggers polling of GET {url}/{id}."""
    post_resp = _resp(json={"data": {"status": "success", "message": "در حال پردازش",
                                     "data": {"id": "6b23b45c", "traceId": "ff"}}})
    poll_resp = _resp(json={"data": {"data": {"result": "سلام دنیا"}}})
    with patch("app.assistant.vira_speech.requests.post", return_value=post_resp):
        with patch("app.assistant.vira_speech.requests.get", return_value=poll_resp) as mock_get:
            t = _provider().transcribe(b"audio", "audio/webm")
    assert t.text == "سلام دنیا"
    assert mock_get.call_args.args[0].endswith("/6b23b45c")


def test_metadata_only_payload_raises_with_full_payload() -> None:
    """An error envelope (no text, no id anywhere) raises with the raw JSON —
    Persian status message alone must NOT be returned as a transcript."""
    resp = _resp(json={"data": {"status": "error", "message": "توکن نامعتبر است"}})
    with patch("app.assistant.vira_speech.requests.post", return_value=resp):
        with pytest.raises(TranscribeError) as exc:
            _provider().transcribe(b"audio", "audio/webm")
    assert "توکن نامعتبر است" in str(exc.value)


# ------------------------------------------- v0.7.2.2: Persian network causes
def test_network_error_message_names_the_cause_timeout() -> None:
    """A timeout must say so in Persian, not just «ارتباط ناموفق بود»."""
    with patch(
        "app.assistant.vira_speech.requests.post",
        side_effect=requests.Timeout("read timed out"),
    ):
        provider = _provider()
        with pytest.raises(TranscribeError) as ei:
            provider.transcribe(b"audio", "audio/webm")
    assert "زمان انتظار" in str(ei.value)


def test_network_error_message_names_the_cause_dns() -> None:
    """A DNS failure (nested in ConnectionError) must be named."""
    with patch(
        "app.assistant.vira_speech.requests.post",
        side_effect=requests.ConnectionError(
            "HTTPSConnectionPool(host='x', port=443): "
            "Max retries exceeded with: NameResolutionError(host not known)"
        ),
    ):
        provider = _provider()
        with pytest.raises(TranscribeError) as ei:
            provider.transcribe(b"audio", "audio/webm")
    assert "DNS" in str(ei.value)


def test_network_error_message_names_the_cause_proxy() -> None:
    """A proxy refusal must be named (VPN/filter interference)."""
    from requests.exceptions import ProxyError

    with patch(
        "app.assistant.vira_speech.requests.post",
        side_effect=ProxyError("cannot connect to proxy"),
    ):
        provider = _provider()
        with pytest.raises(TranscribeError) as ei:
            provider.transcribe(b"audio", "audio/webm")
    assert "پروکسی" in str(ei.value)


def test_poll_network_error_message_names_the_cause() -> None:
    """The polling path carries the cause too."""
    post_resp = _resp(json={"id": "job-9"})
    with patch("app.assistant.vira_speech.requests.post", return_value=post_resp):
        with patch(
            "app.assistant.vira_speech.requests.get",
            side_effect=requests.Timeout("read timed out"),
        ):
            provider = _provider()
            with pytest.raises(TranscribeError) as ei:
                provider.transcribe(b"audio", "audio/webm")
    assert "زمان انتظار" in str(ei.value)


def test_provider_timeout_is_configurable() -> None:
    """IVIRA_TIMEOUT reaches the provider: the POST must be called with it."""
    resp = _resp(json={"result": "سلام"})
    with patch("app.assistant.vira_speech.requests.post", return_value=resp) as mock_post:
        provider = _provider(timeout=7.5)
        provider.transcribe(b"audio", "audio/webm")
    assert mock_post.call_args.kwargs["timeout"] == 7.5


# ------------------------------------------- v0.7.2.4: gateway 400 diagnostics
def test_http_400_surfaces_gateway_persian_message() -> None:
    """v0.7.2.4: a gateway 400 must show its Persian reason (data.message.fa),
    not just «خطای 400 داد» — that message is what tells the user whether the
    audio was too large, the format wrong, or a param invalid."""
    body = {
        "data": {"message": {"fa": "حجم فایل صوتی بیش از حد مجاز است", "en": "file too large"}},
        "meta": {"code": "fileTooLarge"},
    }
    resp = _resp(status=400, json=body)
    with patch("app.assistant.vira_speech.requests.post", return_value=resp):
        provider = _provider()
        with pytest.raises(TranscribeError) as ei:
            provider.transcribe(b"audio", "audio/webm")
    msg = str(ei.value)
    assert "400" in msg
    # known meta.code → the actionable Persian hint wins over the generic message
    assert "ویس کوتاه‌تر بفرستید" in msg, msg


def test_http_400_known_meta_code_maps_to_actionable_hint() -> None:
    """A known meta.code (fileNotProvided) maps to the actionable Persian hint
    even when the fa message is generic."""
    body = {
        "data": {"message": {"fa": "درخواست نامعتبر است", "en": "bad request"}},
        "meta": {"code": "fileNotProvided"},
    }
    resp = _resp(status=400, json=body)
    with patch("app.assistant.vira_speech.requests.post", return_value=resp):
        provider = _provider()
        with pytest.raises(TranscribeError) as ei:
            provider.transcribe(b"audio", "audio/webm")
    msg = str(ei.value)
    assert "IVIRA_FILE_FIELD" in msg, msg


def test_http_401_invalid_token_shows_gateway_reason() -> None:
    """401 with the real isahab envelope shows its Persian message too."""
    body = {
        "data": {"message": {"fa": "توکن ارتباط با gateway معتبر نیست!", "en": "invalid"}},
        "meta": {"code": "invalidToken"},
    }
    resp = _resp(status=401, json=body)
    with patch("app.assistant.vira_speech.requests.post", return_value=resp):
        provider = _provider()
        with pytest.raises(TranscribeError) as ei:
            provider.transcribe(b"audio", "audio/webm")
    assert "توکن" in str(ei.value)


def test_http_error_en_message_fallback_when_no_fa() -> None:
    """Only an English message present → it is shown (better than a bare 400)."""
    body = {"data": {"message": {"en": "audio duration exceeds limit"}}, "meta": {"code": "x"}}
    resp = _resp(status=400, json=body)
    with patch("app.assistant.vira_speech.requests.post", return_value=resp):
        provider = _provider()
        with pytest.raises(TranscribeError) as ei:
            provider.transcribe(b"audio", "audio/webm")
    assert "audio duration exceeds limit" in str(ei.value)


def test_http_error_unknown_json_body_includes_raw_payload() -> None:
    """Unknown JSON shape → include a raw snippet so support can map it."""
    body = {"error": "weird-shape", "detail": 42}
    resp = _resp(status=400, json=body)
    with patch("app.assistant.vira_speech.requests.post", return_value=resp):
        provider = _provider()
        with pytest.raises(TranscribeError) as ei:
            provider.transcribe(b"audio", "audio/webm")
    assert "weird-shape" in str(ei.value)


def test_oversized_audio_rejected_before_sending() -> None:
    """Audio over max_audio_bytes is rejected locally with a clear Persian
    message — no gateway round-trip, no opaque 400."""
    provider = _provider(max_audio_bytes=1000)
    with patch("app.assistant.vira_speech.requests.post") as mock_post:
        with pytest.raises(TranscribeError) as ei:
            provider.transcribe(b"x" * 2000, "audio/webm")
    mock_post.assert_not_called()
    assert "مگابایت" in str(ei.value)


def test_empty_audio_rejected_before_sending() -> None:
    provider = _provider()
    with patch("app.assistant.vira_speech.requests.post") as mock_post:
        with pytest.raises(TranscribeError) as ei:
            provider.transcribe(b"", "audio/webm")
    mock_post.assert_not_called()
    assert "خالی" in str(ei.value)
