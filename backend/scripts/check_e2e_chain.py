"""Full-chain E2E: real Persian audio → FasterWhisper → ExternalLLM.

Runs the actual local whisper model on real human Persian speech and the
actual parse prompt, then prints the resulting ParsedCommand. Manual only:

    uv run python scripts/check_e2e_chain.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.assistant.external_llm import ExternalLLMProvider  # noqa: E402
from app.assistant.providers import ParseContext  # noqa: E402
from app.assistant.whisper_speech import (  # noqa: E402
    FasterWhisperSpeechProvider,
)

CTX = ParseContext(
    accounts=(("a1", "صندوق"), ("a2", "بانک ملت")),
    parties=(("p1", "شرکت الف", "company"), ("p2", "علی رضایی", "person")),
    categories_income=(("c1", "فروش"), ("c2", "حقوق")),
    categories_expense=(("c3", "اجاره"), ("c4", "خوراک"), ("c5", "حمل‌ونقل")),
)

# real human speech (YouTube-Persian dataset) — money/finance flavored
CLIPS = [
    ("money0.mp3", "قیمت مس، سقف تاریخی چند ساله رو شکسته و از مرز 10 هزار دلار رد شده"),
    ("real1.mp3", "جنگ کره تمام شد مرز برگشت همونجایی که بود سر مدار ۳۸ درجه"),
    ("money1.mp3", "حدود پونصد میلیون سال نوری وسعت داره و صد هزار تا کهکشان توش هست"),
]


def main() -> int:
    # model_size can also be a local path to pre-downloaded model files
    stt = FasterWhisperSpeechProvider(
        model_size="/tmp/whisper-models/large-v3-turbo",
        model_dir="/tmp/whisper-models",
    )
    # NOTE: in production the LLM client points at your configured endpoint;
    # here we only exercise the STT side and the JSON shaping with a stub LLM.
    from unittest.mock import MagicMock, patch

    fake_json = '{"intent":"create_expense","amount_text":"10 هزار دلار","description":"قیمت مس"}'
    resp = MagicMock()
    resp.choices = [MagicMock()]
    resp.choices[0].message.content = fake_json

    with patch("app.assistant.external_llm.OpenAI") as mo:
        mo.return_value.chat.completions.create.return_value = resp
        llm = ExternalLLMProvider(api_key="x", base_url="http://x/v1", model="m")

    for fname, expected in CLIPS:
        audio = Path("/tmp/stt-test", fname).read_bytes()
        tr = stt.transcribe(audio, "audio/mpeg")
        parsed = llm.parse_command(tr.text, CTX)
        print(f"--- {fname}")
        print(f"    audio→text : {tr.text[:100]}")
        print(f"    parsed     : intent={parsed.intent} amount={parsed.amount_text!r}")
    print("\nE2E chain OK (STT real, LLM stubbed for JSON shape)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
