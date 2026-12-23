from concurrent.futures import ThreadPoolExecutor
from datetime import date
import hashlib
import json
import logging
from pathlib import Path
import time as time_mod
from typing import Any, Callable, Optional
import urllib.request
import uuid

import httpx
import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask
from rasterio.transform import Affine, array_bounds
from rasterio.warp import reproject, transform_bounds
from rasterio.windows import Window, from_bounds
from shapely.geometry import shape
from shapely.ops import transform as shapely_transform
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.models.entities import Area, DataFile, DerivedRasterProduct, SatelliteScene
from app.models.enums import RasterProductType, SceneDownloadStatus
from app.services.file_service import get_storage_root, resolve_storage_path
from app.services.satellite_provider import (
    _get_transport_trust_order,
    cdse_token_manager,
    resolve_open_cog_assets_for_scene,
)

logger = logging.getLogger("zagros.satellite.pipeline")

NODATA_FLOAT = -9999.0
NODATA_SCL = 255
PIPELINE_VERSION = "s2-l2a-pipeline-v1"

SCL_CLASS_LABELS_FA: dict[int, str] = {
    0: "فاقد داده (NoData)",
    1: "پیکسل اشباع یا معیوب",
    2: "ناحیه تاریک / سایه توپوگرافی",
    3: "سایه ابر (ماسک‌شده)",
    4: "پوشش گیاهی (معتبر)",
    5: "خاک لخت / غیرگیاهی (معتبر)",
    6: "پهنه آبی (ماسک‌شده)",
    7: "طبقه‌بندی‌نشده (کیفیت متوسط)",
    8: "ابر با احتمال متوسط (ماسک‌شده)",
    9: "ابر با احتمال بالا (ماسک‌شده)",
    10: "ابر نازک سیروس (ماسک‌شده)",
    11: "برف و یخ (ماسک‌شده)",
}

RESAMPLING_MAP = {
    "bilinear": Resampling.bilinear,
    "nearest": Resampling.nearest,
    "cubic": Resampling.cubic,
}


def _required_bands_for_products(product_types: list[str]) -> list[str]:
    needed: set[str] = {"B08", "SCL"}  # B08 defines master 10m grid; SCL provides cloud/shadow classification
    pts = {p.upper() for p in product_types}
    if "RGB" in pts:
        needed.update({"B04", "B03", "B02"})
    if "FALSE_COLOR" in pts:
        needed.update({"B08", "B04", "B03"})
    if "NDVI" in pts:
        needed.update({"B08", "B04"})
    if "NDMI" in pts:
        needed.update({"B08", "B11"})
    if "NDRE" in pts:
        needed.update({"B08", "B05"})
    return sorted(needed)


def _aoi_cache_dir(area_id: int, product_id: str) -> Path:
    d = get_storage_root() / "satellite_cache" / f"area_{area_id}" / product_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _compute_clipped_window(src: rasterio.DatasetReader, aoi_wgs84_geom: dict[str, Any], buffer_m: float = 100.0) -> Window:
    aoi_shape = shape(aoi_wgs84_geom)
    to_src = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
    aoi_proj = shapely_transform(to_src.transform, aoi_shape)
    minx, miny, maxx, maxy = aoi_proj.bounds
    if src.crs and not src.crs.is_geographic:
        minx -= buffer_m
        miny -= buffer_m
        maxx += buffer_m
        maxy += buffer_m
    else:
        pad = 0.001
        minx -= pad
        miny -= pad
        maxx += pad
        maxy += pad

    raw_win = from_bounds(minx, miny, maxx, maxy, transform=src.transform)
    col_off = max(0, int(np.floor(raw_win.col_off)))
    row_off = max(0, int(np.floor(raw_win.row_off)))
    col_end = min(src.width, int(np.ceil(raw_win.col_off + raw_win.width)))
    row_end = min(src.height, int(np.ceil(raw_win.row_off + raw_win.height)))
    width = max(1, col_end - col_off)
    height = max(1, row_end - row_off)
    if col_off >= src.width or row_off >= src.height or width <= 0 or height <= 0:
        raise ValueError("محدوده مطالعاتی با پوشش مکانی این تصویر هم‌پوشانی معتبری ندارد.")
    return Window(col_off=col_off, row_off=row_off, width=width, height=height)


