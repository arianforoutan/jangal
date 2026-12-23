# مستندات رابط برنامه‌نویسی کاربردی (API Reference)
## نسخه API: `/api/v1`

مستندات تعاملی Swagger UI در زمان اجرای Backend در مسیر `/docs` و مشخصات کامل OpenAPI 3.1 در مسیر `/openapi.json` در دسترس است.

تمامی مسیرهای محافظت‌شده نیازمند هدر زیر هستند:
```http
Authorization: Bearer <ACCESS_TOKEN>
```

---

## ۱. احراز هویت و کاربران

### `POST /api/v1/auth/login`
ورود کاربر فعال و دریافت توکن JWT.
- **نمونه درخواست**:
```json
{
  "username": "expert",
  "password": "<YOUR_PASSWORD>"
}
```
- **نمونه پاسخ (`200 OK`)**:
```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "expires_at": "2026-12-11T18:00:00Z",
  "user": {
    "id": 2,
    "username": "expert",
    "full_name": "مهندس سارا مرادی (کارشناس جنگل)",
    "role": "expert",
    "is_active": true
  }
}
```

### سایر مسیرهای کاربران
- `POST /api/v1/auth/logout`: ثبت خروج در سیاهه ممیزی.
- `GET /api/v1/users/me`: دریافت اطلاعات کاربر جاری.
- `GET /api/v1/users`: فهرست کاربران (نقش مجاز: `admin`).
- `POST /api/v1/users`: ایجاد کاربر جدید و تعیین نقش (`admin`, `expert`, `data_manager`, `viewer`) — ویژه `admin`.
- `PATCH /api/v1/users/{user_id}`: ویرایش نام، نقش، رمز عبور یا فعال/غیرفعال‌سازی کاربر — ویژه `admin`.

---

## ۲. پروژه‌ها و محدوده‌های پایش

- `GET /api/v1/projects`: فهرست پروژه‌ها همراه با شمارنده محدوده، داده و ناهنجاری.
- `POST /api/v1/projects`: ایجاد پروژه جدید (`admin`, `expert`, `data_manager`).
- `GET /api/v1/projects/{project_id}`: جزئیات پروژه و آرایه محدوده‌های مکانی آن.
- `PATCH /api/v1/projects/{project_id}`: ویرایش مشخصات یا وضعیت پروژه.
- `DELETE /api/v1/projects/{project_id}`: حذف منطقی (`deleted_at`) پروژه (`admin`).
- `GET /api/v1/projects/{project_id}/areas`: فهرست محدوده‌های مکانی پروژه به فرمت GeoJSON (`EPSG:4326`).
- `POST /api/v1/projects/{project_id}/areas`: تعریف محدوده پایش جدید با اعتبارسنجی هندسی و محاسبه مساحت ژئودزیک (`area_ha`).

---

## ۳. مجموعه داده‌ها و فایل‌ها

### `POST /api/v1/datasets` (`multipart/form-data`)
بارگذاری فایل، ذخیره‌سازی امن و اجرای اعتبارسنجی مکانی/ساختاری.
- **فیلدهای فرم**: `file` (الزامی)، `name` (الزامی)، `source`، `project_id`، `area_id`، `dataset_type` (`vector` | `raster` | `tabular` | `field_samples`)، `period_label`، `declared_crs`، `description`.
- **وضعیت‌های اعتبارسنجی خروجی (`validation_status`)**:
  - `valid`: معتبر و قابل استفاده در تحلیل.
  - `quarantined`: در قرنطینه به علت فقدان CRS، هندسه معیوب یا خطای ستون/ردیف (همراه با آرایه `validation_errors_json`).
  - `unsupported_partial`: فراداده بررسی شده ولی دارای محدودیت استخراج در MVP (ویژه GeoPackage).
  - `invalid`: ساختار فایل خراب یا غیرقابل خوانش.

### سایر مسیرهای داده
- `GET /api/v1/datasets`: فهرست Datasetها با پارامترهای فیلتر `project_id`، `validation_status` و `dataset_type`.
- `GET /api/v1/datasets/{dataset_id}`: جزئیات کامل، پوشش مکانی (`bbox_json`)، خطاها و نمونه رکوردها.
- `POST /api/v1/datasets/{dataset_id}/validate`: اجرای مجدد اعتبارسنجی.
- `PATCH /api/v1/datasets/{dataset_id}`: اتصال Dataset به پروژه/محدوده یا ویرایش فراداده.
- `GET /api/v1/files/{file_id}/download`: دانلود امن فایل خام یا پیوست.

