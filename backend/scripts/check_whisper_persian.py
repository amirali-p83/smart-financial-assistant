"""Real-Persian-audio check of FasterWhisperSpeechProvider.

Uses actual human speech from a public Persian ASR dataset
(pourmand1376/asr-farsi-youtube-chunked-10-seconds, CC content from YouTube)
to measure Whisper's Persian accuracy without a TTS voice confounder.

    uv run --with pyarrow python scripts/check_whisper_persian.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.assistant.whisper_speech import (  # noqa: E402
    FasterWhisperSpeechProvider,
)


def norm(s: str) -> str:
    return " ".join(s.replace("\u200c", " ").replace(".", "").replace("،", "").split())


def main() -> int:
    provider = FasterWhisperSpeechProvider(
        model_size="small", model_dir="/tmp/whisper-models",
    )
    # ground truth extracted with the parquet dump above
    cases = [
        ("real0.mp3", "بین فرمیون‌ها و بوزون‌ها یه تقارن وجود داره."),
        ("real1.mp3", "جنگ کره تمام شد مرز برگشت همونجایی که بود سر مدار ۳۸ درجه"),
        ("real2.mp3", "به قسمت بیستم آموزش پیانو و نت خوانی خوش آمدید"),
        ("real4.mp3", "به نظر من جز یه تعداد آدم‌های که دست به خشونت خواهند زد"),
    ]
    total, similar = 0, 0
    for fname, expected in cases:
        audio = Path("/tmp/stt-test", fname).read_bytes()
        t0 = time.perf_counter()
        tr = provider.transcribe(audio, "audio/mpeg")
        dt = time.perf_counter() - t0
        e, g = norm(expected), norm(tr.text)
        # crude token overlap: what fraction of expected words appear in output
        ew, gw = set(e.split()), set(g.split())
        overlap = len(ew & gw) / max(1, len(ew))
        similar += overlap
        total += 1
        print(f"[{overlap:.0%}] {fname} ({dt:.1f}s)")
        print(f"   expected: {e[:90]}")
        print(f"   got     : {g[:90]}")
    print(f"\nmean word overlap: {similar/total:.0%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
