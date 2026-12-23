# فرهنگ داده (Data Dictionary)
## سامانه تصمیم‌یار پایش زوال بلوط زاگرس

تمامی جداول در پایگاه داده **PostgreSQL + PostGIS** با کدگذاری `UTF-8`، زمان‌های استاندارد `TIMESTAMPTZ (UTC)` و هندسه‌های مکانی با سیستم تصویر استاندارد **`EPSG:4326` (WGS84)** نگهداری می‌شوند.

---

## ۱. جدول `users` (کاربران)
| ستون | نوع داده | محدودیت | شرح |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | شناسه یکتای کاربر |
| `username` | `VARCHAR(64)` | `UNIQUE, NOT NULL` | نام کاربری ورود |
| `email` | `VARCHAR(128)` | `UNIQUE, NULL` | پست الکترونیکی سازمانی |
| `password_hash` | `VARCHAR(255)` | `NOT NULL` | هش رمز عبور (`bcrypt`) |
| `full_name` | `VARCHAR(128)` | `NOT NULL` | نام و نام خانوادگی کارشناس |
| `role` | `VARCHAR(32)` | `NOT NULL` | نقش: `admin`, `expert`, `data_manager`, `viewer` |
| `is_active` | `BOOLEAN` | `NOT NULL` | وضعیت فعال بودن حساب |
| `last_login_at` | `TIMESTAMPTZ` | `NULL` | زمان آخرین ورود موفق |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | زمان ایجاد و آخرین ویرایش |

## ۲. جدول `projects` (پروژه‌های پایش)
| ستون | نوع داده | محدودیت | شرح |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | شناسه پروژه |
| `code` | `VARCHAR(32)` | `UNIQUE, NOT NULL` | کد یکتای پروژه (مثلاً `PRJ-DALAB-01`) |
| `name` | `VARCHAR(180)` | `NOT NULL` | عنوان پروژه پایلوت |
| `region_name` | `VARCHAR(120)` | `NULL` | نام استان / منطقه رویشی |
| `description` | `TEXT` | `NULL` | شرح و اهداف پروژه |
| `status` | `VARCHAR(32)` | `NOT NULL` | `active`, `draft`, `archived` |
| `is_demo` | `BOOLEAN` | `NOT NULL` | پرچم تفکیک داده نمایشی از داده عملیاتی |
| `created_by_id` | `INTEGER` | `FK -> users.id` | کاربر ایجادکننده |
| `deleted_at` | `TIMESTAMPTZ` | `NULL` | زمان حذف منطقی (Soft Delete) |

## ۳. جدول `areas` (محدوده‌های پایش)
| ستون | نوع داده | محدودیت | شرح |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | شناسه محدوده |
| `project_id` | `INTEGER` | `FK -> projects.id` | پروژه مرتبط |
| `name` | `VARCHAR(160)` | `NOT NULL` | نام محدوده/زون |
| `geom` | `geometry(GEOMETRY, 4326)` | `NOT NULL, GIST` | هندسه چندضلعی محدوده در PostGIS |
| `crs` | `VARCHAR(32)` | `DEFAULT 'EPSG:4326'` | سیستم تصویر استانداردشده |
| `area_ha` | `FLOAT` | `NOT NULL` | مساحت ژئودزیک بر حسب هکتار |
| `bbox_json` | `JSON` | `NULL` | مستطیل دربرگیرنده `[minLon, minLat, maxLon, maxLat]` |
| `is_official_boundary` | `BOOLEAN` | `NOT NULL` | آیا مرز رسمی ابلاغی مؤسسه است؟ |
| `is_demo` | `BOOLEAN` | `NOT NULL` | پرچم داده نمایشی |

## ۴. جدول `data_files` (فراداده فایل‌های فیزیکی)
| ستون | نوع داده | محدودیت | شرح |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | شناسه فایل |
| `original_name` | `VARCHAR(255)` | `NOT NULL` | نام فایل پاک‌سازی‌شده هنگام بارگذاری |
| `storage_key` | `VARCHAR(255)` | `UNIQUE, NOT NULL` | کلید داخلی `UUID.ext` روی دیسک |
| `mime_type` | `VARCHAR(120)` | `NOT NULL` | نوع MIME |
| `extension` | `VARCHAR(24)` | `NOT NULL` | پسوند فایل |
| `size_bytes` | `BIGINT` | `NOT NULL` | حجم فایل به بایت |
| `checksum_sha256` | `VARCHAR(64)` | `INDEX, NOT NULL` | هش `SHA-256` برای کنترل یکپارچگی و تکرار |