---

## ۴. تحلیل‌ها، صف Job و نقشه پایش

### `POST /api/v1/analyses`
ایجاد یک `AnalysisRun` جدید و ارسال به صف پردازش.
```json
{
  "project_id": 1,
  "area_id": 1,
  "input_dataset_ids": [2],
  "metric": "NDMI",
  "baseline_period": "2024",
  "comparison_period": "2025",
  "change_threshold": -0.10,
  "severe_threshold": -0.22,
  "max_cloud_cover": 45.0,
  "description": "مقایسه رطوبت تاج‌پوشش تابستان ۱۴۰۳ و ۱۴۰۴"
}
```

- `GET /api/v1/analyses`: فهرست اجراهای تحلیل.
- `GET /api/v1/analyses/{run_id}`: جزئیات تحلیل و لایه‌های مکانی خروجی.
- `POST /api/v1/analyses/{run_id}/rerun`: بازاجرای تحلیل با همان ورودی‌ها و پارامترهای ثبت‌شده (`AT-11`).
- `GET /api/v1/jobs/{job_id}`: مشاهده وضعیت پردازش (`queued`, `running`, `completed`, `stopped_quality`, `failed`)، درصد پیشرفت و مرحله جاری.
- `GET /api/v1/map/layers`: دریافت هم‌زمان محدوده‌ها، قطعات نمونه، ناهنجاری‌ها و لایه‌های تحلیل با فیلتر `project_id`، `status`، `metric`، `date_from` و `date_to`.

---

## ۵. ناهنجاری‌ها، چرخه کارشناسی و بازدید میدانی

- `GET /api/v1/anomalies`: فهرست صفحه‌بندی‌شده با پارامترهای `project_id`، `area_id`، `status`، `metric`، `data_quality`، `search`، `sort_by`، `sort_order`، `page` و `page_size`.
- `GET /api/v1/anomalies/{anomaly_id}`: جزئیات کامل ناهنجاری. نمونه ساختار کلیدی پاسخ:
```json
{
  "id": 1,
  "code": "anom_000001_a1b2",
  "analysis_code": "run_000001",
  "status": "needs_field_visit",
  "algorithm_signal": "severe_negative_deviation",
  "priority_score": 0.79,
  "priority_label": "اولویت بررسی بالا",
  "metric": "NDMI",
  "baseline_value": 0.378,
  "comparison_value": 0.018,
  "change_value": -0.36,
  "data_quality": "high",
  "method_version": "baseline-rule-v1",
  "limitations_json": [
    "علت زوال را مشخص نمی‌کند",
    "نیازمند بررسی کارشناسی است"
  ]
}
```
- `POST /api/v1/anomalies/{anomaly_id}/reviews`: ثبت تصمیم کارشناسی (`start_review`, `approve`, `reject`, `request_more_info`, `refer_field_visit`, `close`, `reopen`, `add_note`) — نقش‌های مجاز: `admin`, `expert`.
- `POST /api/v1/anomalies/{anomaly_id}/visits`: ثبت نتیجه مستقل بازدید میدانی — نقش‌های مجاز: `admin`, `expert`.
- `GET /api/v1/visits`: فهرست بازدیدهای میدانی ثبت‌شده.
- `POST /api/v1/visits/{visit_id}/attachments`: بارگذاری پیوست تصویری (`jpg`, `png`) یا سند (`pdf`).

---

## ۶. داشبورد، گزارش‌ها و سیاهه ممیزی

- `GET /api/v1/dashboard/summary`: شاخص‌های آماری داشبورد، توزیع وضعیت‌ها، فعالیت‌های اخیر و نقشه خلاصه.
- `GET /api/v1/reports/summary`: داده‌های پیش‌نمایش ۴ گزارش اصلی (`project_summary`, `anomalies_report`, `review_status_report`, `field_visits_report`).
- `POST /api/v1/reports/exports`: دانلود فایل خروجی گزارش (`report_type`: `project_summary` | `anomalies` | `review_status` | `field_visits` و `export_format`: `xlsx` | `csv` | `geojson`).
- `GET /api/v1/audit-logs`: مشاهده سیاهه ممیزی عملیات سامانه (ویژه `admin`).

