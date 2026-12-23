# سند معماری سامانه (Architecture Document)
## سامانه تصمیم‌یار پایش زوال بلوط زاگرس

---

## ۱. نمای کلی و سبک معماری

بر اساس بخش ۵ سند RFP/PRD، معماری نسخه MVP به‌صورت **Modular Monolith با Worker پردازش پس‌زمینه مجزا** طراحی شده است. این الگو از پیچیدگی زودهنگام Microserviceها پرهیز می‌کند و در عین حال مرزهای دامنه، امنیت، ذخیره‌سازی مکانی و پردازش‌های زمان‌بر GIS را کاملاً تفکیک می‌نماید.

```mermaid
flowchart TB
    Browser["مرورگر کارشناس (React 18 + TypeScript + Leaflet RTL)"]
    Nginx["Nginx Reverse Proxy (:3000)"]
    FastAPI["FastAPI Application (:8000)\nRoutes -> Services -> Models"]
    Worker["RQ Background Worker\n(app.workers.run_worker)"]
    PostGIS[("PostgreSQL 16 + PostGIS 3.4\nSRID: 4326 + GIST Indexes")]
    Redis[("Redis 7.2\nJob Queue")]
    Storage[("Local UUID File Storage\n/app/storage")]

    Browser --> Nginx
    Nginx -->|"/api/v1/*"| FastAPI
    FastAPI --> PostGIS
    FastAPI --> Storage
    FastAPI -->|"Enqueue Job"| Redis
    Redis --> Worker
    Worker --> PostGIS
    Worker --> Storage
```

---

## ۲. تفکیک لایه‌ها در Backend

کد منبع Backend در پوشه `backend/app/` به لایه‌های زیر تفکیک شده است تا هیچ منطق کسب‌وکاری در Routeها انباشته نشود:

1. **`api/` (لایه ارائه و کنترل دسترسی HTTP)**:
   - `api/deps.py`: استخراج و اعتبارسنجی توکن JWT، بررسی فعال بودن کاربر در لحظه درخواست (`user.is_active`) و وابستگی `require_roles(...)` برای اعمال سخت‌گیرانه RBAC سمت سرور.
   - `api/v1/endpoints/`: کنترلرهای سبک که صرفاً ورودی/خروجی را با Schema تطبیق داده و سرویس مربوطه را فراخوانی می‌کنند.
2. **`schemas/` (قراردادهای داده Pydantic v2)**:
   - اعتبارسنجی دقیق مقادیر ورودی، محدوده اعداد، فرمت رشته‌ها و شکل پاسخ‌های JSON مطابق با استاندارد OpenAPI 3.1.
3. **`services/` (منطق کسب‌وکار و قوانین دامنه)**:
   - `auth_service.py`، `user_service.py`، `project_service.py`، `file_service.py`، `dataset_service.py`، `analysis_service.py`، `map_service.py`، `anomaly_service.py`، `dashboard_report_service.py` و `audit_service.py`.
   - ماشین حالت (State Machine) گردش کار کارشناسی در `anomaly_service.py` پیاده‌سازی شده و گذارهای نامعتبر را با کد خطای `INVALID_WORKFLOW_TRANSITION` مسدود می‌کند.
4. **`processing/` (موتور GIS، کنترل کیفیت و تحلیل شاخص‌ها)**:
   - `validation.py`: پروفایل‌سازی فرمت‌های `GeoJSON`، `CSV`، `Excel`، `GeoTIFF`، `Shapefile (.zip)` و `GeoPackage (.gpkg)`، بررسی و تبدیل CRS به `EPSG:4326` و قرنطینه داده‌های ناقص.
   - `indices.py`: فرمول‌های استاندارد سنجش‌ازدور برای محاسبه `NDVI` و `NDMI`.
   - `anomaly_detector.py`: مقایسه دوره بررسی با خط مبنا، فیلتر پوشش ابر و محاسبه شفاف امتیاز اولویت بر اساس وزن‌های قابل تنظیم.
   - `exports.py`: تولید خروجی‌های `Excel (.xlsx)` راست‌به‌چپ، `CSV (UTF-8 BOM)` و `GeoJSON`.
