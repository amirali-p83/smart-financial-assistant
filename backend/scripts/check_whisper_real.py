"""Real (not mocked) end-to-end check of FasterWhisperSpeechProvider.

Loads the local small model and transcribes three Persian TTS-generated
wav files. Not part of the unit suite — run manually:

    uv run python scripts/check_whisper_real.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.assistant.providers import TranscribeError  # noqa: E402
from app.assistant.whisper_speech import (  # noqa: E402
    FasterWhisperSpeechProvider,
)

CASES = [
    ("t1.wav", "audio/wav", "بیست میلیون تومان درآمد فروش از حساب صندوق ثبت کن"),
    ("t2.wav", "audio/wav", "پانصد هزار تومان هزینه تاکسی از حساب جاری"),
    ("t3.wav", "audio/wav", "چند چک پاس شده دارم"),
]


def main() -> int:
    audio_dir = Path("/tmp/stt-test")
    provider = FasterWhisperSpeechProvider(
        model_size="small",
        model_dir="/tmp/whisper-models",
    )
    failures = 0
    for fname, mime, expected in CASES:
        audio = (audio_dir / fname).read_bytes()
        t0 = time.perf_counter()
        try:
            transcript = provider.transcribe(audio, mime)
        except TranscribeError as exc:
            print(f"[FAIL] {fname}: TranscribeError: {exc}")
            failures += 1
            continue
        dt = time.perf_counter() - t0
        got = transcript.text
        # Compare on normalized whitespace; Persian output may use ZWNJ.
        norm = lambda s: " ".join(s.replace("\u200c", " ").split())  # noqa: E731
        ok = norm(expected) in norm(got) or norm(got) in norm(expected)
        status = "OK  " if ok else "DIFF"
        print(f"[{status}] {fname} ({dt:.1f}s)")
        print(f"       expected: {expected}")
        print(f"       got     : {got}")
        if not ok:
            failures += 1
    print(f"\n{'ALL OK' if failures == 0 else f'{failures} FAILURES'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
