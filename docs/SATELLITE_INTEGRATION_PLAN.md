# برنامه یکپارچه‌سازی پایش واقعی ماهواره‌ای و تحلیل سری زمانی (Integration Plan)
## سامانه تصمیم‌یار پایش تغییرات پوشش گیاهی جنگل‌های بلوط زاگرس

---

## ۱. بررسی معماری فعلی و نقاط اتصال

بررسی کدهای موجود در `D:\ai_project\jangal` نشان می‌دهد سامانه فعلی بر پایه معماری **Modular Monolith** با اجزای زیر پیاده‌سازی شده است:
- **Backend**: `FastAPI` + `SQLAlchemy 2.0` + `Alembic` + `Rasterio 1.4.3` + `Shapely 2.0.6` + `PyProj 3.7.0` + `HTTPX`.
- **Database**: سازگار با `PostgreSQL 16 + PostGIS 3.4` (در Docker) و `SQLite` (در توسعه محلی و تست‌های خودکار از طریق تایپ ترکیبی `SpatialGeometry`).
- **Async Worker**: صف پردازش پس‌زمینه مبتنی بر `Redis + RQ` با الگوی Adapter برای `BackgroundTasks` و `inline`.
- **Frontend**: `React 18 + TypeScript + Vite + TailwindCSS + React-Leaflet` به‌صورت کاملاً فارسی و راست‌به‌چپ (`RTL`) با ایزوله‌سازی اعداد فنی (`.ltr-num`).

### شکاف‌های نسخه اولیه نسبت به سامانه عملیاتی ماهواره‌ای
۱. داده‌های اولیه در `seed.py` از فایل CSV نمونه (`is_demo=True`) بارگذاری می‌شدند و اتصال مستقیم به کاتالوگ ماهواره‌ای وجود نداشت.
۲. جدول و سرویس اختصاصی برای مدیریت تصاویر ماهواره‌ای (`SatelliteScene`)، پردازش باندهای چندرزولوشنه Sentinel-2 (`10m` و `20m`)، ماسک ابر `SCL` و محصولات رستری مشتق‌شده (`DerivedRasterProduct`) وجود نداشت.
۳. نقشه پایش فاقد Tile Server پویا برای نمایش رسترهای بزرگ (`RGB`, `False Color`, `NDVI`, `NDMI`, `NDRE`, `Temporal Change`)، ابزار مقایسه `Before / After`، رسم تعاملی Polygon و بازرسی پیکسل (`Pixel Inspector`) بود.
۴. صفحه اختصاصی `Timeline` برای تجمیع آماری (`Median`)، مقایسه هم‌فصل بین سال‌های مختلف و نمایش دوره‌های `Insufficient Data` وجود نداشت.

---

## ۲. بررسی منبع داده ماهواره‌ای و احراز هویت (Copernicus Sentinel-2 L2A)

بر اساس تست ارتباط زنده با سرویس‌های رسمی Copernicus Data Space Ecosystem (CDSE):
1. **جست‌وجوی کاتالوگ رسمی CDSE STAC**:
   - آدرس رسمی: `https://stac.dataspace.copernicus.eu/v1/search` و مجموعه داده `sentinel-2-l2a` بدون نیاز به کلید، در دسترس است (`HTTP 200 OK`) و فراداده کامل شامل `Product ID`، زمان تصویربرداری، `eo:cloud_cover`، هندسه پوشش، نسخه `processing:version` و مسیر دارایی‌ها (`B02_10m`, `B03_10m`, `B04_10m`, `B05_20m`, `B08_10m`, `B11_20m`, `SCL_20m`, `CLD_20m`) را برمی‌گرداند.
2. **احراز هویت رسمی CDSE جهت دانلود مستقیم**:
   - دانلود مستقیم فایل‌ها از `download.dataspace.copernicus.eu` یا مخزن `s3://eodata` طبق طرح امنیتی CDSE نیازمند توکن `OIDC` (`https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token` با `client_id=cdse-public`) یا کلیدهای S3 است.
   - تمامی متغیرهای احراز هویت (`CDSE_USERNAME`, `CDSE_PASSWORD`, `CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET`, `CDSE_S3_ACCESS_KEY`, `CDSE_S3_SECRET_KEY`) صرفاً از طریق `Environment Variables` خوانده می‌شوند.
3. **پشتیبان رایگان و رسمی Open-Data COG در صورت عدم تنظیم اعتبارنامه CDSE**:
   - در محیط‌هایی که کاربر هنوز حساب شخصی CDSE را در `.env` تنظیم نکرده است، سامانه پس از جست‌وجو در کاتالوگ رسمی CDSE، همان شناسه محصول رسمی Copernicus (`S2A_MSIL2A_...` / `S2B_MSIL2A_...`) را از آرشیو عمومی و رایگان Cloud-Optimized GeoTIFF سنتینل-۲ (`EarthSearch AWS Open Data - sentinel-2-l2a`) با خوانش پنجره‌ای (`HTTP Range /vsicurl/`) فقط در محدوده AOI دریافت می‌کند.
   - تطابق رادیومتریک نسخه‌های `Processing Baseline >= 04.00` (`BOA_ADD_OFFSET = -0.1`, `scale = 0.0001` و پرچم `earthsearch:boa_offset_applied`) به‌صورت دقیق بررسی و پیاده‌سازی می‌شود تا هیچ انحراف عددی در بازتاب سطحی رخ ندهد.

