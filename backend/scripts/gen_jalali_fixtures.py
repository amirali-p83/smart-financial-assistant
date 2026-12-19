"""Generate frontend/src/lib/jalali.fixtures.json from the backend's jdatetime.

Every month 1300–1500 (Jalali) → the Gregorian ISO date of the month's first day
and the month's length. The frontend's jalali.ts reads this fixture instead of
implementing its own conversion arithmetic, so the UI can never drift from the
backend truth (docs/adr/0005-jalali-dates.md).

    cd backend && uv run python scripts/gen_jalali_fixtures.py

Output: ../frontend/src/lib/jalali.fixtures.json
"""

from __future__ import annotations

import json
from pathlib import Path

import jdatetime

MIN_YEAR = 1300
MAX_YEAR = 1500
OUT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "jalali.fixtures.json"


def main() -> int:
    months: dict[str, dict[str, object]] = {}
    for jy in range(MIN_YEAR, MAX_YEAR + 1):
        for jm in range(1, 13):
            first = jdatetime.date(jy, jm, 1)
            if jm < 12:
                next_first = jdatetime.date(jy, jm + 1, 1)
            else:
                next_first = jdatetime.date(jy + 1, 1, 1)
            days = (next_first.togregorian() - first.togregorian()).days
            months[f"{jy:04d}-{jm:02d}"] = {
                "first": first.togregorian().isoformat(),
                "days": days,
            }
    payload = {
        "source": f"jdatetime {jdatetime.__version__ if hasattr(jdatetime, '__version__') else ''} (backend truth)".strip(),
        "months": months,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    count = len(months)
    print(f"wrote {count} months ({MIN_YEAR}-{MAX_YEAR}) to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
