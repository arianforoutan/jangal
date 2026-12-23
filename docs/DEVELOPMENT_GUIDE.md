# راهنمای توسعه، آزمون و عملیات (Development & Operations Guide)
## سامانه تصمیم‌یار پایش زوال بلوط زاگرس

---

## ۱. پیش‌نیازهای محیط توسعه

- **Docker** و **Docker Compose** (نسخه ۲ به بالا) برای اجرای یکپارچه با PostgreSQL/PostGIS و Redis
- **Python 3.11+** برای توسعه محلی Backend
- **Node.js 20+** و **npm** برای توسعه محلی Frontend

---

## ۲. راه‌اندازی محیط توسعه محلی

### ۲.۱. راه‌اندازی Backend
```bash
cd backend
python -m venv .venv
# در ویندوز:
.venv\Scripts\activate
# در لینوکس/مک:
# source .venv/bin/activate

pip install -r requirements.txt

# اجرای Migrationها
alembic upgrade head

# بارگذاری کاربران اولیه و داده‌های نمونه پایلوت زاگرس
python -m app.db.seed

# اجرای سرور API در پورت 8000
uvicorn app.main:app --reload --port 8000
```

> **نکته:** در صورت عدم تنظیم متغیر `DATABASE_URL`، محیط توسعه محلی به‌صورت پیش‌فرض از پایگاه داده سبک SQLite با لایه سازگار GeoJSON استفاده می‌کند تا اجرای تست‌ها بدون وابستگی خارجی ممکن باشد. در محیط Docker Compose، متغیر `DATABASE_URL` روی `PostgreSQL 16 + PostGIS 3.4` تنظیم شده و ستون‌های مکانی بومی PostGIS همراه با شاخص‌های `GIST` ایجاد می‌شوند.

### ۲.۲. راه‌اندازی Frontend
```bash
cd frontend
npm install
npm run dev
```
سرور توسعه Vite روی `http://localhost:5173` اجرا شده و درخواست‌های `/api` را به‌صورت خودکار به `http://127.0.0.1:8000` هدایت می‌کند.

---

## ۳. اجرای تست‌های خودکار و پوشش معیارهای پذیرش (Acceptance Tests)

تمامی سناریوهای پذیرش سند PRD (`AT-01` تا `AT-11`) در قالب تست‌های خودکار `Pytest` پیاده‌سازی شده‌اند:

```bash
cd backend
pytest -v
```

| فایل تست | سناریوهای پوشش‌داده‌شده |
|---|---|
| `tests/test_stage2_core.py` | `AT-01` (ورود کاربر فعال/غیرفعال/رمز اشتباه)، `AT-02` (کنترل نقش‌ها در Backend)، CRUD پروژه و محدوده، و کامپایل توابع مکانی PostGIS |
| `tests/test_stage3_datasets.py` | `AT-03` (بارگذاری معتبر GeoJSON، Excel، GeoTIFF و Shapefile و استخراج CRS/Extent)، `AT-04` (قرنطینه فایل‌های فاقد CRS یا دارای خطای ردیف) و تست امنیت Zip Slip |
| `tests/test_stage4_analysis_and_map.py` | `AT-05` (ایجاد AnalysisRun و پیگیری وضعیت Job)، `AT-06` (توقف ایمن تحلیل در داده با پوشش ابر بالا)، `AT-07` (نمایش لایه‌های نقشه، شواهد و محدودیت‌ها) و `AT-11` (بازتولیدپذیری تحلیل و محاسبه واقعی فرمول NDVI از رستر ۲ بانده) |
| `tests/test_stage5_workflow_and_visits.py` | `AT-08` (ماشین حالت ۷ مرحله‌ای گردش کار کارشناسی و ماندگاری تاریخچه) و `AT-09` (ثبت مستقل بازدید میدانی، بارگذاری پیوست تصویری و دانلود امن) |
| `tests/test_stage6_dashboard_reports_seed.py` | `AT-10` (داشبورد آماری، پیش‌نمایش ۴ گزارش اصلی، دانلود واقعی خروجی‌های `Excel`, `CSV`, `GeoJSON` و ثبت در `AuditLog`) |

---

## ۴. مدیریت Migrationهای پایگاه داده (Alembic)

هرگونه تغییر در مدل‌های `backend/app/models/entities.py` باید دارای اسکریپت Migration باشد:

```bash
cd backend
# ایجاد Migration جدید
alembic revision --autogenerate -m "describe_schema_change"

# اعمال آخرین تغییرات
alembic upgrade head

# بازگشت یک مرحله به عقب
alembic downgrade -1
```

---

## ۵. پشتیبان‌گیری و بازیابی پایگاه داده در Docker (`NFR-06`)

در محیط استقرار با Docker Compose، اسکریپت‌های آماده پشتیبان‌گیری و بازیابی در مسیر `infra/scripts/` قرار دارند:

```bash
# تهیه نسخه پشتیبان فشرده (Custom Format) از PostGIS
bash infra/scripts/backup_db.sh ./backups

# بازیابی پایگاه داده از فایل پشتیبان
bash infra/scripts/restore_db.sh ./backups/zagros_oak_db_YYYYMMDD_HHMMSS.dump
```

---

## ۶. راهنمای توسعه و جایگزینی Adapterهای آتی

1. **افزودن شاخص طیفی جدید (مانند `NDRE` یا `EVI`)**:
   - مقدار جدید را به `MetricType` در `backend/app/models/enums.py` اضافه کنید.
   - تابع محاسبه ریاضی را در `backend/app/processing/indices.py` تعریف و در `resolve_record_metric_value` متصل نمایید.
2. **اتصال به درگاه داده خارجی (مانند Copernicus Data Space برای Sentinel-2)**:
   - یک ماژول Adapter جدید در `backend/app/processing/` ایجاد کنید که خروجی دانلودشده را از طریق تابع استاندارد `upload_and_validate_dataset` وارد خط لوله کنترل کیفیت و ثبت منشأ (`FR-024`) نماید.