def _fetch_single_band_subset(
    *,
    band_name: str,
    asset_info: dict[str, Any],
    download_mode: str,
    aoi_geom: dict[str, Any],
    cache_dir: Path,
    oidc_token: Optional[str],
) -> tuple[Path, dict[str, Any]]:
    settings = get_settings()
    tif_path = cache_dir / f"{band_name}.tif"
    meta_path = cache_dir / f"{band_name}.meta.json"

    if tif_path.exists() and meta_path.exists() and tif_path.stat().st_size > 0:
        return tif_path, json.loads(meta_path.read_text(encoding="utf-8"))

    env_kwargs: dict[str, Any] = {
        "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
        "GDAL_HTTP_TIMEOUT": str(int(settings.SATELLITE_HTTP_TIMEOUT_SECONDS)),
        "GDAL_HTTP_MAX_RETRY": "2",
    }

    temp_download: Optional[Path] = None
    open_target: Optional[str] = None

    if download_mode == "cdse_s3_direct" and asset_info.get("s3_href"):
        endpoint_clean = settings.CDSE_S3_ENDPOINT.replace("https://", "").replace("http://", "").rstrip("/")
        env_kwargs.update(
            {
                "AWS_S3_ENDPOINT": endpoint_clean,
                "AWS_ACCESS_KEY_ID": settings.CDSE_S3_ACCESS_KEY.strip(),
                "AWS_SECRET_ACCESS_KEY": settings.CDSE_S3_SECRET_KEY.strip(),
                "AWS_VIRTUAL_HOSTING": "FALSE",
                "AWS_HTTPS": "YES",
                "AWS_REGION": "default",
            }
        )
        open_target = str(asset_info["s3_href"])

    elif download_mode == "cdse_oidc_direct" and asset_info.get("https_href") and oidc_token:
        temp_download = cache_dir / f"_tmp_{band_name}_{uuid.uuid4().hex[:6]}.jp2"
        dl_ok = False
        last_dl_err: Optional[Exception] = None
        for trust_mode in _get_transport_trust_order():
            try:
                with httpx.Client(
                    trust_env=trust_mode,
                    timeout=max(90.0, settings.SATELLITE_HTTP_TIMEOUT_SECONDS),
                    follow_redirects=True,
                ) as client:
                    with client.stream(
                        "GET",
                        str(asset_info["https_href"]),
                        headers={"Authorization": f"Bearer {oidc_token}"},
                    ) as resp:
                        if resp.status_code != 200:
                            raise RuntimeError(f"دانلود باند {band_name} از CDSE با کد HTTP {resp.status_code} مواجه شد.")
                        with temp_download.open("wb") as out_f:
                            for chunk in resp.iter_bytes(65536):
                                out_f.write(chunk)
                dl_ok = True
                break
            except Exception as dl_exc:
                last_dl_err = dl_exc
        if not dl_ok and last_dl_err is not None:
            raise last_dl_err
        open_target = str(temp_download)

    else:
        https_href = asset_info.get("https_href") or asset_info.get("href")
        if not https_href or not str(https_href).startswith("http"):
            raise RuntimeError(f"آدرس دانلود معتبر HTTPS برای باند {band_name} یافت نشد.")
        open_target = str(https_href)

    sys_proxies = urllib.request.getproxies()
    raw_sys_proxy = sys_proxies.get("https") or sys_proxies.get("http") or ""
    clean_gdal_proxy = raw_sys_proxy.replace("https://", "").replace("http://", "").strip("/")

    try:
        last_err: Optional[Exception] = None
        for attempt in range(4):
            attempt_env = dict(env_kwargs)
            if attempt >= 2 and clean_gdal_proxy and "GDAL_HTTP_PROXY" not in attempt_env:
                attempt_env["GDAL_HTTP_PROXY"] = clean_gdal_proxy
            try:
                with rasterio.Env(**attempt_env):
                    with rasterio.open(open_target) as src:
                        win = _compute_clipped_window(src, aoi_geom, buffer_m=100.0)
                        win_transform = src.window_transform(win)
                        arr = src.read(1, window=win)
                        profile = {
                            "driver": "GTiff",
                            "height": int(win.height),
                            "width": int(win.width),
                            "count": 1,
                            "dtype": arr.dtype,
                            "crs": src.crs,
                            "transform": win_transform,
                            "compress": "deflate",
                        }
                        if src.nodata is not None:
                            profile["nodata"] = src.nodata

                        with rasterio.open(tif_path, "w", **profile) as dst:
                            dst.write(arr, 1)
                last_err = None
                break
            except Exception as exc:
                last_err = exc
                if attempt < 3:
                    time_mod.sleep(1.0 * (attempt + 1))
        if last_err is not None:
            raise last_err

        band_meta = {
            "band_name": band_name,
            "resolution_m": asset_info.get("resolution_m", 10),
            "scale": asset_info.get("scale", 0.0001),
            "offset": asset_info.get("offset"),
            "boa_offset_applied": bool(asset_info.get("boa_offset_applied", False)),
            "download_mode": download_mode,
        }
        meta_path.write_text(json.dumps(band_meta, ensure_ascii=False), encoding="utf-8")
        return tif_path, band_meta
    finally:
        if temp_download and temp_download.exists():
            temp_download.unlink(missing_ok=True)