## ۵. جدول `datasets` (مجموعه داده‌های پایش)
| ستون | نوع داده | محدودیت | شرح |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | شناسه مجموعه داده |
| `code` | `VARCHAR(40)` | `UNIQUE, NOT NULL` | کد یکتا (`DS-...`) |
| `project_id` / `area_id` | `INTEGER` | `FK NULL` | پروژه و محدوده مرتبط |
| `dataset_type` | `VARCHAR(32)` | `NOT NULL` | `vector`, `raster`, `tabular`, `field_samples` |
| `file_format` | `VARCHAR(32)` | `NOT NULL` | `geojson`, `csv`, `excel`, `geotiff`, `shapefile`, `geopackage` |
| `source` | `VARCHAR(160)` | `NOT NULL` | منبع داده (مثلاً `Sentinel-2 L2A`) |
| `period_label` | `VARCHAR(64)` | `NULL` | برچسب دوره زمانی |
| `file_id` | `INTEGER` | `FK -> data_files.id` | ارجاع به فایل خام |
| `crs` | `VARCHAR(64)` | `NULL` | سیستم تصویر استخراج‌شده |
| `validation_status` | `VARCHAR(32)` | `INDEX, NOT NULL` | `pending`, `valid`, `quarantined`, `invalid`, `unsupported_partial` |
| `quality_level` | `VARCHAR(32)` | `NOT NULL` | `high`, `medium`, `low`, `insufficient`, `unknown` |
| `validation_errors_json` | `JSON` | `NOT NULL` | آرایه خطاها با شماره ردیف/عارضه و کد خطا |
| `metadata_json` | `JSON` | `NOT NULL` | ابعاد، باندها، ستون‌ها و هشدارها |

## ۶. جداول `sample_plots` و `field_observations` (قطعات نمونه و مشاهدات پایه)
- **`sample_plots`**: نگهداری قطعات نمونه مرجع زمینی شامل `plot_code`، هندسه نقطه‌ای `geom` (`POINT, 4326`)، `species` (گونه غالب)، `elevation_m` و `observed_at`.
- **`field_observations`**: مشاهدات ثبت‌شده برای هر قطعه نمونه شامل `canopy_condition`، `severity`، `crown_cover_percent` و `notes`.

## ۷. جداول `analysis_runs` و `analysis_layers` (اجراهای تحلیل و لایه‌های خروجی)
- **`analysis_runs`**: ثبت کامل پارامترهای بازتولید تحلیل شامل `code` (`run_000001`)، `job_id`، `metric` (`NDVI`, `NDMI`, `CANOPY_CHANGE`)، `baseline_period`، `comparison_period`، `method`، `version` (`baseline-rule-v1`)، `input_dataset_ids_json`، `params_json`، وضعیت پردازش `status` (`queued`, `running`, `completed`, `stopped_quality`, `failed`)، `progress_percent` و `summary_json`.
- **`analysis_layers`**: لایه‌های مکانی تولیدشده توسط هر اجرای تحلیل (`anomaly_vector`, `raster_output`).

