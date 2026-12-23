from datetime import date, datetime, time, timezone
import json
import math
from pathlib import Path
from typing import Any, Optional
import warnings

import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask, shapes
from rasterio.transform import Affine
from rasterio.warp import reproject
from shapely.geometry import mapping, shape
from shapely.ops import transform as shapely_transform
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.db.spatial import validate_and_normalize_geojson_geometry
from app.models.entities import Area, DerivedRasterProduct, SatelliteScene
from app.models.enums import DataQualityLevel, RasterProductType
from app.processing.anomaly_detector import DetectedAnomalyCandidate, _min_distance_deg_to_plots
from app.processing.satellite_pipeline import NODATA_FLOAT, _write_cog_compatible_geotiff_and_register
from app.services.file_service import resolve_storage_path

SATELLITE_ANOMALY_LIMITATIONS = [
    "خروجی صرفاً «پهنه مشکوک به تغییر پوشش گیاهی (ناهنجاری قابل بررسی)» است و تشخیص قطعی بیماری یا زوال بلوط محسوب نمی‌شود.",
    "افت شاخص‌های طیفی ممکن است ناشی از تنش خشکسالی فصلی، تفاوت فنولوژیک، آتش‌سوزی، تغییر کاربری، چرای دام یا سایه توپوگرافی باشد.",
    "تأیید نهایی علت تغییر منوط به بررسی کارشناس جنگل و بازدید میدانی است.",
]


def _parse_period_bounds(period_str: str) -> tuple[date, date]:
    """Parses 'YYYY', 'YYYY-MM', 'YYYY-MM-DD', or 'YYYY-MM-DD/YYYY-MM-DD' into (start_date, end_date)."""
    s = period_str.strip()
    if "/" in s:
        p1, p2 = [p.strip() for p in s.split("/", 1)]
        d1, _ = _parse_period_bounds(p1)
        _, d2 = _parse_period_bounds(p2)
        return d1, d2
    if len(s) == 4 and s.isdigit():
        yr = int(s)
        return date(yr, 1, 1), date(yr, 12, 31)
    if len(s) == 7 and s[4] == "-":
        yr, mo = int(s[:4]), int(s[5:7])
        end_d = date(yr, 12, 31) if mo == 12 else (date(yr, mo + 1, 1) - date.resolution)
        return date(yr, mo, 1), end_d
    d = date.fromisoformat(s[:10])
    return d, d


def _read_product_aligned(
    tif_path: Path,
    dst_shape: tuple[int, int],
    dst_crs: Any,
    dst_transform: Affine,
) -> np.ndarray:
    with rasterio.open(tif_path) as src:
        if (
            (src.height, src.width) == dst_shape
            and src.crs == dst_crs
            and all(abs(a - b) < 1e-5 for a, b in zip(src.transform, dst_transform))
        ):
            arr = src.read(1).astype(np.float32)
        else:
            arr = np.full(dst_shape, np.nan, dtype=np.float32)
            reproject(
                source=rasterio.band(src, 1),
                destination=arr,
                src_transform=src.transform,
                src_crs=src.crs,
                src_nodata=src.nodata if src.nodata is not None else NODATA_FLOAT,
                dst_transform=dst_transform,
                dst_crs=dst_crs,
                dst_nodata=np.nan,
                resampling=Resampling.bilinear,
            )
    arr[arr <= -9000.0] = np.nan
    return arr


def _spatial_sector_label_fa(patch_centroid_wgs84: Any, aoi_centroid_wgs84: Any) -> str:
    dx = patch_centroid_wgs84.x - aoi_centroid_wgs84.x
    dy = patch_centroid_wgs84.y - aoi_centroid_wgs84.y
    ns = "شمالی" if dy > 0.001 else ("جنوبی" if dy < -0.001 else "میانی")
    ew = "شرقی" if dx > 0.001 else ("غربی" if dx < -0.001 else "")
    return f"{ns} {ew}".strip()