def _parse_baseline_float(pb: Optional[str]) -> float:
    if not pb:
        return 0.0
    try:
        return float(str(pb).strip())
    except ValueError:
        return 0.0


def _calibrate_surface_reflectance(
    raw_dn: np.ndarray,
    band_meta: dict[str, Any],
    processing_baseline: Optional[str],
) -> np.ndarray:
    """
    Converts raw Sentinel-2 L2A uint16 DN to physical Bottom-Of-Atmosphere Surface Reflectance [0..1.5],
    preserving sensor NoData (DN == 0 or 65535) strictly as np.nan.
    """
    sr = raw_dn.astype(np.float32)
    invalid_dn = (raw_dn == 0) | (raw_dn >= 65535)

    scale = float(band_meta.get("scale") or 0.0001)
    if band_meta.get("boa_offset_applied"):
        # EarthSearch COG v1 already subtracted the 1000 BOA offset in pixel values
        offset = 0.0
    elif band_meta.get("offset") is not None:
        offset = float(band_meta["offset"])
    else:
        offset = -0.1 if _parse_baseline_float(processing_baseline) >= 4.0 else 0.0

    sr = (sr * scale) + offset
    sr[invalid_dn | (sr <= 0.0) | (sr > 1.5)] = np.nan
    return sr


def _resample_to_master_grid(
    src_arr: np.ndarray,
    src_crs: Any,
    src_transform: Affine,
    dst_shape: tuple[int, int],
    dst_crs: Any,
    dst_transform: Affine,
    resampling: Resampling,
    is_float: bool = True,
    nodata_val: float | int = np.nan,
) -> np.ndarray:
    if (
        src_arr.shape == dst_shape
        and src_crs == dst_crs
        and all(abs(a - b) < 1e-5 for a, b in zip(src_transform, dst_transform))
    ):
        return src_arr.copy()

    if is_float:
        dst = np.full(dst_shape, np.nan, dtype=np.float32)
        reproject(
            source=src_arr.astype(np.float32),
            destination=dst,
            src_transform=src_transform,
            src_crs=src_crs,
            src_nodata=np.nan,
            dst_transform=dst_transform,
            dst_crs=dst_crs,
            dst_nodata=np.nan,
            resampling=resampling,
        )
        return dst

    dst_int = np.full(dst_shape, int(nodata_val), dtype=src_arr.dtype)
    reproject(
        source=src_arr,
        destination=dst_int,
        src_transform=src_transform,
        src_crs=src_crs,
        src_nodata=int(nodata_val),
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        dst_nodata=int(nodata_val),
        resampling=resampling,
    )
    return dst_int


def _stretch_reflectance_to_uint8(band_sr: np.ndarray, vmin: float, vmax: float, gamma: float = 1.12) -> np.ndarray:
    norm = (band_sr - vmin) / max(1e-6, (vmax - vmin))
    norm = np.clip(norm, 0.0, 1.0)
    if gamma != 1.0:
        norm = np.power(norm, 1.0 / gamma)
    out = np.round(norm * 254.0 + 1.0)
    out[np.isnan(band_sr)] = 0
    return out.astype(np.uint8)