## ۸. جدول `anomalies` (ناهنجاری‌های مکانی-زمانی)
| ستون | نوع داده | محدودیت | شرح |
|---|---|---|---|
| `id` | `INTEGER` | `PK` | شناسه ناهنجاری |
| `code` | `VARCHAR(40)` | `UNIQUE, NOT NULL` | کد قابل ارجاع (`anom_000001_...`) |
| `analysis_run_id` | `INTEGER` | `FK -> analysis_runs.id` | تحلیل تولیدکننده |
| `geom` | `geometry(GEOMETRY, 4326)` | `NOT NULL, GIST` | هندسه پهنه ناهنجاری |
| `metric` | `VARCHAR(32)` | `NOT NULL` | شاخص مورد مقایسه |
| `baseline_value` / `comparison_value` | `FLOAT` | `NOT NULL` | مقدار دوره مرجع و دوره بررسی |
| `change_value` | `FLOAT` | `NOT NULL` | میزان تغییر شاخص |
| `algorithm_signal` | `VARCHAR(48)` | `NOT NULL` | سیگنال خروجی الگوریتم (**مجزا از وضعیت کارشناسی**) |
| `priority_score` | `FLOAT` | `INDEX, NOT NULL` | امتیاز اولویت بازدید بین `0` و `1` |
| `priority_label` | `VARCHAR(64)` | `NOT NULL` | طبقه اولویت فارسی |
| `priority_breakdown_json` | `JSON` | `NOT NULL` | وزن‌ها و امتیاز تک‌تک مؤلفه‌ها |
| `evidence_json` | `JSON` | `NOT NULL` | منابع داده، دوره‌ها و نقاط سری زمانی |
| `data_quality` / `data_quality_json` | `VARCHAR` / `JSON` | `NOT NULL` | سطح کیفیت و پرچم‌های ابرناکی/تعداد مشاهده |
| `limitations_json` | `JSON` | `NOT NULL` | محدودیت‌های علمی تفسیر خروجی |
| `status` | `VARCHAR(32)` | `INDEX, NOT NULL` | وضعیت کارشناسی: `new`, `under_review`, `needs_field_visit`, `field_visit_completed`, `approved`, `rejected`, `closed` |

## ۹. جداول `review_events`، `field_visits`، `attachments` و `audit_logs`
- **`review_events`**: تاریخچه تغییرناپذیر اقدامات کارشناسی شامل `action`، `from_status`، `to_status`، `comment`، `actor_id` و `created_at`.
- **`field_visits`**: نتایج کاملاً مستقل بازدید میدانی شامل `visit_date`، `observer_name`، `result`، `canopy_condition`، `severity`، `notes` و موقعیت مکانی `geom`.
- **`attachments`**: اتصال چندریختی (`owner_type`, `owner_id`) بین بازدیدهای میدانی و فایل‌های تصویری/اسنادی در `data_files`.
- **`audit_logs`**: سیاهه ممیزی امنیتی شامل `actor_id`، `actor_username`، `action`، `entity_type`، `entity_id`، `details_json`، `ip_address` و `timestamp`.

## ۱۰. جداول پایش ماهواره‌ای Sentinel-2 (`0002_satellite_monitoring`)
- **`satellite_scenes`**: فراداده کامل تصاویر واقعی یافت‌شده از کاتالوگ `Copernicus CDSE STAC (sentinel-2-l2a)` شامل `product_id` رسمی کوپرنیکوس، `acquisition_date`، درصد ابرناکی صحنه `cloud_cover`، درصد پوشش مکانی محدوده `aoi_coverage_percent`، هندسه پوشش `footprint_geom` (`EPSG:4326`)، سطح پردازش `processing_level` (`Level-2A`)، نسخه خط پایه `processing_baseline`، فهرست باندها `bands_json`، اطلاعات کیفیت `quality_info_json` و وضعیت دریافت `download_status`.
- **`satellite_processing_jobs`**: مدیریت غیرهمگام چرخه دریافت و پردازش رستر با وضعیت‌های استاندارد `queued`، `downloading`، `processing`، `completed`، `failed` و `cancelled`، همراه با `params_hash` جهت جلوگیری از پردازش‌های تکراری غیرضروری.
- **`derived_raster_products`**: خروجی‌های رستری `GeoTIFF / COG` تولیدشده برای هر تاریخ و محدوده شامل `RGB`، `FALSE_COLOR`، `NDVI`، `NDMI`، `NDRE`، `SCL_MASK` و `TEMPORAL_CHANGE`، به همراه روش هم‌رزولوشن‌سازی مستند (`native_10m`، `bilinear_20m_to_10m`، `nearest_20m_to_10m`)، درصد پیکسل معتبر `valid_pixel_percent`، درصد پیکسل حذف‌شده با ماسک ابر `cloud_masked_percent` و آماره‌های `median_value`، `mean_value`، `p10..p90`.
