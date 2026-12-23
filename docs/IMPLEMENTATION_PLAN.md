# برنامه اجرایی توسعه محصول (Implementation Plan)
## سامانه تصمیم‌یار پایش تغییرات و اولویت‌بندی بازدید در جنگل‌های بلوط زاگرس (MVP)

---

## ۱. خلاصه هدف و اصول بنیادین معماری

این سند برنامه اجرایی ساخت نسخه اولیه قابل اجرا (**MVP**) از «ماژول تصمیم‌یار پایش تغییرات و اولویت‌بندی بازدید در جنگل‌های بلوط زاگرس» بر اساس سند مرجع **RFP & PRD نسخه ۱.۰** است.

### اصول غیرقابل‌مذاکره محصول
1. **پشتیبان تصمیم (Decision Support)، نه تشخیص قطعی**: خروجی تحلیل صرفاً هشدار مکانی-زمانی مبتنی بر تغییر شاخص نسبت به دوره مرجع است و به‌هیچ‌وجه تشخیص قطعی بیماری (مانند زغالی بلوط)، آفت (مانند سوسک چوب‌خوار) یا علت خشکیدگی معرفی نمی‌شود.
2. **استقلال سه لایه داده**: وضعیت الگوریتمی ناهنجاری (`algorithm_flag` و `priority_score`)، وضعیت گردش کار کارشناسی (`status` و `ReviewEvent`) و نتیجه بازدید میدانی (`FieldVisit`) در فیلدها و جداول مستقل ذخیره می‌شوند.
3. **قابلیت توضیح و بازتولید (Explainability & Reproducibility)**: هر خروجی تحلیل دارای منبع داده، بازه مرجع، بازه مقایسه، نام و نسخه روش (`method_version`)، تفکیک مؤلفه‌های امتیاز اولویت، شاخص کیفیت داده و فهرست صریح محدودیت‌ها است.
4. **شفافیت داده‌های نمایشی**: در نبود داده‌های رسمی مؤسسه، داده‌های نمونه پایلوت با پرچم `is_demo = true` و برچسب آشکار **«داده نمایشی / اعتبارسنجی‌نشده علمی (Demo / Not Validated)»** متمایز می‌شوند.

---

## ۲. معماری نهایی (Final Architecture)

معماری MVP به‌صورت **Modular Monolith + Background Worker** طراحی شده است تا ضمن سادگی استقرار و نگهداری، پردازش‌های مکانی و تحلیلی را خارج از چرخه درخواست همگام HTTP اجرا کند.

```mermaid
flowchart LR
    subgraph Client["کلاینت وب (React + TypeScript + RTL)"]
        UI["رابط کاربری فارسی RTL\n(Tailwind + TanStack Query + Leaflet)"]
    end

    subgraph Backend["لایه سرویس و پردازش (FastAPI + Python)"]
        API["FastAPI REST API\n(/api/v1 + RBAC + OpenAPI)"]
        SVC["Domain Services\n(Auth, Projects, Datasets, Workflow, Reports, Audit)"]
        GIS["GIS & Analysis Engine\n(CRS/Geom Validation, NDVI/NDMI, Baseline Rule v1)"]
        WRK["Background Worker\n(RQ / Redis Queue + Fallback Runner)"]
    end

    subgraph Storage["لایه ذخیره‌سازی"]
        PG[("PostgreSQL 16 + PostGIS 3.4\n(داده‌های ساختاری و هندسی SRID:4326)")]
        REDIS[("Redis 7\n(صف پردازش و وضعیت Job)")]
        FS[("Local Object Storage\n(ذخیره‌سازی امن فایل‌ها با کلید UUID)")]
    end

    UI <-->|"HTTPS / JSON / Multipart"| API
    API --> SVC
    SVC --> PG
    SVC --> FS
    SVC -->|"ثبت Job تحلیل"| REDIS
    WRK <--> REDIS
    WRK --> GIS
    GIS --> PG
    GIS --> FS
```