def run_satellite_raster_anomaly_detection(
    db: Session,
    *,
    area: Area,
    indices: list[str],
    baseline_period: str,
    comparison_period: str,
    sample_plot_geoms: list[dict[str, Any]],
    params: dict[str, Any],
    actor_id: Optional[int] = None,
    analysis_run_id: Optional[int] = None,
    method_version: str = "s2-timeseries-anomaly-v1",
) -> tuple[list[DetectedAnomalyCandidate], dict[str, Any], Optional[DerivedRasterProduct]]:
    """
    Executes pixel-wise & contiguous-patch vegetation change detection on real processed Sentinel-2 L2A GeoTIFFs.
    Never fabricates coordinates or synthetic values.
    """
    base_from, base_to = _parse_period_bounds(baseline_period)
    comp_from, comp_to = _parse_period_bounds(comparison_period)

    same_season_only = bool(params.get("same_season_only", True))
    min_valid_pct = float(params.get("min_valid_pixel_percent", 25.0))
    min_patch_area_ha = float(params.get("min_patch_area_ha", 0.15))
    min_baseline_ndvi = float(params.get("min_baseline_ndvi", 0.07))

    thresholds = {
        "NDVI": float(params.get("ndvi_drop_threshold", params.get("change_threshold", -0.08))),
        "NDMI": float(params.get("ndmi_drop_threshold", params.get("change_threshold", -0.07))),
        "NDRE": float(params.get("ndre_drop_threshold", params.get("change_threshold", -0.06))),
    }

    req_indices = [idx.upper() for idx in indices if idx.upper() in {"NDVI", "NDMI", "NDRE"}]
    if not req_indices:
        req_indices = ["NDVI", "NDMI"]
    primary_idx = req_indices[0]

    # Load all processed scenes for this AOI
    all_scenes = list(
        db.scalars(
            select(SatelliteScene)
            .options(joinedload(SatelliteScene.derived_products).joinedload(DerivedRasterProduct.data_file))
            .where(SatelliteScene.area_id == area.id, SatelliteScene.download_status == "processed")
            .order_by(SatelliteScene.acquisition_date.asc())
        ).unique().all()
    )

    if not all_scenes:
        raise ValueError(
            "QUALITY_STOP: هیچ تصویر ماهواره‌ای پردازش‌شده‌ای برای این محدوده مطالعاتی یافت نشد. ابتدا تصاویر Sentinel-2 را دریافت و پردازش کنید."
        )

    comp_scenes = [
        s for s in all_scenes if comp_from <= s.acquisition_date.date() <= comp_to
    ]
    if not comp_scenes:
        raise ValueError(
            f"QUALITY_STOP: هیچ تصویر پردازش‌شده‌ای در دوره مورد بررسی ({comp_from.isoformat()} تا {comp_to.isoformat()}) وجود ندارد."
        )

    base_scenes = [
        s for s in all_scenes if base_from <= s.acquisition_date.date() <= base_to and s.id not in {cs.id for cs in comp_scenes}
    ]
    effective_same_season = same_season_only
    if same_season_only and base_scenes and comp_scenes:
        # Bilateral seasonal matching: restrict BOTH baseline and comparison scenes to a common phenological window
        # (preferring peak green oak canopy months June-September when present in both periods)
        season_buckets = [
            {6, 7, 8, 9},   # Summer peak oak canopy (highest priority in Zagros)
            {3, 4, 5},      # Spring canopy flush
            {10, 11},       # Autumn
            {12, 1, 2},     # Winter
        ]
        matched_base: list[SatelliteScene] = []
        matched_comp: list[SatelliteScene] = []
        for bucket in season_buckets:
            b_cand = [s for s in base_scenes if s.acquisition_date.month in bucket]
            c_cand = [s for s in comp_scenes if s.acquisition_date.month in bucket]
            if b_cand and c_cand:
                matched_base = b_cand
                matched_comp = c_cand
                break

        if not matched_base or not matched_comp:
            # Try mutual +/- 1 month overlap
            base_months = {s.acquisition_date.month for s in base_scenes}
            comp_months = {s.acquisition_date.month for s in comp_scenes}
            exp_comp = {m2 for m in comp_months for m2 in (((m - 2) % 12) + 1, m, (m % 12) + 1)}
            exp_base = {m2 for m in base_months for m2 in (((m - 2) % 12) + 1, m, (m % 12) + 1)}
            b_cand = [s for s in base_scenes if s.acquisition_date.month in exp_comp]
            c_cand = [s for s in comp_scenes if s.acquisition_date.month in exp_base]
            if b_cand and c_cand:
                matched_base = b_cand
                matched_comp = c_cand

        if matched_base and matched_comp:
            base_scenes = matched_base
            comp_scenes = matched_comp
        else:
            effective_same_season = False

    if not base_scenes:
        raise ValueError(
            f"QUALITY_STOP: هیچ تصویر پردازش‌شده معتبری در دوره خط مبنا ({base_from.isoformat()} تا {base_to.isoformat()}) یافت نشد."
        )

    # Filter scenes by min_valid_pixel_percent and locate master 10m raster grid
    def _scene_prod_map(sc: SatelliteScene) -> dict[str, DerivedRasterProduct]:
        return {p.product_type: p for p in (sc.derived_products or []) if p.data_file}

    valid_base_scenes = [
        s for s in base_scenes
        if any(
            p.valid_pixel_percent >= min_valid_pct
            for k, p in _scene_prod_map(s).items()
            if k in req_indices
        )
    ]
    valid_comp_scenes = [
        s for s in comp_scenes
        if any(
            p.valid_pixel_percent >= min_valid_pct
            for k, p in _scene_prod_map(s).items()
            if k in req_indices
        )
    ]

    if not valid_base_scenes or not valid_comp_scenes:
        raise ValueError(
            f"QUALITY_STOP: تعداد تصاویر دارای پیکسل بدون ابر کافی (حداقل {min_valid_pct}%) در خط مبنا یا دوره بررسی ناکافی است."
        )

    # Establish master grid from first valid comparison product
    ref_prod: Optional[DerivedRasterProduct] = None
    for sc in valid_comp_scenes:
        pm = _scene_prod_map(sc)
        if primary_idx in pm:
            ref_prod = pm[primary_idx]
            break
    if ref_prod is None:
        raise ValueError(f"QUALITY_STOP: لایه شاخص {primary_idx} در تصاویر پردازش‌شده دوره بررسی یافت نشد.")

    ref_path = resolve_storage_path(ref_prod.data_file.storage_key)
    with rasterio.open(ref_path) as src_ref:
        master_crs = src_ref.crs
        master_transform = src_ref.transform
        master_shape = (src_ref.height, src_ref.width)
        wgs84_bounds = ref_prod.wgs84_bounds_json

    # Stack and compute pixel-wise Baseline Median, Comparison Median, Delta, and Persistence per index
    index_stats_rasters: dict[str, dict[str, np.ndarray]] = {}
    available_indices: list[str] = []

    for idx_name in req_indices:
        b_arrays: list[np.ndarray] = []
        for sc in valid_base_scenes:
            pm = _scene_prod_map(sc)
            if idx_name in pm:
                p_path = resolve_storage_path(pm[idx_name].data_file.storage_key)
                if p_path.exists():
                    b_arrays.append(_read_product_aligned(p_path, master_shape, master_crs, master_transform))

        c_arrays: list[np.ndarray] = []
        for sc in valid_comp_scenes:
            pm = _scene_prod_map(sc)
            if idx_name in pm:
                p_path = resolve_storage_path(pm[idx_name].data_file.storage_key)
                if p_path.exists():
                    c_arrays.append(_read_product_aligned(p_path, master_shape, master_crs, master_transform))

        if not b_arrays or not c_arrays:
            continue

        b_stack = np.stack(b_arrays, axis=0)
        c_stack = np.stack(c_arrays, axis=0)

        with warnings.catch_warnings(), np.errstate(all="ignore"):
            warnings.filterwarnings("ignore", r"All-NaN (slice|axis) encountered")
            b_med = np.nanmedian(b_stack, axis=0).astype(np.float32)
            c_med = np.nanmedian(c_stack, axis=0).astype(np.float32)
            b_count = np.sum(np.isfinite(b_stack), axis=0).astype(np.int16)
            c_count = np.sum(np.isfinite(c_stack), axis=0).astype(np.int16)
            delta = (c_med - b_med).astype(np.float32)

            thr = thresholds[idx_name]
            drops = np.sum(
                np.isfinite(c_stack) & np.isfinite(b_med[np.newaxis, :, :]) & ((c_stack - b_med[np.newaxis, :, :]) <= thr),
                axis=0,
            )
            persistence = np.where(c_count > 0, drops / np.maximum(1, c_count), 0.0).astype(np.float32)

        available_indices.append(idx_name)
        index_stats_rasters[idx_name] = {
            "base_median": b_med,
            "comp_median": c_med,
            "delta": delta,
            "base_count": b_count,
            "comp_count": c_count,
            "persistence": persistence,
        }

    if not available_indices:
        raise ValueError("QUALITY_STOP: فایل‌های GeoTIFF شاخص‌ها برای مقایسه خط مبنا و دوره بررسی در دسترس نیستند.")

    primary_idx = available_indices[0]
    prim = index_stats_rasters[primary_idx]

    # Persist real TEMPORAL_CHANGE GeoTIFF for primary index so Map can serve XYZ tiles for this AnalysisRun
    delta_out = np.where(np.isfinite(prim["delta"]), prim["delta"], NODATA_FLOAT).astype(np.float32)
    valid_delta_mask = np.isfinite(prim["delta"])
    total_valid_px = max(1, int(valid_delta_mask.sum()))

    chg_df = _write_cog_compatible_geotiff_and_register(
        db,
        arrays=delta_out,
        crs=master_crs,
        transform=master_transform,
        nodata=NODATA_FLOAT,
        original_name=f"area{area.id}_{primary_idx}_CHANGE_{base_from.year}_to_{comp_to.year}.tif",
        actor_id=actor_id,
    )
    delta_vals = prim["delta"][valid_delta_mask]
    change_product = DerivedRasterProduct(
        project_id=area.project_id,
        area_id=area.id,
        scene_id=valid_comp_scenes[-1].id,
        analysis_run_id=analysis_run_id,
        product_type=RasterProductType.TEMPORAL_CHANGE.value,
        acquisition_date=valid_comp_scenes[-1].acquisition_date.date(),
        comparison_date=valid_base_scenes[-1].acquisition_date.date(),
        crs=ref_prod.crs,
        wgs84_bounds_json=wgs84_bounds,
        width=master_shape[1],
        height=master_shape[0],
        resolution_m=10.0,
        resampling_method="pixelwise_median_difference",
        valid_pixel_percent=round(100.0 * float(valid_delta_mask.sum()) / max(1, master_shape[0] * master_shape[1]), 2),
        cloud_masked_percent=0.0,
        nodata_percent=0.0,
        min_value=round(float(np.min(delta_vals)), 4) if delta_vals.size else None,
        max_value=round(float(np.max(delta_vals)), 4) if delta_vals.size else None,
        mean_value=round(float(np.mean(delta_vals)), 4) if delta_vals.size else None,
        median_value=round(float(np.median(delta_vals)), 4) if delta_vals.size else None,
        std_value=round(float(np.std(delta_vals)), 4) if delta_vals.size else None,
        file_id=chg_df.id,
        data_source="Copernicus Sentinel-2 L2A Time-Series Change Engine",
        processing_params_json={
            "metric": primary_idx,
            "baseline_scenes": [s.product_id for s in valid_base_scenes],
            "comparison_scenes": [s.product_id for s in valid_comp_scenes],
            "same_season_only": effective_same_season,
        },
        is_demo=False,
    )
    db.add(change_product)
    db.flush()

    # Build pixel-level candidate decline mask:
    # Must have valid observations in both periods, baseline vegetated cover (if NDVI available), and negative deviation <= threshold
    vegetated_mask = np.ones(master_shape, dtype=bool)
    if "NDVI" in index_stats_rasters:
        ndvi_base = index_stats_rasters["NDVI"]["base_median"]
        vegetated_mask = np.isfinite(ndvi_base) & (ndvi_base >= min_baseline_ndvi)

    prim_thr = thresholds[primary_idx]
    direct_drop = prim["delta"] <= prim_thr

    # Multi-index & relative canopy loss detector for sparse-to-dense Zagros oak woodlands:
    # Captures patches with >= 20% relative NDVI canopy loss co-occurring with NDMI or NDRE stress
    multi_spectral_drop = np.zeros(master_shape, dtype=bool)
    if "NDVI" in index_stats_rasters and len(available_indices) >= 2:
        ndvi_b = index_stats_rasters["NDVI"]["base_median"]
        ndvi_d = index_stats_rasters["NDVI"]["delta"]
        with np.errstate(divide="ignore", invalid="ignore"):
            rel_ndvi = np.where(ndvi_b >= 0.11, ndvi_d / np.maximum(0.11, ndvi_b), 0.0)
        aux_stress = np.zeros(master_shape, dtype=bool)
        for aux_k in ("NDMI", "NDRE"):
            if aux_k in index_stats_rasters:
                aux_d = index_stats_rasters[aux_k]["delta"]
                aux_stress = aux_stress | (np.isfinite(aux_d) & (aux_d <= thresholds[aux_k] * 0.72))
        multi_spectral_drop = (
            np.isfinite(ndvi_b)
            & (ndvi_b >= max(min_baseline_ndvi, 0.11))
            & (rel_ndvi <= -0.22)
            & (ndvi_d <= prim_thr * 0.75)
            & aux_stress
        )

    decline_mask = (
        valid_delta_mask
        & vegetated_mask
        & (prim["base_count"] >= 1)
        & (prim["comp_count"] >= 1)
        & (direct_drop | multi_spectral_drop)
        & (prim["persistence"] >= 0.5)
    )

    # Pre-load aligned historical rasters across ALL processed dates of this AOI for fast per-patch time-series extraction
    chronological_history: list[dict[str, Any]] = []
    for sc in all_scenes:
        pm = _scene_prod_map(sc)
        entry: dict[str, Any] = {
            "scene_id": sc.id,
            "product_id": sc.product_id,
            "date": sc.acquisition_date.date().isoformat(),
            "cloud_cover": sc.cloud_cover,
            "rgb_product_id": pm["RGB"].id if "RGB" in pm else None,
            "false_color_product_id": pm["FALSE_COLOR"].id if "FALSE_COLOR" in pm else None,
            "ndvi_product_id": pm["NDVI"].id if "NDVI" in pm else None,
            "rasters": {},
        }
        for idx_k in available_indices:
            if idx_k in pm:
                pp = resolve_storage_path(pm[idx_k].data_file.storage_key)
                if pp.exists():
                    entry["rasters"][idx_k] = _read_product_aligned(pp, master_shape, master_crs, master_transform)
        if entry["rasters"]:
            chronological_history.append(entry)

    # Extract contiguous spatial patches via 8-connected raster vectorization
    to_wgs84 = Transformer.from_crs(master_crs, "EPSG:4326", always_xy=True)
    aoi_wgs84_shape = shape(area.geom)
    aoi_centroid = aoi_wgs84_shape.centroid

    best_base_scene = min(valid_base_scenes, key=lambda s: s.cloud_cover)
    best_comp_scene = min(valid_comp_scenes, key=lambda s: s.cloud_cover)
    best_base_pm = _scene_prod_map(best_base_scene)
    best_comp_pm = _scene_prod_map(best_comp_scene)

    raw_patches: list[tuple[Any, Any, float]] = []
    if np.any(decline_mask):
        for geom_utm_dict, val in shapes(decline_mask.astype(np.uint8), mask=decline_mask, transform=master_transform, connectivity=8):
            if int(val) != 1:
                continue
            poly_utm = shape(geom_utm_dict)
            if poly_utm.is_empty:
                continue
            # Lightly smooth 10m pixel stair-steps (~3.5m in UTM) while preserving true patch shape
            smoothed_utm = poly_utm.simplify(3.5, preserve_topology=True)
            if smoothed_utm.is_empty or not smoothed_utm.is_valid:
                smoothed_utm = poly_utm.buffer(0)
            poly_wgs84 = shapely_transform(to_wgs84.transform, smoothed_utm)
            poly_wgs84 = poly_wgs84.intersection(aoi_wgs84_shape)
            if poly_wgs84.is_empty or poly_wgs84.geom_type not in {"Polygon", "MultiPolygon"}:
                continue
            try:
                norm_geojson, _, patch_ha = validate_and_normalize_geojson_geometry(
                    json.loads(json.dumps(mapping(poly_wgs84)))
                )
            except ValueError:
                continue
            if patch_ha >= min_patch_area_ha:
                raw_patches.append((poly_utm, norm_geojson, patch_ha))

    # Rank patches by area & severity and keep top 25 distinct patches
    candidates: list[DetectedAnomalyCandidate] = []
    for patch_idx, (poly_utm, norm_geojson, patch_ha) in enumerate(raw_patches):
        p_mask = ~geometry_mask([poly_utm], out_shape=master_shape, transform=master_transform, invert=False, all_touched=True)
        p_valid = p_mask & valid_delta_mask
        if not np.any(p_valid):
            continue

        base_val = float(np.nanmedian(prim["base_median"][p_valid]))
        comp_val = float(np.nanmedian(prim["comp_median"][p_valid]))
        chg_val = round(comp_val - base_val, 4)
        persist_val = float(np.nanmean(prim["persistence"][p_valid]))

        # Check multi-index values and agreement across NDVI, NDMI, NDRE
        supporting_indices: list[str] = []
        per_index_metrics: dict[str, Any] = {}
        for idx_k in available_indices:
            st_r = index_stats_rasters[idx_k]
            iv_mask = p_mask & np.isfinite(st_r["delta"])
            if not np.any(iv_mask):
                continue
            ib = round(float(np.nanmedian(st_r["base_median"][iv_mask])), 4)
            ic = round(float(np.nanmedian(st_r["comp_median"][iv_mask])), 4)
            idiff = round(ic - ib, 4)
            per_index_metrics[idx_k] = {
                "baseline_median": ib,
                "comparison_median": ic,
                "change_value": idiff,
            }
            if idiff <= thresholds[idx_k] * 0.85:
                supporting_indices.append(idx_k)

        if not supporting_indices:
            supporting_indices = [primary_idx]

        # Extract real historical time-series for this exact polygon patch across all dates
        patch_ts: list[dict[str, Any]] = []
        first_change_date: Optional[str] = None
        last_observed_date: Optional[str] = None

        for h_item in chronological_history:
            pt_entry: dict[str, Any] = {
                "date": h_item["date"],
                "source": h_item["product_id"][:26],
                "scene_id": h_item["scene_id"],
            }
            if primary_idx in h_item["rasters"]:
                arr_h = h_item["rasters"][primary_idx]
                hv = arr_h[p_mask & np.isfinite(arr_h)]
                if hv.size == 0:
                    continue
                v_med = round(float(np.median(hv)), 4)
                pt_entry["value"] = v_med
                for idx_k in available_indices:
                    if idx_k in h_item["rasters"]:
                        kv = h_item["rasters"][idx_k][p_mask & np.isfinite(h_item["rasters"][idx_k])]
                        if kv.size > 0:
                            pt_entry[idx_k.lower()] = round(float(np.median(kv)), 4)
                patch_ts.append(pt_entry)
                last_observed_date = h_item["date"]
                if (
                    h_item["date"] >= comp_from.isoformat()
                    and (v_med - base_val) <= prim_thr * 0.85
                    and first_change_date is None
                ):
                    first_change_date = h_item["date"]

        if first_change_date is None and valid_comp_scenes:
            first_change_date = valid_comp_scenes[0].acquisition_date.date().isoformat()
        if last_observed_date is None and valid_comp_scenes:
            last_observed_date = valid_comp_scenes[-1].acquisition_date.date().isoformat()

        # Quality, confidence, and uncertainty quantification
        obs_total = len(valid_base_scenes) + len(valid_comp_scenes)
        avg_cloud = round(
            sum(s.cloud_cover for s in (valid_base_scenes + valid_comp_scenes)) / max(1, obs_total), 1
        )
        flags: list[str] = []
        uncertainty_reasons: list[str] = []
        if obs_total < 4:
            flags.append("limited_temporal_observations")
            uncertainty_reasons.append(f"تعداد مشاهدات زمانی محدود ({obs_total} تصویر)")
        if not effective_same_season:
            flags.append("cross_season_comparison")
            uncertainty_reasons.append("مقایسه غیرهم‌فصل (احتمال اثر فنولوژیک)")
        if len(supporting_indices) == 1 and len(available_indices) > 1:
            flags.append("single_index_signal")
            uncertainty_reasons.append(f"افت عمدتاً در شاخص {supporting_indices[0]} مشاهده شده و در سایر شاخص‌ها خفیف است")
        if avg_cloud > 20.0:
            flags.append("moderate_scene_cloudiness")
            uncertainty_reasons.append("حضور ابر در بخش‌هایی از صحنه ماهواره‌ای")

        multi_idx_bonus = min(1.0, len(supporting_indices) / max(1, min(2, len(available_indices))))
        obs_factor = min(1.0, obs_total / 6.0)
        season_factor = 1.0 if effective_same_season else 0.7
        confidence_score = round(
            min(0.96, max(0.30, 0.40 * obs_factor + 0.35 * multi_idx_bonus + 0.25 * season_factor)), 2
        )

        if confidence_score >= 0.75:
            q_level = DataQualityLevel.HIGH.value
            uncertainty_level = "low"
        elif confidence_score >= 0.55:
            q_level = DataQualityLevel.MEDIUM.value
            uncertainty_level = "medium"
        else:
            q_level = DataQualityLevel.LOW.value
            uncertainty_level = "high"

        # Priority Score Components [0..1]
        s_intensity = min(1.0, abs(chg_val) / 0.25)
        s_persistence = min(1.0, max(0.2, persist_val))
        s_extent = min(1.0, math.log1p(max(patch_ha, 0.1)) / math.log1p(15.0))
        dist_deg = _min_distance_deg_to_plots(norm_geojson, sample_plot_geoms)
        s_proximity = 0.5 if dist_deg is None else round(max(0.15, min(1.0, 1.0 - (dist_deg / 0.12))), 3)

        raw_priority = (
            0.35 * s_intensity
            + 0.20 * s_persistence
            + 0.15 * s_extent
            + 0.15 * multi_idx_bonus
            + 0.15 * confidence_score
        )
        priority_score = round(max(0.10, min(0.99, raw_priority)), 2)
        if priority_score >= 0.70:
            priority_label = "اولویت بررسی بالا"
        elif priority_score >= 0.45:
            priority_label = "اولویت بررسی متوسط"
        else:
            priority_label = "اولویت بررسی پایین"

        severe_thr = prim_thr * 1.8
        signal = "severe_negative_deviation" if chg_val <= severe_thr else "moderate_negative_deviation"

        sector = _spatial_sector_label_fa(shape(norm_geojson).centroid, aoi_centroid)
        loc_title = f"پهنه مشکوک به تغییر پوشش گیاهی — بخش {sector} ({area.name})"
        rel_pct = round((chg_val / max(0.01, abs(base_val))) * 100.0, 1)

        priority_reason = (
            f"افت پایدار شاخص‌های ({'، '.join(supporting_indices)}) در مساحت {patch_ha:.2f} هکتار "
            f"با تداوم {int(round(persist_val * 100))}% در مشاهدات دوره بررسی و ضریب اطمینان داده {int(round(confidence_score * 100))}%."
        )
        explanation = (
            f"ناهنجاری قابل بررسی کارشناسی در «{loc_title}»: میانه شاخص {primary_idx} از {base_val:.3f} در خط مبنا "
            f"به {comp_val:.3f} در دوره بررسی تغییر کرده است ({chg_val:+.3f} معادل {rel_pct:+.1f}%). "
            f"شاخص‌های مؤثر: {', '.join(supporting_indices)}. تاریخ شروع مشاهده تغییر: {first_change_date} | آخرین مشاهده: {last_observed_date}. "
            f"دلیل اولویت‌بندی بازدید: {priority_reason} "
            f"توجه: این خروجی تشخیص بیماری یا زوال قطعی بلوط نیست و نیازمند بررسی کارشناس است."
        )

        candidates.append(
            DetectedAnomalyCandidate(
                location_title=loc_title[:178],
                geom=norm_geojson,
                area_ha=patch_ha,
                metric=primary_idx,
                baseline_value=round(base_val, 4),
                comparison_value=round(comp_val, 4),
                change_value=chg_val,
                algorithm_signal=signal,
                priority_score=priority_score,
                priority_label=priority_label,
                priority_breakdown={
                    "formula": "satellite_patch_weighted_v1",
                    "priority_reason": priority_reason,
                    "components": {
                        "intensity": round(s_intensity, 3),
                        "persistence": round(s_persistence, 3),
                        "extent": round(s_extent, 3),
                        "multi_index_agreement": round(multi_idx_bonus, 3),
                        "proximity_to_sample_plots": round(s_proximity, 3),
                        "data_quality_factor": round(confidence_score, 3),
                    },
                },
                metric_values={
                    "metric": primary_idx,
                    "baseline_mean": round(base_val, 4),
                    "comparison_mean": round(comp_val, 4),
                    "change_value": chg_val,
                    "relative_change_percent": rel_pct,
                    "per_index": per_index_metrics,
                },
                evidence={
                    "classification_title": "پهنه مشکوک به تغییر پوشش گیاهی — ناهنجاری قابل بررسی",
                    "metric": primary_idx,
                    "supporting_indices": supporting_indices,
                    "first_observed_at": first_change_date,
                    "last_observed_at": last_observed_date,
                    "baseline_period": f"{base_from.isoformat()}/{base_to.isoformat()}",
                    "comparison_period": f"{comp_from.isoformat()}/{comp_to.isoformat()}",
                    "change_value": chg_val,
                    "persistence_ratio": round(persist_val, 3),
                    "observation_count": obs_total,
                    "priority_reason": priority_reason,
                    "source_datasets": [s.product_id for s in (valid_base_scenes + valid_comp_scenes)],
                    "visual_evidence": {
                        "baseline_scene_id": best_base_scene.id,
                        "baseline_date": best_base_scene.acquisition_date.date().isoformat(),
                        "baseline_rgb_product_id": best_base_pm["RGB"].id if "RGB" in best_base_pm else None,
                        "baseline_false_color_product_id": best_base_pm["FALSE_COLOR"].id if "FALSE_COLOR" in best_base_pm else None,
                        "baseline_ndvi_product_id": best_base_pm["NDVI"].id if "NDVI" in best_base_pm else None,
                        "comparison_scene_id": best_comp_scene.id,
                        "comparison_date": best_comp_scene.acquisition_date.date().isoformat(),
                        "comparison_rgb_product_id": best_comp_pm["RGB"].id if "RGB" in best_comp_pm else None,
                        "comparison_false_color_product_id": best_comp_pm["FALSE_COLOR"].id if "FALSE_COLOR" in best_comp_pm else None,
                        "comparison_ndvi_product_id": best_comp_pm["NDVI"].id if "NDVI" in best_comp_pm else None,
                        "temporal_change_product_id": change_product.id,
                    },
                    "time_series": patch_ts,
                },
                data_quality=q_level,
                data_quality_detail={
                    "level": q_level,
                    "confidence_score": confidence_score,
                    "uncertainty_level": uncertainty_level,
                    "uncertainty_reasons": uncertainty_reasons,
                    "same_season_comparison": effective_same_season,
                    "flags": flags,
                    "average_cloud_cover_percent": avg_cloud,
                    "observation_count": obs_total,
                    "baseline_scenes_count": len(valid_base_scenes),
                    "comparison_scenes_count": len(valid_comp_scenes),
                },
                explanation=explanation,
                limitations=list(SATELLITE_ANOMALY_LIMITATIONS),
                is_demo=False,
            )
        )

    candidates.sort(key=lambda c: (c.priority_score, c.area_ha), reverse=True)
    candidates = candidates[:25]

    decline_px_count = int(decline_mask.sum())
    summary = {
        "analysis_mode": "satellite_raster_timeseries",
        "primary_metric": primary_idx,
        "evaluated_indices": available_indices,
        "same_season_only": effective_same_season,
        "baseline_scenes_count": len(valid_base_scenes),
        "comparison_scenes_count": len(valid_comp_scenes),
        "baseline_scene_ids": [s.id for s in valid_base_scenes],
        "comparison_scene_ids": [s.id for s in valid_comp_scenes],
        "source_products": [s.product_id for s in (valid_base_scenes + valid_comp_scenes)],
        "total_valid_pixels_10m": total_valid_px,
        "decline_flagged_pixels_10m": decline_px_count,
        "decline_area_ha_raw": round(decline_px_count * 0.01, 2),
        "detected_anomalies_count": len(candidates),
        "temporal_change_product_id": change_product.id,
        "method_version": method_version,
        "thresholds": thresholds,
        "is_demo": False,
    }
    return candidates, summary, change_product