---

## ۷. کاتالوگ ماهواره‌ای Sentinel-2، پردازش رستر، کاشی نقشه و تایم‌لاین

### جست‌وجو و مدیریت تصاویر واقعی Copernicus STAC
- `GET /api/v1/satellite/provider-status`: بررسی وضعیت اتصال به کاتالوگ `Copernicus CDSE STAC (sentinel-2-l2a)` و وضعیت متغیرهای احراز هویت `OIDC` / `S3` و منبع `Open-Data COG`.
- `POST /api/v1/satellite/search`: جست‌وجوی تصاویر واقعی `Sentinel-2 L2A` برای یک محدوده مطالعاتی (`area_id`) بر اساس بازه زمانی (پیش‌فرض از `2017-01-01`)، فیلتر ماه‌های فصل (`months`)، حداکثر پوشش ابر (`max_cloud_cover`)، حداقل پوشش مکانی محدوده (`min_aoi_coverage`) و شناسه محصول (`product_id_query`)، همراه با حذف خودکار بازپردازش‌های تکراری و ذخیره در جدول `satellite_scenes`.
- `GET /api/v1/satellite/scenes`: دریافت فهرست تصاویر ذخیره‌شده یک محدوده همراه با محصولات پردازش‌شده هر تاریخ.
- `POST /api/v1/satellite/jobs`: ایجاد Job غیرهمگام دریافت باندها، برش AOI، ماسک ابر `SCL`، هم‌رزولوشن‌سازی `Bilinear (20m -> 10m)` و تولید GeoTIFF/COG برای `RGB`, `FALSE_COLOR`, `NDVI`, `NDMI`, `NDRE`.
- `GET /api/v1/satellite/jobs` و `GET /api/v1/satellite/jobs/{job_code}`: مشاهده وضعیت (`queued`, `downloading`, `processing`, `completed`, `failed`, `cancelled`) و پیشرفت پردازش.
- `POST /api/v1/satellite/jobs/{job_code}/cancel` و `POST /api/v1/jobs/{job_id}/cancel`: لغو Job در حال انتظار یا اجرا.
- `GET /api/v1/satellite/products`: فهرست محصولات رستری پردازش‌شده همراه با آماره‌های پیکسل‌های معتبر (`median`, `p25`, `p75`, `valid_pixel_percent`, `cloud_masked_percent`).

### سروینگ کاشی XYZ، پیش‌نمایش و بازرسی پیکسل
- `GET /api/v1/rasters/{product_id}/tiles/{z}/{x}/{y}.png`: سروینگ پویای کاشی شفاف `256x256 PNG` در سیستم `EPSG:3857` از روی فایل COG/GeoTIFF.
- `GET /api/v1/rasters/change-tiles/{before_product_id}/{after_product_id}/{z}/{x}/{y}.png`: کاشی تفاضل زمانی پیکسل‌به‌پیکسل بین دو تاریخ معتبر.
- `GET /api/v1/rasters/{product_id}/preview.png`: تصویر پیش‌نمایش محصول رستری برای کارت‌های Timeline و شواهد ناهنجاری.
- `GET /api/v1/rasters/inspect-pixel?area_id=...&lon=...&lat=...&scene_id=...&compare_scene_id=...`: استخراج مقادیر واقعی شاخص‌ها (`NDVI`, `NDMI`, `NDRE`) و کلاس `SCL` در نقطه کلیک‌شده بدون تبدیل `NoData` به صفر.

### تایم‌لاین سری زمانی و تحلیل ناهنجاری ماهواره‌ای
- `GET /api/v1/timeline/areas/{area_id}`: ساخت تایم‌لاین واقعی منطقه با فیلتر فصل (`season_filter`)، انتخاب سال‌های خط مبنا (`baseline_years`)، محاسبه `Median` دوره‌ای و گزارش صریح دوره‌های `missing` و `insufficient_data`.
- `POST /api/v1/analyses/satellite`: اجرای غیرهمگام موتور تشخیص تغییرات رستری چندشاخصه (`s2-timeseries-anomaly-v1`)، تولید لایه `TEMPORAL_CHANGE` و ثبت پهنه‌های مشکوک به تغییر پوشش گیاهی (`is_demo=false`) در جدول `anomalies` جهت ورود به گردش کار کارشناسی.
