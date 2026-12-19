<div dir="rtl" align="center">

<h1>💰 دستیار مالی هوشمند</h1>

<h3>Smart Financial Assistant</h3>

<p>
وب‌اپلیکیشن مالی <b>فارسی و راست‌چین</b> برای مغازه‌داران و کسب‌وکارهای کوچک<br/>
حساب‌ها، درآمد و هزینه، چک‌ها، بدهی و مطالبات، یادآوری سررسید و گزارش‌های مالی<br/>
با یک <b>دستیار هوشمند متنی و صوتی</b> 🎙️
</p>

<p>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white&style=for-the-badge" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white&style=for-the-badge" />
  <img alt="React" src="https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black&style=for-the-badge" />
  <img alt="TypeScript" src="https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white&style=for-the-badge" />
</p>
<p>
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white&style=for-the-badge" />
  <img alt="Redis" src="https://img.shields.io/badge/Redis-DC382D?logo=redis&logoColor=white&style=for-the-badge" />
  <img alt="Docker" src="https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white&style=for-the-badge" />
  <img alt="Tailwind CSS" src="https://img.shields.io/badge/Tailwind-RTL-06B6D4?logo=tailwindcss&logoColor=white&style=for-the-badge" />
</p>
<p>
  <img alt="Status" src="https://img.shields.io/badge/وضعیت-فاز%20۳%20انجام%20شد-success?style=flat-square" />
  <img alt="Conventional Commits" src="https://img.shields.io/badge/Conventional%20Commits-1.0.0-FE5196?logo=conventionalcommits&logoColor=white&style=flat-square" />
  <img alt="License" src="https://img.shields.io/badge/مجوز-All%20Rights%20Reserved-lightgrey?style=flat-square" />
</p>

<p>
  <a href="#-شروع-سریع">شروع سریع</a> ·
  <a href="#-قابلیت‌ها">قابلیت‌ها</a> ·
  <a href="#-معماری">معماری</a> ·
  <a href="#-نقشه-راه">نقشه راه</a> ·
  <a href="#-مستندات">مستندات</a> ·
  <a href="CONTRIBUTING.md">مشارکت</a>
</p>

</div>

<!--
  💡 پیشنهاد: یک اسکرین‌شات یا GIF از داشبورد اینجا بگذارید.
  <div align="center"><img src="docs/assets/dashboard.png" width="85%" alt="داشبورد" /></div>
-->

<div dir="rtl">

---

## 🧭 معرفی

اغلب نرم‌افزارهای مالی یا انگلیسی‌اند، یا برای شرکت‌های بزرگ طراحی شده‌اند. **دستیار مالی هوشمند** برای کسی ساخته شده که پشت پیشخوان مغازه ایستاده، چک‌هایش را در ذهن نگه می‌دارد و فقط می‌خواهد بداند *امروز چقدر دارم و فردا چه چیزی سررسید می‌شود.*

- 🇮🇷 **فارسی و راست‌چین از پایه**، نه ترجمه‌شده
- 🔢 **دقت مالی**: همهٔ مبالغ به‌صورت عدد صحیح و بر حسب ریال ذخیره می‌شوند (بدون خطای اعشار)
- 🔐 **امنیت**: ورود با JWT و refresh token چرخشی، با [مدل تهدید](docs/06-security-threat-model.md) مستند
- 🤖 **دستیار هوشمند** با خروجی ساخت‌یافته، پشت اینترفیس قابل تعویض
- 🎙️ **ورودی صوتی فارسی** با Whisper

---

## ✨ قابلیت‌ها

| | قابلیت | توضیح |
|:-:|---|---|
| 🏦 | **مدیریت حساب‌ها** | حساب‌های بانکی، صندوق و موجودی هر کدام |
| 💸 | **درآمد و هزینه** | ثبت تراکنش‌ها با دسته‌بندی و شخص مرتبط |
| 🧾 | **چک‌ها** | ثبت چک دریافتی/پرداختی، پیگیری وضعیت و سررسید |
| 🤝 | **بدهی و مطالبات** | حساب هر شخص و مانده‌اش |
| ⏰ | **یادآوری سررسید** | موتور زمان‌بندی چک و بدهی با Celery |
| 📊 | **گزارش‌ها و داشبورد** | نمای کلی مالی و گزارش‌های قابل‌اتکا |
| 🧠 | **دستیار هوشمند** | ثبت و پرسش با متن یا صدا |
| 🔑 | **API امن** | ثبت‌نام، ورود، و همهٔ endpointهای مالی با مستندات تعاملی در `/docs` |