### تصمیم‌های کلیدی معماری
- **پشته Frontend**: `React 18`، `TypeScript 5`، `Vite 5`، `Tailwind CSS 3` (با فونت فارسی وزیرمتن و پشتیبانی کامل `dir="rtl"` و نمایش صحیح اعداد، کدها و مختصات LTR)، `React Router v6`، `TanStack Query v5`، `React Hook Form` + `Zod`، `Leaflet` + `React-Leaflet` برای نقشه تعاملی، و `Lucide React` برای آیکون‌های تخصصی.
- **پشته Backend**: `Python 3.11`، `FastAPI`، `Pydantic v2`، `SQLAlchemy 2.0`، `Alembic`، `GeoAlchemy2` + `Shapely` + `PyProj` برای هندسه و سیستم تصویر، `Rasterio` + `NumPy` برای محاسبه واقعی شاخص‌های طیفی (`NDVI` و `NDMI`) روی داده‌های رستری/باندی معتبر، و `OpenPyXL` برای ورود و خروج اکسل.
- **پردازش پس‌زمینه (Background Jobs)**: استفاده از `Redis` + `RQ (Redis Queue)` برای اجرای غیرهمگام `AnalysisRun`. همچنین یک Adapter اجرایی کنترل‌شده (`JobExecutorAdapter`) تعبیه می‌شود تا در محیط Docker از طریق Worker اختصاصی Redis اجرا شود و در محیط تست یا توسعه سبک بدون Redis نیز با همان قرارداد وضعیت Job (`queued` → `running` → `completed` / `failed` / `stopped_quality`) کار کند.
- **ذخیره‌سازی مکانی استاندارد**: تمامی هندسه‌ها در پایگاه داده PostgreSQL/PostGIS با `SRID=4326` (WGS84) ذخیره می‌شوند و در لایه دامنه پیش از ورود، اعتبارسنجی هندسی (`is_valid`) و بررسی/تبدیل CRS روی آن‌ها اعمال می‌گردد.

---

## ۳. ساختار پوشه‌های مخزن (Repository Structure)

