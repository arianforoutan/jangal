from datetime import date, datetime, time, timedelta, timezone
import logging
import os
import re
import threading
import time as time_mod
from typing import Any, Optional
import urllib.request

import httpx
from pyproj import Geod
from shapely.geometry import shape

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.schemas.satellite import ProviderStatusRead

logger = logging.getLogger("zagros.satellite.provider")
WGS84_GEOD = Geod(ellps="WGS84")

# Regex for official Copernicus Sentinel-2 L2A Product ID:
# e.g. S2A_MSIL2A_20240830T073611_N0511_R092_T38SPC_20240830T122503
S2_PRODUCT_REGEX = re.compile(
    r"^(?P<mission>S2[ABC])_MSIL2A_(?P<sensing>\d{8}T\d{6})_N(?P<baseline>\d{4})_(?P<orbit>R\d{3})_T(?P<tile>[0-9A-Z]{5})_(?P<prodtime>\d{8}T\d{6})"
)

STANDARD_S2_BANDS_META = [
    {"name": "B02", "common_name": "blue", "resolution_m": 10, "wavelength_nm": 490, "cdse_key": "B02_10m", "cog_key": "blue"},
    {"name": "B03", "common_name": "green", "resolution_m": 10, "wavelength_nm": 560, "cdse_key": "B03_10m", "cog_key": "green"},
    {"name": "B04", "common_name": "red", "resolution_m": 10, "wavelength_nm": 665, "cdse_key": "B04_10m", "cog_key": "red"},
    {"name": "B05", "common_name": "rededge1", "resolution_m": 20, "wavelength_nm": 705, "cdse_key": "B05_20m", "cog_key": "rededge1"},
    {"name": "B08", "common_name": "nir", "resolution_m": 10, "wavelength_nm": 842, "cdse_key": "B08_10m", "cog_key": "nir"},
    {"name": "B11", "common_name": "swir16", "resolution_m": 20, "wavelength_nm": 1610, "cdse_key": "B11_20m", "cog_key": "swir16"},
    {"name": "SCL", "common_name": "scl", "resolution_m": 20, "wavelength_nm": None, "cdse_key": "SCL_20m", "cog_key": "scl"},
    {"name": "CLD", "common_name": "cloud_prob", "resolution_m": 20, "wavelength_nm": None, "cdse_key": "CLD_20m", "cog_key": "cld"},
]


def _get_transport_trust_order() -> list[bool]:
    """
    Determines the order of `trust_env` modes for outbound satellite HTTP requests.
    On Windows desktops, local proxy tools often set a WinINET registry proxy (127.0.0.1:PORT)
    that intermittently returns 502 Bad Gateway or refuses connections when paused, while
    Copernicus STAC and Open-Data COG endpoints are directly reachable over HTTPS.
    Trying direct (`trust_env=False`) first (unless an explicit HTTP(S)_PROXY env var is set)
    and automatically falling back to the alternate mode guarantees connectivity in both setups.
    """
    explicit_env_proxy = bool(
        os.environ.get("HTTPS_PROXY")
        or os.environ.get("HTTP_PROXY")
        or os.environ.get("https_proxy")
        or os.environ.get("http_proxy")
    )
    has_sys_proxy = bool(urllib.request.getproxies())
    if explicit_env_proxy:
        return [True, False]
    if has_sys_proxy:
        return [False, True]
    return [False]


def _request_satellite_http(
    method: str,
    url: str,
    *,
    timeout: float = 15.0,
    connect_timeout: float = 6.0,
    **kwargs: Any,
) -> httpx.Response:
    """Executes an HTTP request with automatic fallback between direct connection and system proxy."""
    trust_modes = _get_transport_trust_order()
    last_exc: Optional[Exception] = None
    last_resp: Optional[httpx.Response] = None

    for idx, trust_env in enumerate(trust_modes):
        has_fallback_mode = idx < len(trust_modes) - 1
        eff_connect = min(connect_timeout, timeout)
        timeout_cfg = httpx.Timeout(timeout, connect=eff_connect)
        try:
            with httpx.Client(trust_env=trust_env, timeout=timeout_cfg, follow_redirects=True) as client:
                resp = client.request(method, url, **kwargs)
                if resp.status_code in {502, 503, 504} and has_fallback_mode:
                    last_resp = resp
                    continue
                return resp
        except Exception as exc:
            last_exc = exc
            if has_fallback_mode:
                continue
            raise

    if last_resp is not None:
        return last_resp
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("خطای نامشخص در ارسال درخواست شبکه ماهواره‌ای")