---

## 🧱 فناوری‌ها

| بخش | انتخاب |
|---|---|
| **بک‌اند** | Python 3.12 · FastAPI · SQLAlchemy 2.0 · Alembic |
| **دیتابیس** | PostgreSQL 16 (مبالغ: عدد صحیح به ریال) |
| **فرانت‌اند** | React 18 · TypeScript · Vite · Tailwind CSS (RTL) · shadcn/ui |
| **وظایف پس‌زمینه** | Celery + Redis |
| **هوش مصنوعی** | LLM با خروجی ساخت‌یافته پشت اینترفیس قابل تعویض |
| **گفتار فارسی** | faster-whisper (Whisper) |
| **استقرار** | Docker Compose · Caddy · GitHub Actions · GHCR |

> دلیل هر انتخاب در [`docs/adr/`](docs/adr) ثبت شده است.

---

## 🏗️ معماری

```mermaid
flowchart LR
    U["👤 کاربر<br/>(موبایل / دسکتاپ)"] --> W["⚛️ React + Vite<br/>Tailwind RTL"]
    W -->|"HTTPS · JWT"| A["⚡ FastAPI<br/>API"]
    A --> D[("🐘 PostgreSQL 16")]
    A --> R[("🟥 Redis")]
    R --> C["⏰ Celery Worker + Beat<br/>یادآوری چک و بدهی"]
    C --> D
    A -.-> L["🧠 LLM<br/>(اینترفیس قابل تعویض)"]
    A -.-> S["🎙️ faster-whisper<br/>گفتار فارسی"]
```

جزئیات لایه‌ها و مرز مسئولیت‌ها: [`docs/02-architecture.md`](docs/02-architecture.md)

---

## 🚀 شروع سریع

### پیش‌نیازها

- 🐳 Docker
- 🐍 Python 3.12 با [uv](https://docs.astral.sh/uv/)
- 🟢 Node.js 22 با pnpm 9

### راه‌اندازی

**۱) تنظیمات** (فایل `.env` هرگز commit نمی‌شود)

```bash
cp .env.example .env
```

**۲) پایگاه داده و Redis**

```bash
docker compose up -d --wait
```

**۳) بک‌اند** → http://localhost:8000 (مستندات API: `/docs`)

```bash
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --reload --port 8000 --no-access-log
```

**۴) فرانت‌اند** (ترمینال دیگر) → http://localhost:5173

```bash
cd frontend
pnpm install
pnpm dev
```

**۵) یادآوری‌ها** (اختیاری، ترمینال دیگر)

```bash
cd backend
uv run celery -A app.jobs.worker worker --beat -l INFO --pool=solo
```

> ⚠️ بدون این پروسه، API و صفحه‌ها کار می‌کنند ولی یادآوری‌ها ساخته/ارسال نمی‌شوند.
> 🪟 روی **ویندوز** `--pool=solo` برای celery الزامی است؛ روی لینوکس/مک می‌توانید حذفش کنید.

اگر `make` دارید: `make up` · `make migrate` · `make api` · `make web` · `make worker` (فاز ۶)

---

## 🎬 دادهٔ دمو و E2E

```bash
# با اجرای بک‌اند (make api): یک کاربر دمو + حساب/شخص/تراکنش/چک می‌سازد
make seed          # demo@example.com / Zebra-4920

# سناریوی «ثبت چک ← داشبورد» با Playwright در ۳ عرض ۳۹۰ / ۸۲۰ / ۱۴۴۰
# fakeredis (بدون docker) + بک‌اند + seed + preview فرانت را بالا و پایین می‌آورد
make e2e
```

> 💡 اگر Docker برای Redis در دسترس نباشد، `backend/scripts/fake_redis.py` یک سرور Redis سازگار روی پورت ۶۳۷۹ بالا می‌آورد.
> این ابزار **فقط برای توسعه و E2E** است، نه تولید.

---

## ✅ آزمون و کیفیت کد