def _write_cog_compatible_geotiff_and_register(
    db: Session,
    *,
    arrays: np.ndarray,  # (H, W) or (C, H, W)
    crs: Any,
    transform: Affine,
    nodata: Optional[float | int],
    original_name: str,
    is_categorical: bool = False,
    actor_id: Optional[int] = None,
) -> DataFile:
    if arrays.ndim == 2:
        data = arrays[np.newaxis, :, :]
    else:
        data = arrays

    count, height, width = data.shape
    storage_key = f"{uuid.uuid4().hex}.tif"
    dest_path = resolve_storage_path(storage_key)

    profile: dict[str, Any] = {
        "driver": "GTiff",
        "height": int(height),
        "width": int(width),
        "count": int(count),
        "dtype": data.dtype,
        "crs": crs,
        "transform": transform,
        "compress": "deflate",
    }
    if nodata is not None:
        profile["nodata"] = nodata
    if width >= 256 and height >= 256:
        profile["tiled"] = True
        profile["blockxsize"] = 256
        profile["blockysize"] = 256

    with rasterio.open(dest_path, "w", **profile) as dst:
        dst.write(data)
        if min(width, height) >= 128:
            ov_factors = [f for f in (2, 4, 8) if min(width, height) // f >= 32]
            if ov_factors:
                dst.build_overviews(
                    ov_factors,
                    Resampling.nearest if is_categorical else Resampling.average,
                )

    raw_bytes = dest_path.read_bytes()
    checksum = hashlib.sha256(raw_bytes).hexdigest()

    df = DataFile(
        original_name=original_name[:240],
        storage_key=storage_key,
        mime_type="image/tiff",
        extension="tif",
        size_bytes=len(raw_bytes),
        checksum_sha256=checksum,
        uploaded_by_id=actor_id,
    )
    db.add(df)
    db.flush()
    return df


def _compute_valid_stats(arr: np.ndarray, valid_mask: np.ndarray) -> dict[str, Optional[float]]:
    vals = arr[valid_mask & np.isfinite(arr)]
    if vals.size == 0:
        return {
            "min": None,
            "max": None,
            "mean": None,
            "median": None,
            "std": None,
            "p10": None,
            "p25": None,
            "p75": None,
            "p90": None,
        }
    pcts = np.percentile(vals, [10, 25, 50, 75, 90])
    return {
        "min": round(float(np.min(vals)), 4),
        "max": round(float(np.max(vals)), 4),
        "mean": round(float(np.mean(vals)), 4),
        "median": round(float(pcts[2]), 4),
        "std": round(float(np.std(vals)), 4),
        "p10": round(float(pcts[0]), 4),
        "p25": round(float(pcts[1]), 4),
        "p75": round(float(pcts[3]), 4),
        "p90": round(float(pcts[4]), 4),
    }


def process_single_satellite_scene(
    db: Session,
    *,
    scene: SatelliteScene,
    area: Area,
    requested_products: list[str],
    params: dict[str, Any],
    processing_job_id: Optional[int] = None,
    actor_id: Optional[int] = None,
    stage_callback: Optional[Callable[[str, str], None]] = None,
) -> list[DerivedRasterProduct]:
    """
    Executes the real 10-step Sentinel-2 L2A processing pipeline for one scene clipped strictly to `area`:
    1. Resolve download mode (CDSE S3 / CDSE OIDC / Free Open-Data Copernicus COG mirror) & download AOI band subsets
    2. Extract required bands (B02, B03, B04, B05, B08, B11, SCL, optional CLD)
    3. Verify native metric CRS & reproject AOI polygon
    4. Exact AOI polygon clip
    5. Cloud, shadow, cirrus, snow & water masking via SCL (+ CLD probability if available)
    6. Strict NoData handling (-9999.0 / NaN, never coerced to 0)
    7. Co-register & resample 20m bands (B05, B11) to 10m master grid with documented resampling method
    8. Compute NDVI, NDMI, NDRE, RGB, and FALSE_COLOR products
    9. Write tiled GeoTIFF / COG outputs registered in DataFile
    10. Persist DerivedRasterProduct statistics & quality metadata in database
    """
    settings = get_settings()
    force_reprocess = bool(params.get("force_reprocess", False))
    cloud_mask_enabled = bool(params.get("cloud_mask_enabled", True))
    cloud_prob_threshold = int(params.get("cloud_probability_threshold", 40))
    resampling_name = str(params.get("resampling_method", "bilinear")).lower()
    spectral_resampling = RESAMPLING_MAP.get(resampling_name, Resampling.bilinear)

    req_upper = list(dict.fromkeys([p.upper() for p in requested_products]))

    # Check already existing products if force_reprocess=False
    existing_prods = list(
        db.scalars(
            select(DerivedRasterProduct).where(
                DerivedRasterProduct.scene_id == scene.id,
                DerivedRasterProduct.area_id == area.id,
            )
        ).all()
    )
    existing_by_type = {p.product_type: p for p in existing_prods}
    missing_types = (
        req_upper
        if force_reprocess
        else [pt for pt in req_upper if pt not in existing_by_type]
    )
    if not missing_types and "SCL_MASK" in existing_by_type:
        scene.download_status = SceneDownloadStatus.PROCESSED.value
        db.flush()
        return [existing_by_type[pt] for pt in req_upper if pt in existing_by_type]

    # Step 1: Determine download provider & assets
    if stage_callback:
        stage_callback("downloading", f"دریافت باندهای ماهواره‌ای {scene.product_id[:28]}...")
    scene.download_status = SceneDownloadStatus.DOWNLOADING.value
    db.commit()

    assets_map: dict[str, Any] = dict(scene.assets_json or {})
    oidc_token: Optional[str] = None
    active_data_source = scene.data_source

    if settings.has_cdse_s3_credentials and any(v.get("s3_href") for v in assets_map.values()):
        download_mode = "cdse_s3_direct"
        active_data_source = "Copernicus CDSE S3 (sentinel-2-l2a)"
    elif settings.has_cdse_oidc_credentials and any(v.get("https_href") for v in assets_map.values()):
        download_mode = "cdse_oidc_direct"
        oidc_token = cdse_token_manager.get_access_token()
        active_data_source = "Copernicus CDSE OData/OIDC (sentinel-2-l2a)"
    else:
        # Resolve free public Copernicus Sentinel-2 L2A COG mirror assets matching this exact Product ID
        cog_assets = resolve_open_cog_assets_for_scene(
            product_id=scene.product_id,
            acquisition_date=scene.acquisition_date,
            aoi_geom=area.geom,
            mgrs_tile=scene.mgrs_tile,
        )
        if not cog_assets:
            scene.download_status = SceneDownloadStatus.FAILED.value
            db.commit()
            raise AppError(
                f"داده باندهای تصویر {scene.product_id} بدون اعتبارنامه CDSE در آرشیو عمومی COG یافت نشد.",
                status_code=502,
                code="SCENE_DOWNLOAD_UNAVAILABLE",
            )
        assets_map = cog_assets
        download_mode = "cdse_stac_plus_open_cog"
        active_data_source = "Copernicus Sentinel-2 L2A (CDSE STAC + Open-Data COG)"

    needed_bands = _required_bands_for_products(missing_types if missing_types else req_upper)
    if "CLD" in assets_map:
        needed_bands.append("CLD")

    missing_band_assets = [b for b in needed_bands if b != "CLD" and b not in assets_map]
    if missing_band_assets:
        scene.download_status = SceneDownloadStatus.FAILED.value
        db.commit()
        raise AppError(
            f"باندهای مورد نیاز ({', '.join(missing_band_assets)}) در فراداده تصویر {scene.product_id} موجود نیستند.",
            status_code=400,
            code="MISSING_REQUIRED_BANDS",
        )

    cache_dir = _aoi_cache_dir(area.id, scene.product_id)
    fetched_bands: dict[str, tuple[Path, dict[str, Any]]] = {}

    def _dl_worker(b_key: str) -> tuple[str, Path, dict[str, Any]]:
        p, m = _fetch_single_band_subset(
            band_name=b_key,
            asset_info=assets_map[b_key],
            download_mode=download_mode,
            aoi_geom=area.geom,
            cache_dir=cache_dir,
            oidc_token=oidc_token,
        )
        return b_key, p, m

    bands_to_fetch = [b for b in needed_bands if b in assets_map]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for b_key, b_path, b_meta in pool.map(_dl_worker, bands_to_fetch):
            fetched_bands[b_key] = (b_path, b_meta)

    scene.download_status = SceneDownloadStatus.DOWNLOADED.value
    if stage_callback:
        stage_callback("processing", f"برش AOI، ماسک ابر SCL و محاسبه شاخص‌ها برای {scene.acquisition_date.date().isoformat()}")
    db.commit()

    # Step 2 & 3: Establish 10m Master Grid from B08
    b08_path, b08_meta = fetched_bands["B08"]
    with rasterio.open(b08_path) as src_master:
        master_crs = src_master.crs
        master_transform = src_master.transform
        master_height = src_master.height
        master_width = src_master.width
        b08_raw = src_master.read(1)

    master_shape = (master_height, master_width)
    if not scene.crs_epsg and master_crs:
        epsg_code = master_crs.to_epsg()
        scene.crs_epsg = f"EPSG:{epsg_code}" if epsg_code else master_crs.to_string()

    # Load and calibrate all fetched spectral bands onto the 10m master grid
    calibrated_bands: dict[str, np.ndarray] = {
        "B08": _calibrate_surface_reflectance(b08_raw, b08_meta, scene.processing_baseline)
    }

    for b_key, (b_path, b_meta) in fetched_bands.items():
        if b_key in {"B08", "SCL", "CLD"}:
            continue
        with rasterio.open(b_path) as src_b:
            raw_b = src_b.read(1)
            sr_b = _calibrate_surface_reflectance(raw_b, b_meta, scene.processing_baseline)
            calibrated_bands[b_key] = _resample_to_master_grid(
                sr_b,
                src_crs=src_b.crs,
                src_transform=src_b.transform,
                dst_shape=master_shape,
                dst_crs=master_crs,
                dst_transform=master_transform,
                resampling=spectral_resampling,
                is_float=True,
            )

    # Load categorical SCL (20m -> 10m Nearest Neighbor) and optional CLD probability (20m -> 10m Bilinear)
    scl_path, _ = fetched_bands["SCL"]
    with rasterio.open(scl_path) as src_scl:
        scl_raw = src_scl.read(1)
        scl_10m = _resample_to_master_grid(
            scl_raw,
            src_crs=src_scl.crs,
            src_transform=src_scl.transform,
            dst_shape=master_shape,
            dst_crs=master_crs,
            dst_transform=master_transform,
            resampling=Resampling.nearest,
            is_float=False,
            nodata_val=0,
        )

    cld_10m: Optional[np.ndarray] = None
    if "CLD" in fetched_bands:
        cld_path, _ = fetched_bands["CLD"]
        with rasterio.open(cld_path) as src_cld:
            cld_raw = src_cld.read(1).astype(np.float32)
            cld_10m = _resample_to_master_grid(
                cld_raw,
                src_crs=src_cld.crs,
                src_transform=src_cld.transform,
                dst_shape=master_shape,
                dst_crs=master_crs,
                dst_transform=master_transform,
                resampling=Resampling.bilinear,
                is_float=True,
            )

    # Step 4: Exact AOI Polygon Mask in Master UTM CRS
    to_master = Transformer.from_crs("EPSG:4326", master_crs, always_xy=True)
    aoi_proj_geom = shapely_transform(to_master.transform, shape(area.geom))
    inside_aoi = ~geometry_mask(
        [aoi_proj_geom],
        out_shape=master_shape,
        transform=master_transform,
        invert=False,
        all_touched=False,
    )
    if int(inside_aoi.sum()) == 0:
        inside_aoi = ~geometry_mask(
            [aoi_proj_geom],
            out_shape=master_shape,
            transform=master_transform,
            invert=False,
            all_touched=True,
        )

    total_aoi_pixels = max(1, int(inside_aoi.sum()))

    # Step 5 & 6: Cloud, Shadow, Cirrus, Snow, Water & Sensor NoData Masking
    sensor_nodata = inside_aoi & ((scl_10m == 0) | (scl_10m == 1) | np.isnan(calibrated_bands["B08"]))
    cloud_or_shadow = inside_aoi & (~sensor_nodata) & np.isin(scl_10m, [3, 8, 9, 10, 11])
    if cld_10m is not None:
        cloud_or_shadow = cloud_or_shadow | (
            inside_aoi & (~sensor_nodata) & np.isfinite(cld_10m) & (cld_10m >= float(cloud_prob_threshold))
        )
    water_pixels = inside_aoi & (~sensor_nodata) & (~cloud_or_shadow) & (scl_10m == 6)

    if cloud_mask_enabled:
        valid_land_mask = inside_aoi & (~sensor_nodata) & (~cloud_or_shadow) & (~water_pixels)
    else:
        valid_land_mask = inside_aoi & (~sensor_nodata) & (~water_pixels)

    valid_pixel_pct = round(100.0 * float(valid_land_mask.sum()) / total_aoi_pixels, 2)
    cloud_masked_pct = round(100.0 * float(cloud_or_shadow.sum()) / total_aoi_pixels, 2)
    nodata_pct = round(100.0 * float(sensor_nodata.sum()) / total_aoi_pixels, 2)

    master_bounds = array_bounds(master_height, master_width, master_transform)
    wgs84_bounds = [
        round(float(c), 6)
        for c in transform_bounds(master_crs, "EPSG:4326", *master_bounds, densify_pts=21)
    ]
    crs_str = scene.crs_epsg or str(master_crs)
    acq_date: date = scene.acquisition_date.date()

    common_proc_params = {
        "pipeline_version": PIPELINE_VERSION,
        "download_mode": download_mode,
        "cloud_mask_enabled": cloud_mask_enabled,
        "scl_excluded_classes": [0, 1, 3, 6, 8, 9, 10, 11] if cloud_mask_enabled else [0, 1, 6],
        "cloud_probability_threshold": cloud_prob_threshold if cld_10m is not None else None,
        "processing_baseline": scene.processing_baseline,
        "total_aoi_pixels_10m": total_aoi_pixels,
    }

    def _upsert_product(
        p_type: str,
        df: DataFile,
        res_m: float,
        resamp_desc: str,
        stats: dict[str, Optional[float]],
        extra_params: Optional[dict[str, Any]] = None,
    ) -> DerivedRasterProduct:
        old = existing_by_type.get(p_type)
        merged_params = {**common_proc_params, **(extra_params or {})}
        if old:
            old.processing_job_id = processing_job_id
            old.crs = crs_str
            old.wgs84_bounds_json = wgs84_bounds
            old.width = master_width
            old.height = master_height
            old.resolution_m = res_m
            old.resampling_method = resamp_desc
            old.valid_pixel_percent = valid_pixel_pct
            old.cloud_masked_percent = cloud_masked_pct
            old.nodata_percent = nodata_pct
            old.min_value = stats["min"]
            old.max_value = stats["max"]
            old.mean_value = stats["mean"]
            old.median_value = stats["median"]
            old.std_value = stats["std"]
            old.p10_value = stats["p10"]
            old.p25_value = stats["p25"]
            old.p75_value = stats["p75"]
            old.p90_value = stats["p90"]
            old.file_id = df.id
            old.data_source = active_data_source
            old.processing_params_json = merged_params
            db.flush()
            return old

        prod = DerivedRasterProduct(
            project_id=area.project_id,
            area_id=area.id,
            scene_id=scene.id,
            processing_job_id=processing_job_id,
            product_type=p_type,
            acquisition_date=acq_date,
            crs=crs_str,
            wgs84_bounds_json=wgs84_bounds,
            width=master_width,
            height=master_height,
            resolution_m=res_m,
            resampling_method=resamp_desc,
            valid_pixel_percent=valid_pixel_pct,
            cloud_masked_percent=cloud_masked_pct,
            nodata_percent=nodata_pct,
            min_value=stats["min"],
            max_value=stats["max"],
            mean_value=stats["mean"],
            median_value=stats["median"],
            std_value=stats["std"],
            p10_value=stats["p10"],
            p25_value=stats["p25"],
            p75_value=stats["p75"],
            p90_value=stats["p90"],
            file_id=df.id,
            data_source=active_data_source,
            processing_params_json=merged_params,
            is_demo=False,
        )
        db.add(prod)
        db.flush()
        existing_by_type[p_type] = prod
        return prod

    # Always persist/update 10m-aligned SCL_MASK inside AOI for fast pixel inspection
    if force_reprocess or RasterProductType.SCL_MASK.value not in existing_by_type:
        scl_clipped = np.where(inside_aoi, scl_10m, NODATA_SCL).astype(np.uint8)
        scl_df = _write_cog_compatible_geotiff_and_register(
            db,
            arrays=scl_clipped,
            crs=master_crs,
            transform=master_transform,
            nodata=NODATA_SCL,
            original_name=f"{scene.product_id}_area{area.id}_SCL.tif",
            is_categorical=True,
            actor_id=actor_id,
        )
        _upsert_product(
            RasterProductType.SCL_MASK.value,
            scl_df,
            res_m=10.0,
            resamp_desc="nearest_20m_to_10m",
            stats={k: None for k in ["min", "max", "mean", "median", "std", "p10", "p25", "p75", "p90"]},
        )

    # Step 8, 9, 10: Generate requested analytical & visual products
    empty_stats: dict[str, Optional[float]] = {
        k: None for k in ["min", "max", "mean", "median", "std", "p10", "p25", "p75", "p90"]
    }

    for p_type in missing_types:
        if p_type == RasterProductType.RGB.value:
            r_u8 = _stretch_reflectance_to_uint8(calibrated_bands["B04"], 0.01, 0.30, gamma=1.15)
            g_u8 = _stretch_reflectance_to_uint8(calibrated_bands["B03"], 0.01, 0.30, gamma=1.15)
            b_u8 = _stretch_reflectance_to_uint8(calibrated_bands["B02"], 0.01, 0.30, gamma=1.15)
            vis_valid = inside_aoi & (~sensor_nodata) & (r_u8 > 0) & (g_u8 > 0) & (b_u8 > 0)
            alpha = np.where(vis_valid, 255, 0).astype(np.uint8)
            rgba = np.stack(
                [
                    np.where(vis_valid, r_u8, 0),
                    np.where(vis_valid, g_u8, 0),
                    np.where(vis_valid, b_u8, 0),
                    alpha,
                ],
                axis=0,
            )
            df = _write_cog_compatible_geotiff_and_register(
                db,
                arrays=rgba,
                crs=master_crs,
                transform=master_transform,
                nodata=None,
                original_name=f"{scene.product_id}_area{area.id}_RGB.tif",
                actor_id=actor_id,
            )
            _upsert_product(
                p_type,
                df,
                res_m=10.0,
                resamp_desc="native_10m",
                stats=empty_stats,
                extra_params={"bands": ["B04", "B03", "B02"], "stretch": [0.01, 0.30], "gamma": 1.15},
            )

        elif p_type == RasterProductType.FALSE_COLOR.value:
            nir_u8 = _stretch_reflectance_to_uint8(calibrated_bands["B08"], 0.01, 0.45, gamma=1.10)
            red_u8 = _stretch_reflectance_to_uint8(calibrated_bands["B04"], 0.01, 0.30, gamma=1.12)
            grn_u8 = _stretch_reflectance_to_uint8(calibrated_bands["B03"], 0.01, 0.30, gamma=1.12)
            vis_valid = inside_aoi & (~sensor_nodata) & (nir_u8 > 0) & (red_u8 > 0) & (grn_u8 > 0)
            alpha = np.where(vis_valid, 255, 0).astype(np.uint8)
            rgba = np.stack(
                [
                    np.where(vis_valid, nir_u8, 0),
                    np.where(vis_valid, red_u8, 0),
                    np.where(vis_valid, grn_u8, 0),
                    alpha,
                ],
                axis=0,
            )
            df = _write_cog_compatible_geotiff_and_register(
                db,
                arrays=rgba,
                crs=master_crs,
                transform=master_transform,
                nodata=None,
                original_name=f"{scene.product_id}_area{area.id}_FALSE_COLOR.tif",
                actor_id=actor_id,
            )
            _upsert_product(
                p_type,
                df,
                res_m=10.0,
                resamp_desc="native_10m",
                stats=empty_stats,
                extra_params={"bands": ["B08", "B04", "B03"], "stretch_nir": [0.01, 0.45]},
            )

        elif p_type in {RasterProductType.NDVI.value, RasterProductType.NDMI.value, RasterProductType.NDRE.value}:
            b_nir = calibrated_bands["B08"]
            if p_type == RasterProductType.NDVI.value:
                b_other = calibrated_bands["B04"]
                resamp_desc = "native_10m"
                formula_str = "(B08 - B04) / (B08 + B04)"
                native_bands = {"B08": "10m", "B04": "10m"}
            elif p_type == RasterProductType.NDMI.value:
                b_other = calibrated_bands["B11"]
                resamp_desc = f"{resampling_name}_20m_to_10m"
                formula_str = "(B08 - B11) / (B08 + B11)"
                native_bands = {"B08": "10m", "B11": "20m_resampled_to_10m"}
            else:
                b_other = calibrated_bands["B05"]
                resamp_desc = f"{resampling_name}_20m_to_10m"
                formula_str = "(B08 - B05) / (B08 + B05)"
                native_bands = {"B08": "10m", "B05": "20m_resampled_to_10m"}

            denom = b_nir + b_other
            idx_valid = valid_land_mask & np.isfinite(b_nir) & np.isfinite(b_other) & (np.abs(denom) > 1e-6)
            out_arr = np.full(master_shape, NODATA_FLOAT, dtype=np.float32)
            with np.errstate(divide="ignore", invalid="ignore"):
                ratio = (b_nir - b_other) / denom
            out_arr[idx_valid] = np.clip(ratio[idx_valid], -1.0, 1.0).astype(np.float32)

            stats = _compute_valid_stats(out_arr, idx_valid)
            df = _write_cog_compatible_geotiff_and_register(
                db,
                arrays=out_arr,
                crs=master_crs,
                transform=master_transform,
                nodata=NODATA_FLOAT,
                original_name=f"{scene.product_id}_area{area.id}_{p_type}.tif",
                actor_id=actor_id,
            )
            _upsert_product(
                p_type,
                df,
                res_m=10.0,
                resamp_desc=resamp_desc,
                stats=stats,
                extra_params={"formula": formula_str, "band_resolutions": native_bands, "nodata_value": NODATA_FLOAT},
            )

    scene.download_status = SceneDownloadStatus.PROCESSED.value
    db.commit()
    return [existing_by_type[pt] for pt in req_upper if pt in existing_by_type]
