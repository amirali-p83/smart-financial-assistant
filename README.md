# دستیار مالی هوشمند (Smart Financial Assistant)

وب‌اپلیکیشن مالی فارسی و راست‌چین برای مغازه‌داران و کسب‌وکارهای کوچک؛ مدیریت حساب‌ها، درآمد و هزینه، چک‌ها، بدهی و مطالبات، یادآوری سررسیدها و گزارش‌های مالی، به‌همراه دستیار هوشمند متنی و صوتی.

> **وضعیت فعلی: فاز ۳ (API و احراز هویت) انجام شده است.** هسته مالی از طریق یک API امن (ثبت‌نام، ورود با JWT و refresh چرخشی، همه‌ی endpointهای مالی، گزارش‌ها و داشبورد) در دسترس است و مستندات تعاملی در `/docs` است. رابط کاربری مالی فاز ۴ است.

## فناوری‌ها (خلاصه)

| بخش | انتخاب |
|---|---|
| بک‌اند | Python 3.12، FastAPI، SQLAlchemy 2.0، Alembic |
| دیتابیس | PostgreSQL 16 (مبالغ: عدد صحیح به ریال) |
| فرانت‌اند | React 18، TypeScript، Vite، Tailwind CSS (RTL)، shadcn/ui |
| وظایف پس‌زمینه | Celery + Redis |
| هوش مصنوعی | LLM با خروجی ساخت‌یافته پشت اینترفیس قابل تعویض |
| گفتار فارسی | faster-whisper (Whisper) |
| استقرار | Docker Compose، Caddy، GitHub Actions، GHCR |

جزئیات و دلیل هر انتخاب: [`docs/adr/`](docs/adr)

## اجرای محیط توسعه

**پیش‌نیازها:** Docker، Python 3.12 با [uv](https://docs.astral.sh/uv/)، Node.js 22 با pnpm 9.

```bash
# 1) تنظیمات (فایل .env هرگز commit نمی‌شود)
cp .env.example .env

# 2) پایگاه داده و Redis
docker compose up -d --wait

# 3) بک‌اند: http://localhost:8000  (مستندات API: /docs)
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --reload --port 8000 --no-access-log

# 4) فرانت‌اند (ترمینال دیگر): http://localhost:5173
cd frontend
pnpm install
pnpm dev

# 5) یادآوری‌ها (اختیاری، ترمینال دیگر): موتور زمان‌بندی چک/بدهی
#    بدون این پروسه API و صفحه‌ها کار می‌کنند ولی یادآوری‌ها ساخته/ارسال نمی‌شوند.
cd backend
uv run celery -A app.jobs.worker worker --beat -l INFO --pool=solo
```

اگر `make` دارید: `make up`، `make migrate`، `make api`، `make web`، `make worker` (فاز ۶).
روی ویندوز `--pool=solo` برای celery الزامی است؛ روی لینوکس/مک می‌توانید حذفش کنید.

**آزمون و کیفیت کد:**

```bash
cd backend  && uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy
cd frontend && pnpm test && pnpm lint && pnpm format:check && pnpm typecheck && pnpm build
```

تست‌های بک‌اند به PostgreSQL و Redis واقعی نیاز دارند (همان `docker compose up`). اگر در دسترس نباشند به‌صورت محلی skip می‌شوند و در CI (با `SFA_REQUIRE_SERVICES=1`) شکست می‌خورند.

**دادهٔ دمو و E2E (فاز ۴):**

```bash
# با اجرای بک‌اند (make api)، یک کاربر دمو + حساب/شخص/تراکنش/چک می‌سازد:
make seed              # demo@example.com / Zebra-4920

# سناریوی «ثبت چک ← داشبورد» را با Playwright در ۳ عرض ۳۹۰/۸۲۰/۱۴۴۰ اجرا می‌کند.
# fakeredis (بدون docker) + بک‌اند + seed + preview فرانت را بالا و پایین می‌آورد:
make e2e
```

اگر Docker برای Redis در دسترس نباشد، `backend/scripts/fake_redis.py` یک سرور Redis سازگار روی :۶۳۷۹ بالا می‌آورد (فقط توسعه/E2E، نه تولید).

**Hookهای commit (اختیاری ولی توصیه‌شده):** `pip install pre-commit && pre-commit install`

## ساختار مخزن

```
smart-financial-assistant/
├── backend/        # FastAPI، SQLAlchemy، Alembic، تست‌ها
├── frontend/       # React + Vite + Tailwind (RTL)
├── deploy/         # (فاز ۷) docker-compose تولیدی، Caddy، بکاپ
├── docs/           # مستندات طراحی (فاز ۰)
└── .github/        # قالب PR و workflowها
```

## فهرست مستندات

| فایل | محتوا |
|---|---|
| [`docs/01-requirements.md`](docs/01-requirements.md) | نیازمندی‌ها، محدوده، فرضیات |
| [`docs/02-architecture.md`](docs/02-architecture.md) | معماری لایه‌ای و مرز مسئولیت‌ها |
| [`docs/03-data-model.md`](docs/03-data-model.md) | ERD و جزئیات جداول و قیود |
| [`docs/04-financial-rules.md`](docs/04-financial-rules.md) | قواعد مالی همراه با مثال عددی و شناسه تست |
| [`docs/05-api-contract.md`](docs/05-api-contract.md) | قرارداد API |
| [`docs/06-security-threat-model.md`](docs/06-security-threat-model.md) | مدل تهدید و کنترل‌های امنیتی |
| [`docs/07-ai-assistant-design.md`](docs/07-ai-assistant-design.md) | طراحی دستیار هوشمند و مرز اعتماد |
| [`docs/08-roadmap.md`](docs/08-roadmap.md) | فازبندی، معیار پذیرش، شاخه و تگ هر فاز |
| [`docs/09-ui-design-system.md`](docs/09-ui-design-system.md) | توکن‌های طراحی و چیدمان ریسپانسیو |
| [`docs/adr/`](docs/adr) | ثبت تصمیم‌های معماری (ADR) |

## روش کار

هر فاز یک شاخه (`phase/N-...`)، یک Pull Request و یک تگ دارد. پیام کامیت‌ها طبق [Conventional Commits](https://www.conventionalcommits.org/) است. راهنما: [`CONTRIBUTING.md`](CONTRIBUTING.md)

## مجوز

تمام حقوق محفوظ است (فعلاً). جزئیات در [`LICENSE`](LICENSE).