<table dir="rtl">
<tr>
<th>بک‌اند</th>
<th>فرانت‌اند</th>
</tr>
<tr>
<td dir="ltr">

```bash
cd backend
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy
```

</td>
<td dir="ltr">

```bash
cd frontend
pnpm test
pnpm lint
pnpm format:check
pnpm typecheck
pnpm build
```

</td>
</tr>
</table>

تست‌های بک‌اند به PostgreSQL و Redis **واقعی** نیاز دارند (همان `docker compose up`).
اگر در دسترس نباشند به‌صورت محلی skip می‌شوند و در CI (با `SFA_REQUIRE_SERVICES=1`) **شکست می‌خورند**، تا تست بی‌صدا نادیده گرفته نشود.

**Hookهای commit** (اختیاری ولی توصیه‌شده):

```bash
pip install pre-commit && pre-commit install
```

---

## 🗺️ نقشه راه

هر فاز یک شاخه (`phase/N-...`)، یک Pull Request و یک تگ دارد.

| فاز | موضوع | وضعیت |
|:-:|---|:-:|
| ۰ | مستندات طراحی (نیازمندی، معماری، مدل داده، امنیت) | ✅ |
| ۳ | **API و احراز هویت**: ثبت‌نام، JWT، refresh چرخشی، endpointهای مالی، گزارش و داشبورد | ✅ |
| ۴ | رابط کاربری مالی، دادهٔ دمو و E2E | 🔨 |
| ۶ | موتور یادآوری با Celery | 🔨 |
| ۷ | استقرار: docker-compose تولیدی، Caddy، بکاپ | ⏳ |

> جزئیات کامل فازها، معیار پذیرش و تگ‌ها: [`docs/08-roadmap.md`](docs/08-roadmap.md)

---

## 📚 مستندات

| فایل | محتوا |
|---|---|
| [`01-requirements.md`](docs/01-requirements.md) | نیازمندی‌ها، محدوده، فرضیات |
| [`02-architecture.md`](docs/02-architecture.md) | معماری لایه‌ای و مرز مسئولیت‌ها |
| [`03-data-model.md`](docs/03-data-model.md) | ERD و جزئیات جداول و قیود |
| [`04-financial-rules.md`](docs/04-financial-rules.md) | قواعد مالی همراه با مثال عددی و شناسه تست |
| [`05-api-contract.md`](docs/05-api-contract.md) | قرارداد API |
| [`06-security-threat-model.md`](docs/06-security-threat-model.md) | مدل تهدید و کنترل‌های امنیتی |
| [`07-ai-assistant-design.md`](docs/07-ai-assistant-design.md) | طراحی دستیار هوشمند و مرز اعتماد |
| [`08-roadmap.md`](docs/08-roadmap.md) | فازبندی، معیار پذیرش، شاخه و تگ هر فاز |
| [`09-ui-design-system.md`](docs/09-ui-design-system.md) | توکن‌های طراحی و چیدمان ریسپانسیو |
| [`adr/`](docs/adr) | ثبت تصمیم‌های معماری (ADR) |

---

## 📁 ساختار مخزن

```
smart-financial-assistant/
├── backend/     # FastAPI، SQLAlchemy، Alembic، تست‌ها
├── frontend/    # React + Vite + Tailwind (RTL)
├── deploy/      # (فاز ۷) docker-compose تولیدی، Caddy، بکاپ
├── docs/        # مستندات طراحی (فاز ۰)
└── .github/     # قالب PR و workflowها
```

---

## 🤝 مشارکت

۱. شاخهٔ جدید بسازید (`phase/N-...` یا `feat/...`)
۲. پیام کامیت‌ها را طبق [Conventional Commits](https://www.conventionalcommits.org/) بنویسید
۳. پیش از PR، دستورهای [آزمون و کیفیت کد](#-آزمون-و-کیفیت-کد) باید سبز باشند

راهنمای کامل: [`CONTRIBUTING.md`](CONTRIBUTING.md)

---

## 📄 مجوز

تمام حقوق محفوظ است (فعلاً). جزئیات در [`LICENSE`](LICENSE).

<br/>

<div align="center">

ساخته‌شده با ❤️ برای کسب‌وکارهای کوچک ایرانی

</div>

</div>