```text
jangal/
├── backend/
│   ├── alembic/                    # اسکریپت‌های Migration پایگاه داده
│   │   └── versions/
│   ├── alembic.ini
│   ├── app/
│   │   ├── api/
│   │   │   ├── deps.py             # وابستگی‌های احراز هویت و کنترل نقش (RBAC)
│   │   │   └── v1/
│   │   │       ├── router.py       # تجمیع مسیرهای /api/v1
│   │   │       └── endpoints/      # auth, users, projects, areas, datasets, map, analyses, jobs, anomalies, visits, reports, dashboard, audit_logs
│   │   ├── core/
│   │   │   ├── config.py           # تنظیمات محیطی با Pydantic Settings
│   │   │   ├── security.py         # هش رمز عبور (bcrypt) و مدیریت JWT
│   │   │   └── exceptions.py       # مدیریت یکپارچه خطا بدون نشت اطلاعات حساس
│   │   ├── db/
│   │   │   ├── base.py             # Base مدل‌های SQLAlchemy
│   │   │   ├── session.py          # اتصال DB و مدیریت نشست
│   │   │   └── seed.py             # تولید کاربران اولیه و داده‌های نمونه پایلوت زاگرس (با پرچم Demo)
│   │   ├── models/                 # ۱۴ موجودیت اصلی مدل داده
│   │   ├── schemas/                # مدل‌های ورودی/خروجی Pydantic v2
│   │   ├── services/               # منطق کسب‌وکار مستقل از لایه HTTP
│   │   ├── processing/             # موتور GIS و تحلیل
│   │   │   ├── ingestion.py        # خوانش و پروفایل‌سازی فایل‌ها
│   │   │   ├── validation.py       # کنترل فرمت، فیلد، CRS، هندسه، تاریخ و قرنطینه
│   │   │   ├── indices.py          # محاسبه واقعی NDVI و NDMI
│   │   │   ├── anomaly_detector.py # مقایسه با خط مبنا و امتیازدهی شفاف اولویت
│   │   │   └── exports.py          # تولید خروجی‌های CSV، Excel و GeoJSON
│   │   ├── workers/
│   │   │   ├── queue.py            # Adapter صف Redis/RQ
│   │   │   └── tasks.py            # وظایف اجرای تحلیل در پس‌زمینه
│   │   └── main.py                 # نقطه ورود FastAPI و تنظیمات OpenAPI/CORS
│   ├── tests/                      # تست‌های واحد و یکپارچه (Pytest)
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── app/                    # Router، Providers، Layout سازمانی RTL
│   │   ├── components/
│   │   │   ├── ui/                 # اجزای پایه سازگار با RTL (Button, Badge, Modal, Table, StateViews)
│   │   │   ├── layout/             # Sidebar، Topbar، بنر هشدار پشتیبان تصمیم/داده نمایشی
│   │   │   └── map/                # اجزای Leaflet، کنترل لایه‌ها، راهنما (Legend)
│   │   ├── features/
│   │   │   ├── auth/               # صفحه ورود و مدیریت نشست
│   │   │   ├── dashboard/          # داشبورد آماری و نقشه خلاصه
│   │   │   ├── map/                # نقشه پایش، فیلتر زمانی/وضعیتی، همگام‌سازی نقشه و جدول
│   │   │   ├── projects/           # مدیریت پروژه، تعریف محدوده پایش و اتصال Dataset
│   │   │   ├── datasets/           # بارگذاری، فهرست، گزارش اعتبارسنجی و قرنطینه
│   │   │   ├── analyses/           # تعریف AnalysisRun و پایش صف پردازش (Job)
│   │   │   ├── anomalies/          # فهرست ناهنجاری‌ها، جزئیات شواهد و ثبت تصمیم کارشناسی
│   │   │   ├── visits/             # فرم ثبت بازدید میدانی و پیوست فایل/تصویر
│   │   │   ├── reports/            # گزارش‌های مدیریتی/کارشناسی و خروجی Excel/CSV
│   │   │   └── users/              # مدیریت کاربران، نقش‌ها و مشاهده Audit Log
│   │   ├── services/               # کلاینت Axios/Fetch و توابع API
│   │   ├── types/                  # تایپ‌های TypeScript منطبق با OpenAPI
│   │   └── utils/                  # قالب‌بندی تاریخ شمسی، اعداد فارسی، مختصات و برچسب وضعیت‌ها
│   ├── Dockerfile
│   ├── nginx.conf
│   ├── package.json
│   └── vite.config.ts
├── sample_data/                    # داده‌های نمونه پایلوت بلوط زاگرس (برچسب‌گذاری‌شده به‌عنوان Demo)
├── infra/
│   └── scripts/                    # اسکریپت‌های پشتیبان‌گیری و بازیابی دیتابیس
├── docs/
│   ├── IMPLEMENTATION_PLAN.md
│   ├── ARCHITECTURE.md
│   ├── API.md
│   ├── DATA_DICTIONARY.md
│   └── DEVELOPMENT_GUIDE.md
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

---

## ۴. ماژول‌های Backend و Frontend

### ۴.۱. ماژول‌های Backend
1. **Authentication (`auth`)**: ورود با نام کاربری و رمز عبور، صدور توکن JWT با زمان انقضا، بررسی فعال بودن کاربر (`is_active`)، خروج و ثبت رویداد ورود/خروج در `AuditLog`.
2. **Users & RBAC (`users`, `permissions`)**: مدیریت کاربران و اعمال ماتریس دسترسی برای ۴ نقش `admin`، `expert`، `data_manager` و `viewer`.
3. **Projects & Areas (`projects`, `areas`)**: CRUD پروژه (با حذف منطقی)، تعریف محدوده پایش با GeoJSON یا مختصات چندضلعی، محاسبه مساحت تقریبی به هکتار (`area_ha`) و اعتبارسنجی هندسی.
4. **File Management (`files`)**: کنترل پسوند، MIME، سقف حجم، محاسبه هش `SHA-256` برای تشخیص فایل تکراری، جلوگیری از Path Traversal، بررسی امن فایل‌های فشرده (`zip` برای Shapefile بدون مسیر مخرب یا Zip Bomb) و ذخیره با کلید UUID.
5. **Datasets & GIS Validation (`datasets`, `processing/validation`)**:
   - پشتیبانی کامل و اعتبارسنجی عمیق برای: **GeoJSON**، **CSV**، **Excel (.xlsx)**، **GeoTIFF (.tif/.tiff)** و **Shapefile (.zip)**.
   - پشتیبانی کنترل‌شده برای **GeoPackage (.gpkg)** (بررسی هدر SQLite/GPKG و استخراج جدول مکانی؛ در صورت نبود درایور باینری خاص، ثبت محدودیت شفاف بدون کرش).
   - قرنطینه خودکار (`quarantined`) برای داده‌های فاقد CRS مشخص، فاقد مختصات/زمان ضروری، یا دارای هندسه نامعتبر، همراه با گزارش خطای ردیف‌به‌ردیف/عارضه‌به‌عارضه (`FR-005`, `FR-006`).
6. **Analysis Runs & Background Jobs (`analyses`, `jobs`, `processing`)**:
   - ثبت پارامترها، دوره مرجع، دوره مقایسه، شاخص (`NDVI`, `NDMI`, `CANOPY_CHANGE`) و Datasetهای ورودی.
   - توقف ایمن یا برچسب کیفیت پایین در صورت ناکافی بودن کیفیت ورودی (مانند پوشش ابر بالا یا کمبود مشاهده معتبر - `AT-06`).
   - محاسبه واقعی فرمول‌های $NDVI = \frac{NIR - Red}{NIR + Red}$ و $NDMI = \frac{NIR - SWIR}{NIR + SWIR}$ هنگام وجود باندها/ستون‌های طیفی معتبر، مقایسه با خط مبنا، تولید پلیگون/نقطه ناهنجاری و امتیازدهی شفاف اولویت.
7. **Anomalies & Expert Workflow (`anomalies`, `reviews`)**:
   - پیاده‌سازی ماشین حالت (State Machine) رسمی گردش کار با ۷ وضعیت: `new`، `under_review`، `needs_field_visit`، `field_visit_completed`، `approved`، `rejected`، `closed` و ثبت تغییر در `ReviewEvent` و `AuditLog`.
8. **Field Visits & Attachments (`visits`, `attachments`)**: ثبت مستقل مشاهدات میدانی، وضعیت پوشش تاج، شدت مشاهده‌شده، هندسه محل بازدید و بارگذاری تصویر یا سند پیوست.
9. **Reports & Audit Logs (`reports`, `audit_logs`)**: تولید گزارش‌های خلاصه پروژه، ناهنجاری‌ها، وضعیت بررسی‌ها و بازدیدهای میدانی به‌همراه خروجی قابل دانلود `CSV` و `Excel (.xlsx)` با درج منبع، دوره و محدودیت‌های تحلیل (`AT-10`).

### ۴.۲. صفحات و ماژول‌های Frontend
1. `/login`: صفحه ورود سازمانی با اعتبارسنجی Zod و پیام خطای غیرحساس.
2. `/dashboard`: شاخص‌های کلیدی عملکردی (KPI) از API واقعی، آخرین فعالیت‌ها، وضعیت پردازش‌های اخیر و نقشه خلاصه محدوده‌ها.
3. `/map`: نقشه پایش تخصصی با کنترل لایه‌ها (محدوده‌ها، قطعات نمونه، ناهنجاری‌ها، لایه‌های تحلیل)، راهنمای بصری و متنی (Legend)، فیلتر بازه زمانی و وضعیت، پنل جزئیات عارضه و **همگام‌سازی دوطرفه انتخاب بین نقشه و جدول پایین/کناری**.
4. `/projects`: مدیریت پروژه‌ها، تعریف محدوده پایش روی نقشه یا با ورود GeoJSON، و اتصال Datasetها به پروژه.
5. `/datasets` و `/datasets/:id`: بارگذاری فایل، نمایش وضعیت اعتبارسنجی/قرنطینه، CRS، محدوده مکانی (BBox) و جدول خطاهای ردیف/عارضه.
6. `/analyses`: ایجاد تحلیل جدید (انتخاب پروژه، محدوده، Datasetهای معتبر، شاخص، دوره مرجع و مقایسه) و پایش زنده وضعیت Jobها.
7. `/anomalies`: جدول پیشرفته ناهنجاری‌ها با جست‌وجو، فیلتر چندگانه، مرتب‌سازی بر اساس امتیاز اولویت/تغییر/تاریخ و صفحه‌بندی سرور-ساید.
8. `/anomalies/:id`: صفحه اختصاصی تصمیم‌یار برای هر ناهنجاری شامل نقشه موقعیت، نمودار مقایسه زمانی/سری زمانی، تفکیک مؤلفه‌های امتیاز اولویت، کیفیت داده، روش و محدودیت‌های تحلیل، پنل اقدام کارشناسی، یادداشت داخلی و تاریخچه کامل بررسی و بازدید.
9. `/visits`: فهرست بازدیدهای میدانی و فرم ثبت بازدید جدید (همراه با مختصات و بارگذاری پیوست).
10. `/reports`: پیش‌نمایش چهار گزارش اصلی و دریافت خروجی `Excel` و `CSV`.
11. `/users`: مدیریت کاربران، تعیین نقش، فعال/غیرفعال‌سازی و تب مشاهده رویدادهای `Audit Log` (ویژه مدیر سامانه).

*تمامی صفحات دارای ۴ حالت استاندارد `Loading`، `Empty State`، `Error State` (با دکمه تلاش مجدد) و `Success State` هستند.*

---

## ۵. مدل داده (Data Model)

۱۴ موجودیت اصلی منطبق بر بخش ۶-۱ سند PRD و بخش ۷ دستور توسعه:

| ردیف | موجودیت | جدول | کلیدهای خارجی و شاخص‌های کلیدی | توضیح |
|---|---|---|---|---|
| ۱ | `User` | `users` | `ix_users_username` (Unique), `ix_users_role` | کاربران و نقش‌های ۴گانه |
| ۲ | `Project` | `projects` | `created_by_id -> users.id`, `ix_projects_status` | پروژه‌های پایش (با حذف منطقی `deleted_at`) |
| ۳ | `Area` | `areas` | `project_id -> projects.id`, Spatial Index روی `geom` | محدوده‌های پایش با `SRID=4326` و مساحت `area_ha` |
| ۴ | `DataFile` | `data_files` | `uploaded_by_id -> users.id`, `ix_data_files_checksum` | فراداده فایل فیزیکی با کلید ذخیره‌سازی UUID |
| ۵ | `Dataset` | `datasets` | `project_id`, `area_id`, `file_id`, `ix_datasets_status` | مجموعه داده مکانی/جدولی و گزارش اعتبارسنجی |
| ۶ | `SamplePlot` | `sample_plots` | `project_id`, `area_id`, `dataset_id`, Spatial Index | قطعات نمونه پایش زمینی (`SRID=4326`) |
| ۷ | `FieldObservation` | `field_observations` | `plot_id -> sample_plots.id` | مشاهدات پایه تاج‌پوشش در قطعات نمونه |
| ۸ | `AnalysisRun` | `analysis_runs` | `project_id`, `area_id`, `ix_analysis_runs_job_id` | اجرای تحلیل، نسخه روش، پارامترها و وضعیت Job |
| ۹ | `AnalysisLayer` | `analysis_layers` | `analysis_run_id`, `file_id` | لایه‌های خروجی برداری/رستری تحلیل |
| ۱۰ | `Anomaly` | `anomalies` | `analysis_run_id`, `project_id`, `area_id`, `ix_anomalies_status_priority` | ناهنجاری شناسایی‌شده با تفکیک وضعیت الگوریتم و کارشناس |
| ۱۱ | `ReviewEvent` | `review_events` | `anomaly_id -> anomalies.id`, `actor_id -> users.id` | تاریخچه تغییرناپذیر اقدامات و تصمیم‌های کارشناسی |
| ۱۲ | `FieldVisit` | `field_visits` | `anomaly_id -> anomalies.id`, `observer_id -> users.id` | نتایج مستقل بازدید میدانی و مختصات بازدید |
| ۱۳ | `Attachment` | `attachments` | `file_id -> data_files.id`, `(owner_type, owner_id)` | پیوست‌های تصویری و مستندات بازدید/ناهنجاری |
| ۱۴ | `AuditLog` | `audit_logs` | `actor_id -> users.id`, `ix_audit_logs_timestamp_action` | ثبت ممیزی عملیات حساس امنیتی و کسب‌وکار |

---

## ۶. فهرست APIهای مورد نیاز (`/api/v1`)

| گروه | متد و مسیر | شرح عملکرد | نقش‌های مجاز |
|---|---|---|---|
| **Auth** | `POST /api/v1/auth/login` | احراز هویت و دریافت توکن دسترسی JWT | عمومی |
| **Auth** | `POST /api/v1/auth/logout` | ثبت خروج کاربر در Audit Log | همه کاربران فعال |
| **Users** | `GET /api/v1/users/me` | دریافت مشخصات و نقش کاربر جاری | همه کاربران فعال |
| **Users** | `GET /api/v1/users` | فهرست کاربران سامانه | `admin` |
| **Users** | `POST /api/v1/users` | ایجاد کاربر جدید و تخصیص نقش | `admin` |
| **Users** | `PATCH /api/v1/users/{id}` | ویرایش نام، نقش، رمز یا وضعیت فعال/غیرفعال | `admin` |
| **Dashboard** | `GET /api/v1/dashboard/summary` | آمار کلان، آخرین فعالیت‌ها، Jobها و نقشه خلاصه | همه کاربران فعال |
| **Projects** | `GET /api/v1/projects` | فهرست پروژه‌ها همراه با شمارنده محدوده و داده | همه کاربران فعال |
| **Projects** | `POST /api/v1/projects` | ایجاد پروژه جدید | `admin`, `expert`, `data_manager` |
| **Projects** | `GET /api/v1/projects/{id}` | جزئیات پروژه، محدوده‌ها و Datasetهای متصل | همه کاربران فعال |
| **Projects** | `PATCH /api/v1/projects/{id}` | ویرایش مشخصات یا وضعیت پروژه | `admin`, `expert`, `data_manager` |
| **Areas** | `GET /api/v1/projects/{id}/areas` | فهرست محدوده‌های پایش یک پروژه (GeoJSON) | همه کاربران فعال |
| **Areas** | `POST /api/v1/projects/{id}/areas` | تعریف محدوده پایش جدید و اعتبارسنجی هندسی | `admin`, `expert`, `data_manager` |
| **Datasets** | `GET /api/v1/datasets` | فهرست Datasetها با فیلتر پروژه، نوع و وضعیت | همه کاربران فعال |
| **Datasets** | `POST /api/v1/datasets` | بارگذاری فایل، ثبت فراداده و اعتبارسنجی اولیه | `admin`, `data_manager`, `expert` |
| **Datasets** | `GET /api/v1/datasets/{id}` | جزئیات Dataset، CRS، BBox و گزارش خطاها | همه کاربران فعال |
| **Datasets** | `POST /api/v1/datasets/{id}/validate` | اجرای مجدد اعتبارسنجی ساختاری و مکانی | `admin`, `data_manager` |
| **Datasets** | `PATCH /api/v1/datasets/{id}` | اتصال/تغییر پروژه و محدوده Dataset | `admin`, `data_manager` |
| **Map** | `GET /api/v1/map/layers` | دریافت لایه‌های مکانی، قطعات نمونه و ناهنجاری‌ها با فیلتر | همه کاربران فعال |
| **Analyses** | `GET /api/v1/analyses` | فهرست اجراهای تحلیل (`AnalysisRun`) | همه کاربران فعال |
| **Analyses** | `POST /api/v1/analyses` | ایجاد تحلیل جدید و ارسال به صف پردازش (Job) | `admin`, `expert`, `data_manager` |
| **Analyses** | `GET /api/v1/analyses/{id}` | جزئیات تحلیل، لایه‌های خروجی و خلاصه نتایج | همه کاربران فعال |
| **Jobs** | `GET /api/v1/jobs/{job_id}` | دریافت وضعیت، درصد پیشرفت، مرحله و خطای Job | همه کاربران فعال |
| **Anomalies** | `GET /api/v1/anomalies` | فهرست ناهنجاری‌ها با جست‌وجو، فیلتر، مرتب‌سازی و صفحه‌بندی | همه کاربران فعال |
| **Anomalies** | `GET /api/v1/anomalies/{id}` | جزئیات کامل ناهنجاری، شواهد، تاریخچه و بازدیدها | همه کاربران فعال |
| **Anomalies** | `POST /api/v1/anomalies/{id}/reviews` | ثبت تصمیم کارشناسی و تغییر وضعیت گردش کار | `admin`, `expert` |
| **Visits** | `GET /api/v1/visits` | فهرست بازدیدهای میدانی ثبت‌شده | همه کاربران فعال |
| **Visits** | `POST /api/v1/anomalies/{id}/visits` | ثبت بازدید میدانی جدید برای یک ناهنجاری | `admin`, `expert` |
| **Visits** | `POST /api/v1/visits/{id}/attachments` | بارگذاری تصویر یا سند پیوست برای بازدید میدانی | `admin`, `expert` |
| **Files** | `GET /api/v1/files/{id}/download` | دانلود امن فایل/پیوست با کنترل دسترسی | همه کاربران فعال |
| **Reports** | `GET /api/v1/reports/summary` | داده‌های ۴ گزارش اصلی با فیلتر پروژه و بازه | همه کاربران فعال |
| **Reports** | `POST /api/v1/reports/exports` | تولید و دانلود فایل خروجی `CSV` یا `Excel` | همه کاربران فعال |
| **Audit** | `GET /api/v1/audit-logs` | مشاهده سیاهه ممیزی عملیات سامانه | `admin` |

---

## ۷. مراحل توسعه و معیارهای تکمیل هر مرحله

### مرحله اول: اسکلت و زیرساخت
- **اقلام**: راه‌اندازی Git، ساختار پوشه‌ها، `.env.example`، `docker-compose.yml` (شامل `db` با PostGIS، `redis`، `backend`، `worker`، `frontend`)، اسکلت FastAPI با Endpoint سلامت (`/api/v1/health`) و اسکلت React + Vite + Tailwind RTL.
- **معیار تکمیل**: بالا آمدن بدون خطای ساختار Backend و Frontend و برقراری اتصال پایگاه داده و تنظیمات محیطی.

### مرحله دوم: هسته سامانه و مدل داده
- **اقلام**: پیاده‌سازی کامل ۱۴ مدل SQLAlchemy، اسکریپت Migration اولیه با Alembic، احراز هویت JWT + هش رمز عبور، کنترل دسترسی نقش‌محور (RBAC)، مدیریت کاربران، مدیریت پروژه و محدوده مکانی (`Area`) و اسکریپت Seed داده‌های پایه.
- **معیار تکمیل**: پاس شدن تست‌های Authentication (`AT-01`)، کنترل دسترسی نقش‌ها (`AT-02`) و CRUD پروژه و محدوده.

### مرحله سوم: مدیریت داده و اعتبارسنجی مکانی
- **اقلام**: سرویس ذخیره‌سازی امن فایل، بارگذاری Dataset، پروفایل‌سازی و اعتبارسنجی GeoJSON، CSV، Excel، GeoTIFF، Shapefile (zip) و کنترل GeoPackage، استخراج CRS و Extent، قرنطینه ورودی‌های معیوب با گزارش خطای ردیف/عارضه، و صفحات مدیریت و جزئیات داده در Frontend.
- **معیار تکمیل**: پاس شدن تست‌های بارگذاری معتبر (`AT-03`) و قرنطینه ورودی نامعتبر/فاقد CRS (`AT-04`).

### مرحله چهارم: نقشه پایش و موتور تحلیل / Job پس‌زمینه
- **اقلام**: موتور محاسبه شاخص‌های `NDVI` و `NDMI` و تحلیل تغییر نسبت به دوره مرجع، فرمول امتیازدهی اولویت قابل تنظیم، کنترل کیفیت داده و پوشش ابر، اجرای غیرهمگام از طریق Job، تولید لایه‌های خروجی و ناهنجاری‌ها، صفحه مدیریت تحلیل‌ها و صفحه نقشه پایش با همگام‌سازی نقشه و جدول.
- **معیار تکمیل**: پاس شدن تست‌های ایجاد تحلیل و پیگیری Job (`AT-05`)، کنترل کیفیت داده (`AT-06`)، نمایش ناهنجاری با شواهد و محدودیت (`AT-07`) و قابلیت بازتولید (`AT-11`).

### مرحله پنجم: گردش کار کارشناسی و بازدید میدانی
- **اقلام**: ماشین حالت گردش کار ۷ مرحله‌ای ناهنجاری، ثبت `ReviewEvent`، ثبت یادداشت، ارجاع به بازدید، ثبت `FieldVisit` مستقل با مختصات و پیوست فایل، و صفحات فهرست ناهنجاری‌ها، جزئیات ناهنجاری و ثبت بازدید میدانی در Frontend.
- **معیار تکمیل**: پاس شدن تست‌های چرخه گردش کار و ماندگاری تاریخچه (`AT-08`) و ثبت بازدید و پیوست (`AT-09`).

### مرحله ششم: تکمیل MVP، گزارش‌ها، ممیزی، تست و مستندات
- **اقلام**: داشبورد اصلی متصل به API، چهار گزارش اصلی با خروجی واقعی Excel/CSV، صفحه مدیریت کاربران و مشاهده Audit Log، بازبینی کامل UI/UX و حالت‌های ۴گانه صفحات، اجرای کامل مجموعه تست‌های Backend و بیلد Frontend، اسکریپت پشتیبان‌گیری DB، تست اجرای Docker Compose و تکمیل مستندات (`README.md`, `ARCHITECTURE.md`, `API.md`, `DATA_DICTIONARY.md`, `DEVELOPMENT_GUIDE.md`).
- **معیار تکمیل**: پاس شدن تست‌های گزارش‌گیری (`AT-10`)، استقرار پاک (`AT-12`) و قبولی تمامی تست‌های خودکار.

---

## ۸. وابستگی‌های فنی، ریسک‌ها و فرضیات موقت ثبت‌شده (Open Decisions)

بر اساس جدول بخش ۱۰-۱ سند RFP/PRD (`OD-01` تا `OD-10`)، موارد زیر ابهام غیرمسدودکننده محسوب می‌شوند و برای اجرای MVP با فرض موقت، شفاف و قابل پیکربندی پیاده‌سازی شده‌اند:

| کد تصمیم باز | موضوع در PRD | فرض مهندسی موقت در MVP | نحوه جداسازی و پیکربندی |
|---|---|---|---|
| **OD-01** | محدوده پایلوت و مرز رسمی | تعریف یک محدوده نمونه نمایشی در زاگرس میانی (پایلوت نمایشی جنگل‌های بلوط ایلام/لرستان) با برچسب `is_demo=true` و `is_official_boundary=false`. | امکان بارگذاری مرز رسمی GeoJSON/Shapefile توسط مدیر داده در هر زمان از طریق UI/API. |
| **OD-02** | نمونه داده واقعی مؤسسه | ارائه مجموعه داده‌های نمونه استاندارد (GeoJSON قطعات نمونه، مشاهدات طیفی CSV/GeoJSON و رستر نمونه GeoTIFF دو بانده برای تست واقعی فرمول NDVI/NDMI) با برچسب صریح **«داده نمایشی»**. | خط لوله ورود داده مستقل از داده نمونه است و فایل‌های واقعی کارفرما را مستقیماً می‌پذیرد. |
| **OD-03 & OD-04** | تعریف کارشناسی طبقات شدت و فصل مقایسه | استفاده از آستانه‌های پایه قابل تنظیم در پارامترهای `AnalysisRun` (مثلاً افت بیش از `0.12-` در NDVI/NDMI نسبت به همان فصل در دوره مرجع به‌عنوان هشدار اولیه). | آستانه‌ها و وزن‌های امتیاز اولویت در `params_json` هر تحلیل قابل تغییر توسط کارشناس هستند. |
| **OD-05** | منبع تصویر Sentinel-2 | طراحی `DataSourceAdapter` به‌گونه‌ای که در MVP فایل‌های بارگذاری‌شده محلی (خروجی‌های آماده Sentinel-2 یا جدول شاخص‌های استخراج‌شده) را پردازش کند و بدون مجوز به سرویس ابری خارجی متصل نشود. | کلاس پایه Adapter برای اتصال آتی به Copernicus Data Space در صورت تصویب مؤسسه آماده است. |
| **OD-06 & OD-09** | محدودیت شبکه و استقرار داخلی | عدم وابستگی به سرویس‌های AI یا API ابری محرمانه؛ فونت فارسی به‌صورت بسته محلی/قابل میزبانی داخلی و نقشه پایه با قابلیت تغییر URL تایل‌سرور از طریق متغیر محیطی (`VITE_MAP_TILE_URL`). | پیکربندی کامل از طریق `.env`. |
| **OD-07** | نقش‌ها و گردش تأیید | پیاده‌سازی ۴ نقش استاندارد (`admin`, `expert`, `data_manager`, `viewer`) و چرخه ۷ وضعیتی جدول صفحه ۹ PRD. | ماتریس مجوزها در یک ماژول متمرکز (`app/api/deps.py`) متمرکز شده است. |
| **OD-08** | قالب گزارش رسمی | تولید ۴ گزارش استاندارد کارشناسی و مدیریتی با درج خودکار نام پروژه، بازه، منبع داده، نسخه روش و سلب مسئولیت علمی در خروجی‌های `Excel` و `CSV`. | قابل توسعه به قالب PDF رسمی پس از ابلاغ سربرگ مؤسسه. |