---

## ۳. طراحی مدل داده و جداول جدید (Migration `0002_satellite_monitoring`)

1. **تکمیل جدول `areas`**:
   - افزودن `monitoring_start_date` (`DATE`, پیش‌فرض `2017-01-01`) برای ثبت تاریخ شروع پایش هر محدوده مطالعاتی.
2. **جدول `satellite_scenes` (فراداده تصاویر ماهواره‌ای یافت‌شده)**:
   - نگهداری `product_id`, `stac_item_id`, `collection`, `data_source`, `platform`, `processing_level`, `processing_baseline`, `acquisition_date`, `cloud_cover`, `aoi_coverage_percent`, `spatial_resolution_m`, `crs_epsg`, `footprint_geom`, `bbox_json`, `bands_json`, `assets_json`, `quality_info_json`, `download_status`, `thumbnail_url`.
   - قید یکتایی `(area_id, product_id)` و مدیریت حذف تکرار نسخه‌های بازپردازش‌شده (`N0511` در برابر نسخه‌های قدیمی‌تر همان گذر).
3. **جدول `satellite_processing_jobs` (مدیریت Jobهای دریافت و پردازش رستر)**:
   - چرخه وضعیت استاندارد: `queued` ← `downloading` ← `processing` ← `completed` / `failed` / `cancelled`.
   - ثبت `progress_percent`, `current_stage`, `error_message`, `started_at`, `completed_at`, `algorithm_version`, `params_json`.
4. **جدول `derived_raster_products` (خروجی‌های رستری و شاخص‌ها)**:
   - نگهداری محصولات `RGB`, `FALSE_COLOR`, `NDVI`, `NDMI`, `NDRE`, `SCL_MASK`, `TEMPORAL_CHANGE` به‌صورت فایل‌های GeoTIFF کاشی‌بندی‌شده (COG-compatible) در `DataFile`.
   - ثبت `acquisition_date`, `crs`, `wgs84_bounds_json`, `resolution_m`, `resampling_method`, `valid_pixel_percent`, `cloud_masked_percent`, `nodata_percent` و آماره‌های واقعی پیکسل‌های معتبر (`median_value`, `mean_value`, `std_value`, `p10_value`, `p90_value`).

---

## ۴. معماری Pipeline پردازش تصویر و سروینگ نقشه

1. **برش و هم‌رزولوشن‌سازی مستند**:
   - باندهای `B02`, `B03`, `B04`, `B08` با تفکیک مکانی بومی `10m` خوانده می‌شوند.
   - باندهای `B05` (Red-Edge 1) و `B11` (SWIR 1) از تفکیک `20m` با روش **`Bilinear Resampling`** به شبکه مرجع `10m` باند `B08` هم‌مرز می‌شوند.
   - باند طبقه‌بندی صحنه `SCL` (`20m`) با روش **`Nearest-Neighbor Resampling`** به شبکه `10m` منتقل می‌شود تا کدهای طبقه تغییر نکنند.
2. **ماسک ابر، سایه ابر و NoData**:
   - پیکسل‌های `DN == 0` و کلاس‌های `SCL` شامل `0 (NoData)`, `1 (Saturated/Defective)`, `3 (Cloud Shadow)`, `6 (Water)`, `8 (Cloud Medium Prob)`, `9 (Cloud High Prob)`, `10 (Thin Cirrus)`, `11 (Snow/Ice)` و در صورت وجود باند `CLD` پیکسل‌های `CLD >= threshold` ماسک می‌شوند و به‌صورت `NoData (-9999.0 / NaN)` ذخیره می‌گردند (هرگز به صفر تبدیل نمی‌شوند).
3. **شاخص‌های طیفی**:
   - `NDVI = (B08 - B04) / (B08 + B04)`
   - `NDMI = (B08 - B11) / (B08 + B11)`
   - `NDRE = (B08 - B05) / (B08 + B05)`
4. **XYZ Dynamic Tile Serving و Pixel Inspector**:
   - مسیر `GET /api/v1/rasters/{product_id}/tiles/{z}/{x}/{y}.png` کاشی‌های `256x256` شفاف (`EPSG:3857`) را به‌صورت پویا از روی فایل COG/GeoTIFF تولید می‌کند تا مرورگر هرگز کل رستر را بارگذاری نکند.
   - مسیر `GET /api/v1/rasters/inspect-pixel` مقادیر واقعی شاخص‌ها و کلاس `SCL` نقطه کلیک‌شده را برمی‌گرداند.
5. **تشخیص ناهنجاری رستری و اتصال به گردش کار کارشناسی**:
   - مقایسه پیکسل‌به‌پیکسل میانه دوره بررسی با خط مبنای هم‌فصل، بررسی تداوم افت (`Persistence`) و توافق چندشاخصه (`NDVI`, `NDMI`, `NDRE`)، استخراج پهنه‌های پیوسته واقعی (`Polygon`) با مساحت ژئودزیک، محاسبه عدم قطعیت و ثبت مستقیم در جدول `anomalies` با عنوان **«پهنه مشکوک به تغییر پوشش گیاهی — ناهنجاری قابل بررسی»** جهت ورود به چرخه ۷ مرحله‌ای بررسی کارشناس و بازدید میدانی.