5. **`models/` و `db/` (لایه پایداری و سازگاری مکانی)**:
   - `db/spatial.py`: پیاده‌سازی تایپ ترکیبی `SpatialGeometry` که در PostgreSQL از ستون بومی `geometry(TYPE, 4326)` همراه با توابع `ST_SetSRID(ST_GeomFromGeoJSON(...), 4326)`، `ST_AsGeoJSON(...)` و شاخص مکانی `GIST` استفاده می‌کند و در محیط تست سبک بدون نیاز به تغییر کد دامنه با SQLite نیز سازگار است.
6. **`workers/` (پردازش غیرهمگام)**:
   - `queue.py`: الگوی Adapter برای ارسال Job به صف `Redis/RQ` با قابلیت جایگزینی خودکار به `BackgroundTasks` یا اجرای همگام (`inline`) بر اساس متغیر `JOB_EXECUTION_MODE`.

---

## ۳. معماری Frontend و اصول UX تخصصی

1. **راست‌چین واقعی (True RTL) و خوانایی داده‌های فنی**:
   - کل سند HTML با `lang="fa" dir="rtl"` و فونت محلی `Vazirmatn` پیکربندی شده است.
   - کلاس استاندارد `.ltr-num` (`direction: ltr; unicode-bidi: isolate`) روی تمامی مختصات جغرافیایی، کدهای EPSG، شناسه‌های فنی (`anom_000001`, `run_000001`) و مقادیر منفی شاخص‌ها اعمال شده تا ترتیب علامت منفی و ممیز اعشار هرگز به هم نریزد (الزام بخش ۴-۲ PRD).
2. **همگام‌سازی نقشه و جدول**:
   - در `MonitoringMapPage` وضعیت انتخاب عارضه (`selected`) بین لایه‌های `React-Leaflet`، جدول پایین صفحه و پنل بازرسی سمت چپ مشترک است و انتخاب هر ردیف جدول به‌طور خودکار نقشه را با `fitBounds` روی آن عارضه متمرکز می‌کند.
3. **عدم اتکا به رنگ به‌تنهایی**:
   - تمامی وضعیت‌ها، کیفیت داده و طبقات اولویت علاوه بر رنگ و خط‌چین، دارای برچسب متنی فارسی، امتیاز عددی و راهنمای نقشه (Legend) هستند.

---

## ۴. معماری امنیت و ممیزی

- **رمزنگاری و نشست**: هش یک‌طرفه رمز عبور با `bcrypt` (۱۲ دور Salt) و توکن `HS256 JWT` با زمان انقضای قابل تنظیم.
- **حفاظت در برابر Brute-Force**: محدودکننده نرخ تلاش ورود (`LoginRateLimiter`) بر حسب ترکیب IP و نام کاربری.
- **امنیت فایل**:
  - عدم اعتماد به نام فایل کاربر؛ ذخیره صرفاً با نام داخلی `UUID` در پوشه ایزوله خارج از کد منبع و بررسی `Path.is_relative_to`.
  - اسکن محتوای فایل‌های `.zip` پیش از بازگشایی جهت مسدودسازی مسیرهای `..` (`Zip Slip`)، سقف تعداد فایل و سقف حجم بازشده (`Zip Bomb`).
- **سیاهه ممیزی (`AuditLog`)**: ثبت خودکار رویدادهای ورود موفق/ناموفق، خروج، تغییرات کاربران و نقش‌ها، ایجاد پروژه/محدوده، بارگذاری داده، اجرای تحلیل، تصمیم‌های کارشناسی، ثبت بازدید و خروجی‌گیری گزارش‌ها، همراه با پالایش خودکار کلیدهای حساس (`password`, `token`, `secret`).