class CDSEOAuthTokenManager:
    """Thread-safe OAuth2 token cache for Copernicus Data Space Ecosystem (CDSE)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._access_token: Optional[str] = None
        self._expires_at: Optional[datetime] = None

    def get_access_token(self) -> str:
        settings = get_settings()
        if not settings.has_cdse_oidc_credentials:
            raise AppError(
                "اعتبارنامه احراز هویت مستقیم Copernicus CDSE در متغیرهای محیطی تنظیم نشده است.",
                status_code=400,
                code="CDSE_CREDENTIALS_MISSING",
            )

        with self._lock:
            now = datetime.now(timezone.utc)
            if self._access_token and self._expires_at and now < (self._expires_at - timedelta(seconds=45)):
                return self._access_token

            if settings.CDSE_CLIENT_SECRET.strip():
                form_data = {
                    "grant_type": "client_credentials",
                    "client_id": settings.CDSE_CLIENT_ID.strip(),
                    "client_secret": settings.CDSE_CLIENT_SECRET.strip(),
                }
            else:
                form_data = {
                    "grant_type": "password",
                    "client_id": settings.CDSE_CLIENT_ID.strip() or "cdse-public",
                    "username": settings.CDSE_USERNAME.strip(),
                    "password": settings.CDSE_PASSWORD.strip(),
                }

            try:
                resp = _request_satellite_http(
                    "POST",
                    settings.CDSE_TOKEN_URL,
                    timeout=settings.SATELLITE_HTTP_TIMEOUT_SECONDS,
                    data=form_data,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
            except Exception as exc:
                raise AppError(
                    f"خطا در اتصال به سرور احراز هویت Copernicus CDSE: {type(exc).__name__}",
                    status_code=502,
                    code="CDSE_AUTH_UNREACHABLE",
                ) from exc

            if resp.status_code != 200:
                raise AppError(
                    f"احراز هویت در Copernicus CDSE ناموفق بود (کد HTTP {resp.status_code}). مقادیر CDSE_USERNAME/CDSE_PASSWORD را بررسی کنید.",
                    status_code=401,
                    code="CDSE_AUTH_FAILED",
                )

            payload = resp.json()
            token = payload.get("access_token")
            expires_in = int(payload.get("expires_in", 600))
            if not token:
                raise AppError("پاسخ سرور احراز هویت CDSE فاقد access_token بود.", status_code=502, code="CDSE_AUTH_INVALID")

            self._access_token = token
            self._expires_at = now + timedelta(seconds=max(60, expires_in))
            return token


cdse_token_manager = CDSEOAuthTokenManager()


_PROVIDER_PROBE_CACHE: dict[str, Any] = {"ts": 0.0, "connected": False, "status_fa": "", "latency_ms": None}


def _probe_stac_connectivity(
    stac_url: str,
    fallback_url: Optional[str],
    *,
    force_refresh: bool = False,
) -> tuple[bool, str, Optional[int]]:
    now_mono = time_mod.monotonic()
    cache_ttl = 20.0 if _PROVIDER_PROBE_CACHE.get("connected") else 2.0
    if (
        not force_refresh
        and now_mono - float(_PROVIDER_PROBE_CACHE["ts"]) < cache_ttl
        and _PROVIDER_PROBE_CACHE["status_fa"]
    ):
        return (
            bool(_PROVIDER_PROBE_CACHE["connected"]),
            str(_PROVIDER_PROBE_CACHE["status_fa"]),
            _PROVIDER_PROBE_CACHE["latency_ms"],
        )

    t0 = time_mod.monotonic()
    try:
        resp = _request_satellite_http("GET", stac_url.rstrip("/"), timeout=10.0, connect_timeout=5.0)
        if resp.status_code == 200:
            lat = int((time_mod.monotonic() - t0) * 1000)
            status_fa = "متصل به سرویس رسمی کوپرنیکوس (Copernicus STAC)"
            _PROVIDER_PROBE_CACHE.update(
                {"ts": time_mod.monotonic(), "connected": True, "status_fa": status_fa, "latency_ms": lat}
            )
            return True, status_fa, lat
    except Exception as exc:
        logger.debug("Primary Copernicus STAC probe failed: %s", exc)

    if fallback_url:
        t1 = time_mod.monotonic()
        try:
            resp_fb = _request_satellite_http("GET", fallback_url.rstrip("/"), timeout=10.0, connect_timeout=5.0)
            if resp_fb.status_code == 200:
                lat = int((time_mod.monotonic() - t1) * 1000)
                status_fa = "سرویس اصلی کوپرنیکوس در دسترس نیست؛ متصل به آرشیو آزاد Sentinel-2 L2A"
                _PROVIDER_PROBE_CACHE.update(
                    {"ts": time_mod.monotonic(), "connected": True, "status_fa": status_fa, "latency_ms": lat}
                )
                return True, status_fa, lat
        except Exception as exc_fb:
            logger.debug("Fallback Open COG STAC probe failed: %s", exc_fb)

    status_fa = "اتصال به سرویس ماهواره‌ای کوپرنیکوس برقرار نیست (آفلاین)"
    _PROVIDER_PROBE_CACHE.update(
        {"ts": time_mod.monotonic(), "connected": False, "status_fa": status_fa, "latency_ms": None}
    )
    return False, status_fa, None


def get_provider_status(*, force_refresh: bool = False) -> ProviderStatusRead:
    settings = get_settings()
    connected, conn_status_fa, latency_ms = _probe_stac_connectivity(
        settings.CDSE_STAC_URL,
        settings.OPEN_S2_COG_STAC_URL if settings.ALLOW_OPEN_COG_FALLBACK else None,
        force_refresh=force_refresh,
    )
    if settings.has_cdse_s3_credentials:
        mode = "cdse_s3_direct"
        note = "جست‌وجو از کاتالوگ رسمی کوپرنیکوس و دریافت مستقیم تصاویر با حساب سازمانی فعال است."
    elif settings.has_cdse_oidc_credentials:
        mode = "cdse_oidc_direct"
        note = "جست‌وجو و دریافت مستقیم تصاویر از سرویس رسمی کوپرنیکوس فعال است."
    elif settings.ALLOW_OPEN_COG_FALLBACK:
        mode = "cdse_stac_plus_open_cog"
        note = "جست‌وجو از کاتالوگ رسمی کوپرنیکوس و دریافت باندهای Sentinel-2 L2A از آرشیو عمومی آزاد انجام می‌شود."
    else:
        mode = "catalog_only_no_download_credentials"
        note = "کاتالوگ کوپرنیکوس تنظیم شده اما اعتبارنامه دریافت تصاویر وارد نشده است."

    if not connected:
        note = "در حال حاضر ارتباط شبکه با سرور کوپرنیکوس برقرار نیست. جست‌وجوی تصاویر جدید تا برقراری اتصال امکان‌پذیر نیست و فقط تصاویر قبلاً پردازش‌شده قابل مشاهده‌اند."

    return ProviderStatusRead(
        primary_catalog="Copernicus Sentinel-2 Level-2A",
        stac_url=settings.CDSE_STAC_URL,
        collection="sentinel-2-l2a",
        connected=connected,
        connection_status_fa=conn_status_fa,
        checked_at=datetime.now(timezone.utc),
        latency_ms=latency_ms,
        cdse_oidc_configured=settings.has_cdse_oidc_credentials,
        cdse_s3_configured=settings.has_cdse_s3_credentials,
        open_cog_fallback_enabled=settings.ALLOW_OPEN_COG_FALLBACK,
        open_cog_stac_url=settings.OPEN_S2_COG_STAC_URL,
        active_download_mode=mode,
        notes_fa=note,
    )


def _geodesic_area_m2(geom_obj: Any) -> float:
    if geom_obj.is_empty:
        return 0.0
    area_m2, _ = WGS84_GEOD.geometry_area_perimeter(geom_obj)
    return abs(float(area_m2))


def compute_aoi_coverage_percent(aoi_geojson: dict[str, Any], footprint_geojson: dict[str, Any]) -> float:
    """Computes exact percentage of AOI geodesic area covered by the satellite scene footprint [0..100]."""
    try:
        aoi_shape = shape(aoi_geojson)
        fp_shape = shape(footprint_geojson)
        if not aoi_shape.is_valid:
            aoi_shape = aoi_shape.buffer(0)
        if not fp_shape.is_valid:
            fp_shape = fp_shape.buffer(0)
        aoi_area = _geodesic_area_m2(aoi_shape)
        if aoi_area <= 1e-3:
            return 0.0
        inter = aoi_shape.intersection(fp_shape)
        if inter.is_empty:
            return 0.0
        inter_area = _geodesic_area_m2(inter)
        return round(min(100.0, max(0.0, (inter_area / aoi_area) * 100.0)), 2)
    except Exception:
        return 0.0


def _parse_iso_datetime(dt_str: str) -> datetime:
    cleaned = dt_str.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _normalize_cdse_stac_feature(
    feat: dict[str, Any],
    aoi_geom: dict[str, Any],
    catalog_label: str,
) -> Optional[dict[str, Any]]:
    props = feat.get("properties") or {}
    geom = feat.get("geometry")
    if not geom or "datetime" not in props:
        return None

    raw_id = str(feat.get("id") or "").strip()
    product_uri = str(props.get("s2:product_uri") or "").strip()
    if product_uri.endswith(".SAFE"):
        product_id = product_uri[:-5]
    else:
        product_id = raw_id[:-5] if raw_id.endswith(".SAFE") else raw_id

    if not product_id:
        return None

    acq_dt = _parse_iso_datetime(str(props["datetime"]))
    cloud_cover = float(props.get("eo:cloud_cover", 0.0) or 0.0)
    aoi_cov = compute_aoi_coverage_percent(aoi_geom, geom)

    # Extract processing baseline & MGRS tile from official Sentinel-2 product ID or properties
    m = S2_PRODUCT_REGEX.match(product_id)
    baseline_str = str(props.get("s2:processing_baseline") or props.get("processing:version") or "")
    mgrs_tile = str(props.get("grid:code") or "").replace("MGRS-", "")
    sensing_dedup_key = product_id

    if m:
        raw_bl = m.group("baseline")
        if not baseline_str and len(raw_bl) == 4:
            baseline_str = f"{raw_bl[:2]}.{raw_bl[2:]}"
        if not mgrs_tile:
            mgrs_tile = m.group("tile")
        # Unique physical satellite pass over this MGRS tile (independent of N0214 vs N0511 reprocessing)
        sensing_dedup_key = f"{m.group('mission')}_{m.group('sensing')}_{m.group('orbit')}_T{m.group('tile')}"
    else:
        day_str = acq_dt.strftime("%Y%m%d")
        sensing_dedup_key = f"{props.get('platform', 's2')}_{day_str}_{mgrs_tile or raw_id}"

    assets_raw = feat.get("assets") or {}
    crs_epsg: Optional[str] = None
    if props.get("proj:epsg"):
        crs_epsg = f"EPSG:{props['proj:epsg']}"
    elif props.get("proj:code"):
        crs_epsg = str(props["proj:code"])

    bands_info: list[dict[str, Any]] = []
    normalized_assets: dict[str, Any] = {}

    for bm in STANDARD_S2_BANDS_META:
        b_name = bm["name"]
        asset_obj = assets_raw.get(bm["cdse_key"]) or assets_raw.get(bm["cog_key"]) or assets_raw.get(b_name)
        if not asset_obj:
            continue
        if not crs_epsg and asset_obj.get("proj:code"):
            crs_epsg = str(asset_obj["proj:code"])
        elif not crs_epsg and asset_obj.get("proj:epsg"):
            crs_epsg = f"EPSG:{asset_obj['proj:epsg']}"

        https_alt = (
            asset_obj.get("alternate", {}).get("https", {}).get("href")
            if isinstance(asset_obj.get("alternate"), dict)
            else None
        )
        href = str(asset_obj.get("href") or "")
        raster_bands = asset_obj.get("raster:bands") or []
        rb0 = raster_bands[0] if raster_bands and isinstance(raster_bands[0], dict) else {}

        scale = asset_obj.get("raster:scale") or rb0.get("scale") or 0.0001
        offset = asset_obj.get("raster:offset") if asset_obj.get("raster:offset") is not None else rb0.get("offset")

        bands_info.append(
            {
                "name": b_name,
                "common_name": bm["common_name"],
                "resolution_m": bm["resolution_m"],
                "wavelength_nm": bm["wavelength_nm"],
            }
        )
        normalized_assets[b_name] = {
            "href": href,
            "https_href": https_alt if https_alt else (href if href.startswith("http") else None),
            "s3_href": href if href.startswith("s3://") else None,
            "type": asset_obj.get("type"),
            "resolution_m": bm["resolution_m"],
            "scale": float(scale) if b_name not in {"SCL", "CLD"} else 1.0,
            "offset": float(offset) if (offset is not None and b_name not in {"SCL", "CLD"}) else None,
            "boa_offset_applied": bool(props.get("earthsearch:boa_offset_applied", False)),
        }

    thumb_obj = assets_raw.get("thumbnail") or assets_raw.get("preview")
    thumb_url = None
    if isinstance(thumb_obj, dict):
        th_href = str(thumb_obj.get("href") or "")
        if th_href.startswith("http"):
            thumb_url = th_href

    snow_cover = float(props.get("eo:snow_cover", 0.0) or 0.0)
    nodata_pct = props.get("s2:nodata_pixel_percentage")
    quality_grade = "excellent" if (cloud_cover <= 10.0 and aoi_cov >= 95.0) else (
        "good" if (cloud_cover <= 25.0 and aoi_cov >= 75.0) else "moderate"
    )

    quality_info = {
        "quality_grade": quality_grade,
        "snow_cover_percent": round(snow_cover, 2),
        "scene_nodata_percent": round(float(nodata_pct), 2) if nodata_pct is not None else None,
        "sun_elevation_deg": round(float(props["view:sun_elevation"]), 2)
        if props.get("view:sun_elevation") is not None
        else None,
        "view_incidence_angle_deg": round(float(props["view:incidence_angle"]), 2)
        if props.get("view:incidence_angle") is not None
        else None,
        "timeliness": props.get("product:timeliness_category") or props.get("product:timeliness"),
        "processing_baseline": baseline_str or None,
        "boa_offset_applied": bool(props.get("earthsearch:boa_offset_applied", False)),
    }

    return {
        "product_id": product_id,
        "stac_item_id": raw_id,
        "sensing_dedup_key": sensing_dedup_key,
        "baseline_sort_key": baseline_str or "00.00",
        "collection": "sentinel-2-l2a",
        "data_source": catalog_label,
        "platform": str(props.get("platform") or "sentinel-2"),
        "processing_level": "Level-2A",
        "processing_baseline": baseline_str or None,
        "mgrs_tile": mgrs_tile or None,
        "acquisition_date": acq_dt,
        "cloud_cover": round(cloud_cover, 2),
        "aoi_coverage_percent": aoi_cov,
        "spatial_resolution_m": 10,
        "crs_epsg": crs_epsg,
        "footprint_geom": geom,
        "bbox_json": feat.get("bbox"),
        "bands_json": bands_info,
        "assets_json": normalized_assets,
        "quality_info_json": quality_info,
        "thumbnail_url": thumb_url,
    }


def _build_datetime_windows(
    start_date: date,
    end_date: date,
    months: Optional[list[int]],
    sampling_mode: str,
    total_limit: int,
) -> list[tuple[str, int]]:
    """
    Builds one or more STAC ISO-8601 datetime interval strings and per-window limits.
    When spanning multiple years in 'multi_year_balanced' mode, splits by year (and optional seasonal month bounds)
    so searches from 2017 to present return real Sentinel-2 scenes across ALL years instead of only the latest month.
    """
    valid_months = sorted({m for m in (months or []) if 1 <= m <= 12})

    if sampling_mode == "latest" or start_date.year == end_date.year:
        dt_str = (
            f"{datetime.combine(start_date, time.min, tzinfo=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}/"
            f"{datetime.combine(end_date, time.max.replace(microsecond=0), tzinfo=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}"
        )
        return [(dt_str, min(200, max(total_limit * 2, 40)))]

    years = list(range(start_date.year, end_date.year + 1))
    per_year_limit = max(6, min(40, (total_limit // max(1, len(years))) + 4))
    windows: list[tuple[str, int]] = []

    # Check if valid_months is contiguous within a calendar year (e.g. [4,5,6] or [6,7,8,9])
    contiguous_months = (
        bool(valid_months)
        and (valid_months[-1] - valid_months[0] + 1 == len(valid_months))
    )

    for idx_w, yr in enumerate(years):
        # Group into 2-year chunks when no strict single-season month sub-window is needed, reducing CDSE WAF request rate
        if not contiguous_months and idx_w % 2 == 1:
            continue
        end_yr = yr if contiguous_months else min(end_date.year, yr + 1)
        if contiguous_months:
            m_start = valid_months[0]
            m_end = valid_months[-1]
            w_start = date(yr, m_start, 1)
            if m_end == 12:
                w_end = date(yr, 12, 31)
            else:
                w_end = date(yr, m_end + 1, 1) - timedelta(days=1)
        else:
            w_start = date(yr, 1, 1)
            w_end = date(end_yr, 12, 31)

        w_start = max(w_start, start_date)
        w_end = min(w_end, end_date)
        if w_start > w_end:
            continue

        dt_str = (
            f"{datetime.combine(w_start, time.min, tzinfo=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}/"
            f"{datetime.combine(w_end, time.max.replace(microsecond=0), tzinfo=timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}"
        )
        windows.append((dt_str, per_year_limit))

    return windows


def search_copernicus_sentinel2_catalog(
    *,
    aoi_geom: dict[str, Any],
    date_from: date,
    date_to: date,
    max_cloud_cover: float = 35.0,
    min_aoi_coverage: float = 50.0,
    months: Optional[list[int]] = None,
    product_id_query: Optional[str] = None,
    resolution_m: Optional[int] = None,
    sampling_mode: str = "multi_year_balanced",
    limit: int = 60,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Queries the official Copernicus Data Space Ecosystem (CDSE) STAC v1 API for real Sentinel-2 L2A scenes.
    Never fabricates data; raises explicit AppError if live catalog cannot be reached.
    """
    settings = get_settings()
    stac_search_url = f"{settings.CDSE_STAC_URL.rstrip('/')}/search"
    catalog_label = "Copernicus Sentinel-2 L2A (CDSE STAC)"

    windows = _build_datetime_windows(date_from, date_to, months, sampling_mode, limit)
    valid_months_set = {m for m in (months or []) if 1 <= m <= 12}

    raw_features: list[dict[str, Any]] = []
    used_fallback_catalog = False

    try:
        for dt_interval, win_limit in windows:
            body: dict[str, Any] = {
                "collections": ["sentinel-2-l2a"],
                "intersects": aoi_geom,
                "datetime": dt_interval,
                "limit": win_limit,
            }
            if product_id_query and len(product_id_query.strip()) >= 20 and "_" in product_id_query:
                body["ids"] = [product_id_query.strip().replace(".SAFE", "")]
            elif max_cloud_cover < 100.0:
                body["filter-lang"] = "cql2-json"
                body["filter"] = {
                    "op": "<=",
                    "args": [{"property": "eo:cloud_cover"}, float(max_cloud_cover)],
                }

            resp = None
            for attempt in range(3):
                resp = _request_satellite_http(
                    "POST",
                    stac_search_url,
                    timeout=settings.SATELLITE_HTTP_TIMEOUT_SECONDS,
                    json=body,
                )
                if resp.status_code not in {429, 502, 503, 504}:
                    break
                time_mod.sleep(1.2 * (attempt + 1))
            if len(windows) > 2:
                time_mod.sleep(0.35)
            if resp is None or resp.status_code != 200:
                code_s = resp.status_code if resp is not None else "NO_RESP"
                txt_s = resp.text[:200] if resp is not None else ""
                raise RuntimeError(f"CDSE STAC HTTP {code_s}: {txt_s}")
            payload = resp.json()
            raw_features.extend(payload.get("features") or [])

    except Exception as cdse_exc:
        logger.warning("Primary CDSE STAC search encountered network/HTTP error: %s", cdse_exc)
        if not settings.ALLOW_OPEN_COG_FALLBACK:
            raise AppError(
                f"عدم امکان دریافت داده واقعی از کاتالوگ رسمی Copernicus STAC: {cdse_exc}",
                status_code=502,
                code="CDSE_STAC_UNAVAILABLE",
            ) from cdse_exc

        # Fallback to public Copernicus Sentinel-2 L2A Open COG STAC mirror if CDSE STAC endpoint timed out
        fallback_url = f"{settings.OPEN_S2_COG_STAC_URL.rstrip('/')}/search"
        catalog_label = "Copernicus Sentinel-2 L2A (Open-Data COG STAC)"
        used_fallback_catalog = True
        try:
            for dt_interval, win_limit in windows:
                body = {
                    "collections": ["sentinel-2-l2a"],
                    "intersects": aoi_geom,
                    "datetime": dt_interval,
                    "query": {"eo:cloud_cover": {"lte": float(max_cloud_cover)}},
                    "limit": win_limit,
                }
                resp = _request_satellite_http(
                    "POST",
                    fallback_url,
                    timeout=settings.SATELLITE_HTTP_TIMEOUT_SECONDS,
                    json=body,
                )
                if resp.status_code != 200:
                    raise RuntimeError(f"Open COG STAC HTTP {resp.status_code}")
                raw_features.extend(resp.json().get("features") or [])
        except Exception as fb_exc:
            raise AppError(
                f"داده ماهواره‌ای واقعی دریافت نشد؛ دسترسی شبکه به کاتالوگ Copernicus STAC برقرار نیست ({type(fb_exc).__name__}).",
                status_code=502,
                code="SATELLITE_CATALOG_UNREACHABLE",
            ) from fb_exc

    total_found_raw = len(raw_features)

    # Normalize, filter, and deduplicate by physical pass (keeping highest processing baseline e.g. N0511)
    by_pass_key: dict[str, dict[str, Any]] = {}
    low_coverage_filtered = 0
    deduplicated_replaced = 0
    pid_filter = product_id_query.strip().upper() if product_id_query and product_id_query.strip() else None

    for feat in raw_features:
        item = _normalize_cdse_stac_feature(feat, aoi_geom, catalog_label)
        if not item:
            continue

        if item["cloud_cover"] > max_cloud_cover + 1e-6:
            continue

        if valid_months_set and item["acquisition_date"].month not in valid_months_set:
            continue

        if pid_filter and pid_filter not in item["product_id"].upper() and pid_filter not in item["stac_item_id"].upper():
            continue

        if resolution_m is not None:
            has_res = any(b.get("resolution_m") == resolution_m for b in item["bands_json"])
            if not has_res:
                continue

        if item["aoi_coverage_percent"] < min_aoi_coverage:
            low_coverage_filtered += 1
            continue

        pass_key = item["sensing_dedup_key"]
        existing = by_pass_key.get(pass_key)
        if existing is None:
            by_pass_key[pass_key] = item
        else:
            deduplicated_replaced += 1
            if (item["baseline_sort_key"], item["aoi_coverage_percent"]) > (
                existing["baseline_sort_key"],
                existing["aoi_coverage_percent"],
            ):
                by_pass_key[pass_key] = item

    # Sort newest first (or when multi_year_balanced exceeds limit, keep best low-cloud scenes per year then sort newest first)
    all_valid = list(by_pass_key.values())
    if sampling_mode == "multi_year_balanced" and len(all_valid) > limit:
        by_year: dict[int, list[dict[str, Any]]] = {}
        for it in all_valid:
            by_year.setdefault(it["acquisition_date"].year, []).append(it)
        per_yr_quota = max(1, limit // max(1, len(by_year)))
        selected: list[dict[str, Any]] = []
        leftovers: list[dict[str, Any]] = []
        for yr in sorted(by_year.keys(), reverse=True):
            # Prefer highest AOI coverage & lowest cloud cover within each year
            yr_sorted = sorted(by_year[yr], key=lambda x: (x["cloud_cover"], -x["aoi_coverage_percent"]))
            selected.extend(yr_sorted[:per_yr_quota])
            leftovers.extend(yr_sorted[per_yr_quota:])
        if len(selected) < limit and leftovers:
            leftovers.sort(key=lambda x: (x["cloud_cover"], -x["aoi_coverage_percent"]))
            selected.extend(leftovers[: (limit - len(selected))])
        final_items = sorted(selected[:limit], key=lambda x: x["acquisition_date"], reverse=True)
    else:
        final_items = sorted(all_valid, key=lambda x: x["acquisition_date"], reverse=True)[:limit]

    meta = {
        "catalog_source": catalog_label,
        "used_fallback_catalog": used_fallback_catalog,
        "total_found_raw": total_found_raw,
        "deduplicated_count": deduplicated_replaced,
        "low_coverage_filtered_count": low_coverage_filtered,
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "max_cloud_cover": max_cloud_cover,
        "min_aoi_coverage": min_aoi_coverage,
        "months": sorted(valid_months_set) if valid_months_set else None,
        "sampling_mode": sampling_mode,
    }
    return final_items, meta


def resolve_open_cog_assets_for_scene(
    *,
    product_id: str,
    acquisition_date: datetime,
    aoi_geom: dict[str, Any],
    mgrs_tile: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    """
    Matches an official Copernicus Sentinel-2 L2A Product ID against the free public AWS Open Data
    Sentinel-2 L2A COG STAC catalog so exact AOI windows can be streamed via HTTP Range without paid services.
    """
    settings = get_settings()
    if not settings.ALLOW_OPEN_COG_FALLBACK:
        return None

    url = f"{settings.OPEN_S2_COG_STAC_URL.rstrip('/')}/search"
    day_start = acquisition_date.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day_start + timedelta(hours=23, minutes=59, seconds=59)
    dt_range = f"{day_start.strftime('%Y-%m-%dT%H:%M:%SZ')}/{day_end.strftime('%Y-%m-%dT%H:%M:%SZ')}"

    body = {
        "collections": ["sentinel-2-l2a"],
        "intersects": aoi_geom,
        "datetime": dt_range,
        "limit": 15,
    }

    resp = _request_satellite_http(
        "POST",
        url,
        timeout=settings.SATELLITE_HTTP_TIMEOUT_SECONDS,
        json=body,
    )
    if resp.status_code != 200:
        return None
    features = resp.json().get("features") or []

    if not features:
        return None

    # 1. Exact Product URI match
    target_clean = product_id.replace(".SAFE", "").upper()
    best_feat: Optional[dict[str, Any]] = None
    for feat in features:
        p_uri = str((feat.get("properties") or {}).get("s2:product_uri") or "").replace(".SAFE", "").upper()
        if p_uri and p_uri == target_clean:
            best_feat = feat
            break

    # 2. Same day + same MGRS tile match (e.g. if reprocessed baseline N0511 vs N0510 timestamp differs slightly)
    if best_feat is None and mgrs_tile:
        tile_upper = mgrs_tile.upper().lstrip("T")
        for feat in features:
            fid = str(feat.get("id") or "").upper()
            p_uri = str((feat.get("properties") or {}).get("s2:product_uri") or "").upper()
            if tile_upper in fid or f"T{tile_upper}" in p_uri:
                best_feat = feat
                break

    if best_feat is None:
        return None

    norm = _normalize_cdse_stac_feature(
        best_feat,
        aoi_geom,
        "Copernicus Sentinel-2 L2A (Open-Data COG Archive)",
    )
    return norm["assets_json"] if norm else None
