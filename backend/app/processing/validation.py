import csv
from dataclasses import dataclass, field
from datetime import date
import io
import json
from pathlib import Path
import sqlite3
import tempfile
from typing import Any, Optional
import zipfile

import numpy as np
from openpyxl import load_workbook
from pyproj import CRS, Transformer
import rasterio
from rasterio.warp import transform_bounds
import shapefile
from shapely.geometry import Point, box, mapping

from app.db.spatial import normalize_crs_string, validate_and_normalize_geojson_geometry
from app.models.enums import DataQualityLevel, DatasetFormat, DatasetType, ValidationStatus


@dataclass
class ValidationOutcome:
    dataset_type: str
    file_format: str
    crs: Optional[str] = None
    bbox: Optional[list[float]] = None
    feature_count: int = 0
    validation_status: str = ValidationStatus.VALID.value
    quality_level: str = DataQualityLevel.HIGH.value
    quality_flags: list[str] = field(default_factory=list)
    errors: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    extracted_records: list[dict[str, Any]] = field(default_factory=list)


def detect_format_from_extension(ext: str) -> tuple[str, str]:
    ext = ext.lower().lstrip(".")
    if ext in {"geojson", "json"}:
        return DatasetFormat.GEOJSON.value, DatasetType.VECTOR.value
    if ext == "csv":
        return DatasetFormat.CSV.value, DatasetType.TABULAR.value
    if ext == "xlsx":
        return DatasetFormat.EXCEL.value, DatasetType.TABULAR.value
    if ext in {"tif", "tiff"}:
        return DatasetFormat.GEOTIFF.value, DatasetType.RASTER.value
    if ext == "zip":
        return DatasetFormat.SHAPEFILE.value, DatasetType.VECTOR.value
    if ext == "gpkg":
        return DatasetFormat.GEOPACKAGE.value, DatasetType.VECTOR.value
    raise ValueError(f"فرمت '.{ext}' برای مجموعه داده مکانی/پایش پشتیبانی نمی‌شود.")


def _parse_optional_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        f = float(val)
        if np.isnan(f) or np.isinf(f):
            return None
        return f
    except (ValueError, TypeError):
        return None


def _extract_observation_props(props: dict[str, Any], geom: dict[str, Any], idx: int) -> dict[str, Any]:
    lower_map = {str(k).strip().lower(): v for k, v in props.items()}
    obs_date = (
        lower_map.get("date")
        or lower_map.get("observed_at")
        or lower_map.get("acquisition_date")
        or lower_map.get("period")
    )
    ndvi = _parse_optional_float(lower_map.get("ndvi"))
    ndmi = _parse_optional_float(lower_map.get("ndmi"))
    red = _parse_optional_float(lower_map.get("red") or lower_map.get("b04") or lower_map.get("band_red"))
    nir = _parse_optional_float(lower_map.get("nir") or lower_map.get("b08") or lower_map.get("band_nir"))
    swir = _parse_optional_float(lower_map.get("swir") or lower_map.get("b11") or lower_map.get("band_swir"))
    canopy = _parse_optional_float(
        lower_map.get("canopy_cover") or lower_map.get("crown_cover_percent") or lower_map.get("canopy")
    )
    cloud_pct = _parse_optional_float(lower_map.get("cloud_cover") or lower_map.get("cloud_pct"))

    return {
        "index": idx,
        "zone_id": str(
            lower_map.get("zone_id")
            or lower_map.get("plot_code")
            or lower_map.get("stand_id")
            or lower_map.get("id")
            or f"unit_{idx + 1}"
        ),
        "title": str(
            lower_map.get("name")
            or lower_map.get("title")
            or lower_map.get("stand_name")
            or lower_map.get("plot_code")
            or f"پهنه پایش {idx + 1}"
        ),
        "date": str(obs_date).strip() if obs_date is not None else None,
        "ndvi": ndvi,
        "ndmi": ndmi,
        "red": red,
        "nir": nir,
        "swir": swir,
        "canopy_cover": canopy,
        "cloud_cover": cloud_pct,
        "species": str(lower_map.get("species") or "بلوط ایرانی (Quercus brantii)"),
        "elevation_m": _parse_optional_float(lower_map.get("elevation_m") or lower_map.get("elevation")),
        "canopy_condition": str(lower_map.get("canopy_condition") or "healthy"),
        "severity": str(lower_map.get("severity") or "none"),
        "geometry": geom,
    }


def _update_overall_bbox(current: Optional[list[float]], candidate: list[float]) -> list[float]:
    if current is None:
        return list(candidate)
    return [
        round(min(current[0], candidate[0]), 6),
        round(min(current[1], candidate[1]), 6),
        round(max(current[2], candidate[2]), 6),
        round(max(current[3], candidate[3]), 6),
    ]


def _validate_geojson(file_path: Path, declared_crs: Optional[str]) -> ValidationOutcome:
    outcome = ValidationOutcome(dataset_type=DatasetType.VECTOR.value, file_format=DatasetFormat.GEOJSON.value)
    try:
        raw_text = file_path.read_text(encoding="utf-8-sig")
        doc = json.loads(raw_text)
    except Exception as exc:
        outcome.validation_status = ValidationStatus.INVALID.value
        outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
        outcome.errors.append({"item": "file", "code": "INVALID_JSON", "message": f"فایل JSON/GeoJSON معتبر نیست: {exc}"})
        return outcome

    if not isinstance(doc, dict) or "type" not in doc:
        outcome.validation_status = ValidationStatus.INVALID.value
        outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
        outcome.errors.append({"item": "root", "code": "NOT_GEOJSON", "message": "ساختار ریشه GeoJSON فاقد فیلد type است."})
        return outcome

    # Detect CRS
    crs_raw: Optional[str] = declared_crs
    if "crs" in doc:
        crs_obj = doc.get("crs")
        if crs_obj is None:
            outcome.validation_status = ValidationStatus.QUARANTINED.value
            outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
            outcome.quality_flags.append("missing_crs")
            outcome.errors.append(
                {"item": "crs", "code": "MISSING_CRS", "message": "مقدار CRS صراحتاً خالی (null) است؛ داده در قرنطینه قرار گرفت."}
            )
            return outcome
        if isinstance(crs_obj, dict):
            crs_raw = crs_obj.get("properties", {}).get("name") or crs_raw
    elif not crs_raw:
        # RFC 7946 GeoJSON defaults to WGS84 (EPSG:4326), verified against coordinate bounds below
        crs_raw = "EPSG:4326"
        outcome.metadata["crs_source"] = "rfc7946_default_wgs84"

    try:
        norm_crs = normalize_crs_string(crs_raw)
        outcome.crs = "EPSG:4326"
        outcome.metadata["original_crs"] = norm_crs
    except ValueError as exc:
        outcome.validation_status = ValidationStatus.QUARANTINED.value
        outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
        outcome.quality_flags.append("invalid_crs")
        outcome.errors.append({"item": "crs", "code": "INVALID_CRS", "message": str(exc)})
        return outcome

    features: list[dict[str, Any]] = []
    if doc["type"] == "FeatureCollection":
        raw_features = doc.get("features")
        if not isinstance(raw_features, list) or len(raw_features) == 0:
            outcome.validation_status = ValidationStatus.QUARANTINED.value
            outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
            outcome.errors.append({"item": "features", "code": "EMPTY_FEATURES", "message": "مجموعه عوارض GeoJSON خالی است."})
            return outcome
        features = raw_features
    elif doc["type"] == "Feature":
        features = [doc]
    else:
        features = [{"type": "Feature", "properties": {}, "geometry": doc}]

    valid_records: list[dict[str, Any]] = []
    overall_bbox: Optional[list[float]] = None
    cloud_warnings = 0
    missing_dates = 0

    for idx, feat in enumerate(features):
        if not isinstance(feat, dict) or not feat.get("geometry"):
            outcome.errors.append(
                {"item": f"feature[{idx}]", "code": "NULL_GEOMETRY", "message": f"عارضه شماره {idx + 1} فاقد هندسه است."}
            )
            continue
        try:
            norm_geom, bbox, _ = validate_and_normalize_geojson_geometry(feat["geometry"], source_crs=norm_crs)
            overall_bbox = _update_overall_bbox(overall_bbox, bbox)
            props = feat.get("properties") if isinstance(feat.get("properties"), dict) else {}
            rec = _extract_observation_props(props, norm_geom, idx)

            # Validate index range if present
            for metric_key in ("ndvi", "ndmi"):
                val = rec.get(metric_key)
                if val is not None and (val < -1.0 or val > 1.0):
                    outcome.errors.append(
                        {
                            "item": f"feature[{idx}]",
                            "code": "INDEX_OUT_OF_RANGE",
                            "message": f"مقدار شاخص {metric_key.upper()} ({val}) در عارضه {idx + 1} خارج از بازه [-1, 1] است.",
                        }
                    )

            if rec.get("cloud_cover") is not None and rec["cloud_cover"] > 35.0:
                cloud_warnings += 1
            if not rec.get("date"):
                missing_dates += 1
            if len(valid_records) < 500:
                valid_records.append(rec)
        except ValueError as exc:
            outcome.errors.append({"item": f"feature[{idx}]", "code": "INVALID_GEOMETRY", "message": str(exc)})

    outcome.feature_count = len(valid_records)
    outcome.bbox = overall_bbox
    outcome.extracted_records = valid_records
    outcome.metadata["total_input_features"] = len(features)
    outcome.metadata["valid_features"] = len(valid_records)

    if cloud_warnings > 0:
        outcome.quality_flags.append("partial_cloud_cover")
    if missing_dates == len(features) and len(features) > 0:
        outcome.quality_flags.append("no_feature_timestamp")

    if len(valid_records) == 0 or len(outcome.errors) > 0:
        outcome.validation_status = ValidationStatus.QUARANTINED.value
        outcome.quality_level = DataQualityLevel.LOW.value if valid_records else DataQualityLevel.INSUFFICIENT.value
        outcome.quality_flags.append("quarantined_due_to_validation_errors")
    else:
        outcome.validation_status = ValidationStatus.VALID.value
        outcome.quality_level = DataQualityLevel.MEDIUM.value if cloud_warnings > 0 else DataQualityLevel.HIGH.value

    return outcome


def _validate_tabular_rows(
    rows: list[dict[str, Any]],
    file_format: str,
    declared_crs: Optional[str],
) -> ValidationOutcome:
    outcome = ValidationOutcome(dataset_type=DatasetType.TABULAR.value, file_format=file_format)
    if not rows:
        outcome.validation_status = ValidationStatus.QUARANTINED.value
        outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
        outcome.errors.append({"item": "rows", "code": "EMPTY_TABLE", "message": "فایل جدولی فاقد ردیف داده است."})
        return outcome

    try:
        norm_crs = normalize_crs_string(declared_crs or "EPSG:4326")
    except ValueError as exc:
        outcome.validation_status = ValidationStatus.QUARANTINED.value
        outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
        outcome.errors.append({"item": "crs", "code": "INVALID_CRS", "message": str(exc)})
        return outcome

    sample_keys = {str(k).strip().lower() for k in rows[0].keys() if k is not None}
    lon_col = next((k for k in ("lon", "longitude", "lng", "x") if k in sample_keys), None)
    lat_col = next((k for k in ("lat", "latitude", "y") if k in sample_keys), None)
    date_col = next((k for k in ("date", "observed_at", "acquisition_date", "period") if k in sample_keys), None)

    outcome.metadata["columns"] = sorted(sample_keys)

    if not lon_col or not lat_col:
        outcome.validation_status = ValidationStatus.QUARANTINED.value
        outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
        outcome.quality_flags.append("missing_coordinates")
        outcome.errors.append(
            {
                "item": "header",
                "code": "MISSING_COORDINATE_COLUMNS",
                "message": "ستون‌های مختصات مکانی (lon/lat یا x/y) یافت نشد؛ داده طبق قاعده کسب‌وکار در قرنطینه قرار گرفت.",
            }
        )
        return outcome

    if not date_col:
        outcome.quality_flags.append("missing_date_column")
        outcome.errors.append(
            {
                "item": "header",
                "code": "MISSING_TEMPORAL_COLUMN",
                "message": "ستون تاریخ یا دوره زمانی (date / observed_at / period) یافت نشد؛ ورود به تحلیل زمانی مسدود و داده قرنطینه شد.",
            }
        )

    overall_bbox: Optional[list[float]] = None
    valid_records: list[dict[str, Any]] = []

    for idx, raw_row in enumerate(rows):
        row_num = idx + 2  # 1-based + header
        lower_row = {str(k).strip().lower(): v for k, v in raw_row.items() if k is not None}
        x_val = _parse_optional_float(lower_row.get(lon_col))
        y_val = _parse_optional_float(lower_row.get(lat_col))

        if x_val is None or y_val is None:
            outcome.errors.append(
                {"item": f"row[{row_num}]", "code": "MISSING_COORD_VALUE", "message": f"ردیف {row_num}: مختصات خالی یا نامعتبر است."}
            )
            continue

        pt_geojson = {"type": "Point", "coordinates": [x_val, y_val]}
        try:
            norm_geom, bbox, _ = validate_and_normalize_geojson_geometry(pt_geojson, source_crs=norm_crs)
            overall_bbox = _update_overall_bbox(overall_bbox, bbox)
            rec = _extract_observation_props(lower_row, norm_geom, idx)

            for metric_key in ("ndvi", "ndmi"):
                m_val = rec.get(metric_key)
                if m_val is not None and (m_val < -1.0 or m_val > 1.0):
                    outcome.errors.append(
                        {
                            "item": f"row[{row_num}]",
                            "code": "INDEX_OUT_OF_RANGE",
                            "message": f"ردیف {row_num}: مقدار {metric_key.upper()} ({m_val}) خارج از بازه مجاز [-1, 1] است.",
                        }
                    )

            if date_col and not rec.get("date"):
                outcome.errors.append(
                    {"item": f"row[{row_num}]", "code": "MISSING_DATE_VALUE", "message": f"ردیف {row_num}: مقدار تاریخ خالی است."}
                )

            if len(valid_records) < 500:
                valid_records.append(rec)
        except ValueError as exc:
            outcome.errors.append({"item": f"row[{row_num}]", "code": "INVALID_COORDINATES", "message": f"ردیف {row_num}: {exc}"})

    outcome.crs = "EPSG:4326"
    outcome.bbox = overall_bbox
    outcome.feature_count = len(valid_records)
    outcome.extracted_records = valid_records
    outcome.metadata["total_rows"] = len(rows)

    if outcome.errors or len(valid_records) == 0:
        outcome.validation_status = ValidationStatus.QUARANTINED.value
        outcome.quality_level = DataQualityLevel.LOW.value if valid_records else DataQualityLevel.INSUFFICIENT.value
        outcome.quality_flags.append("quarantined_due_to_row_errors")
    else:
        outcome.validation_status = ValidationStatus.VALID.value
        outcome.quality_level = DataQualityLevel.HIGH.value

    return outcome


def _validate_csv(file_path: Path, declared_crs: Optional[str]) -> ValidationOutcome:
    try:
        text = file_path.read_text(encoding="utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        rows = list(reader)
    except Exception as exc:
        return ValidationOutcome(
            dataset_type=DatasetType.TABULAR.value,
            file_format=DatasetFormat.CSV.value,
            validation_status=ValidationStatus.INVALID.value,
            quality_level=DataQualityLevel.INSUFFICIENT.value,
            errors=[{"item": "file", "code": "CSV_PARSE_ERROR", "message": f"خطا در خواندن فایل CSV: {exc}"}],
        )
    return _validate_tabular_rows(rows, DatasetFormat.CSV.value, declared_crs)


def _validate_excel(file_path: Path, declared_crs: Optional[str]) -> ValidationOutcome:
    try:
        wb = load_workbook(filename=file_path, read_only=True, data_only=True)
        ws = wb.active
        raw_iter = ws.iter_rows(values_only=True)
        headers_row = next(raw_iter, None)
        if not headers_row:
            wb.close()
            return _validate_tabular_rows([], DatasetFormat.EXCEL.value, declared_crs)
        headers = [str(h).strip() if h is not None else f"col_{i}" for i, h in enumerate(headers_row)]
        rows: list[dict[str, Any]] = []
        for vals in raw_iter:
            if all(v is None or str(v).strip() == "" for v in vals):
                continue
            row_dict: dict[str, Any] = {}
            for i, h in enumerate(headers):
                v = vals[i] if i < len(vals) else None
                if isinstance(v, date):
                    v = v.isoformat()
                row_dict[h] = v
            rows.append(row_dict)
        wb.close()
    except Exception as exc:
        return ValidationOutcome(
            dataset_type=DatasetType.TABULAR.value,
            file_format=DatasetFormat.EXCEL.value,
            validation_status=ValidationStatus.INVALID.value,
            quality_level=DataQualityLevel.INSUFFICIENT.value,
            errors=[{"item": "file", "code": "EXCEL_PARSE_ERROR", "message": f"خطا در خواندن فایل Excel: {exc}"}],
        )
    return _validate_tabular_rows(rows, DatasetFormat.EXCEL.value, declared_crs)


def _validate_geotiff(file_path: Path) -> ValidationOutcome:
    outcome = ValidationOutcome(dataset_type=DatasetType.RASTER.value, file_format=DatasetFormat.GEOTIFF.value)
    try:
        with rasterio.open(file_path) as src:
            outcome.metadata = {
                "width": src.width,
                "height": src.height,
                "band_count": src.count,
                "dtypes": [str(dt) for dt in src.dtypes],
                "nodata": src.nodata,
                "resolution": [round(float(src.res[0]), 6), round(float(src.res[1]), 6)],
                "band_descriptions": list(src.descriptions),
            }
            if src.crs is None:
                outcome.validation_status = ValidationStatus.QUARANTINED.value
                outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
                outcome.quality_flags.append("missing_crs")
                outcome.errors.append(
                    {
                        "item": "crs",
                        "code": "MISSING_RASTER_CRS",
                        "message": "فایل GeoTIFF فاقد تعریف سیستم تصویر (CRS) است و وارد قرنطینه شد.",
                    }
                )
                return outcome

            epsg = src.crs.to_epsg()
            outcome.crs = f"EPSG:{epsg}" if epsg else src.crs.to_string()
            wgs84_bounds = transform_bounds(src.crs, "EPSG:4326", *src.bounds, densify_pts=16)
            outcome.bbox = [round(float(b), 6) for b in wgs84_bounds]

            # Inspect pixel validity & extract coarse spatial blocks for real NDVI/NDMI computation
            band1 = src.read(1, masked=True)
            total_px = int(band1.size)
            valid_px = int(band1.count())
            valid_ratio = (valid_px / total_px) if total_px > 0 else 0.0
            outcome.metadata["valid_pixel_ratio"] = round(valid_ratio, 4)

            if valid_px == 0:
                outcome.validation_status = ValidationStatus.QUARANTINED.value
                outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
                outcome.quality_flags.append("all_nodata")
                outcome.errors.append(
                    {"item": "pixels", "code": "ALL_NODATA", "message": "تمامی پیکسل‌های تصویر رستری فاقد مقدار معتبر (NoData) هستند."}
                )
                return outcome

            # Sample up to 4x4 spatial grid blocks across raster so Analysis Engine can compute real band indices
            grid_n = min(4, src.height, src.width)
            band_arrays = [src.read(b_idx, masked=True).astype("float64") for b_idx in range(1, min(src.count, 4) + 1)]
            transformer = Transformer.from_crs(src.crs, "EPSG:4326", always_xy=True)

            row_edges = np.linspace(0, src.height, grid_n + 1, dtype=int)
            col_edges = np.linspace(0, src.width, grid_n + 1, dtype=int)
            records: list[dict[str, Any]] = []
            block_idx = 0

            for r_i in range(grid_n):
                for c_i in range(grid_n):
                    r0, r1 = int(row_edges[r_i]), int(row_edges[r_i + 1])
                    c0, c1 = int(col_edges[c_i]), int(col_edges[c_i + 1])
                    b1_slice = band_arrays[0][r0:r1, c0:c1]
                    if b1_slice.count() == 0:
                        continue

                    # Geographic polygon of this raster cell block
                    x_min, y_max = src.xy(r0, c0, offset="ul")
                    x_max, y_min = src.xy(max(r1 - 1, r0), max(c1 - 1, c0), offset="lr")
                    lon_min, lat_min = transformer.transform(x_min, y_min)
                    lon_max, lat_max = transformer.transform(x_max, y_max)
                    poly_geom = json.loads(json.dumps(mapping(box(min(lon_min, lon_max), min(lat_min, lat_max), max(lon_min, lon_max), max(lat_min, lat_max)))))

                    rec: dict[str, Any] = {
                        "index": block_idx,
                        "zone_id": f"raster_cell_{r_i + 1}_{c_i + 1}",
                        "title": f"سلول رستری ({r_i + 1}، {c_i + 1})",
                        "geometry": poly_geom,
                    }
                    # Convention:
                    # - If >=3 bands: Band1=Red, Band2=NIR, Band3=SWIR
                    # - If 2 bands: Band1=Red (or NIR), check description; standard 2-band spectral test: Band1=Red, Band2=NIR
                    # - If 1 band: Precomputed spectral index (NDVI/NDMI)
                    if len(band_arrays) >= 3:
                        rec["red"] = round(float(band_arrays[0][r0:r1, c0:c1].mean()), 6)
                        rec["nir"] = round(float(band_arrays[1][r0:r1, c0:c1].mean()), 6)
                        rec["swir"] = round(float(band_arrays[2][r0:r1, c0:c1].mean()), 6)
                    elif len(band_arrays) == 2:
                        desc1 = (src.descriptions[0] or "").lower()
                        desc2 = (src.descriptions[1] or "").lower()
                        if "swir" in desc2:
                            rec["nir"] = round(float(band_arrays[0][r0:r1, c0:c1].mean()), 6)
                            rec["swir"] = round(float(band_arrays[1][r0:r1, c0:c1].mean()), 6)
                        else:
                            rec["red"] = round(float(band_arrays[0][r0:r1, c0:c1].mean()), 6)
                            rec["nir"] = round(float(band_arrays[1][r0:r1, c0:c1].mean()), 6)
                    else:
                        val_mean = float(b1_slice.mean())
                        rec["ndvi"] = round(val_mean, 6)
                        rec["ndmi"] = round(val_mean, 6)

                    records.append(rec)
                    block_idx += 1

            outcome.feature_count = len(records)
            outcome.extracted_records = records
            if valid_ratio < 0.5:
                outcome.quality_level = DataQualityLevel.LOW.value
                outcome.quality_flags.append("high_nodata_or_cloud_mask")
            elif valid_ratio < 0.85:
                outcome.quality_level = DataQualityLevel.MEDIUM.value
                outcome.quality_flags.append("partial_nodata")
            else:
                outcome.quality_level = DataQualityLevel.HIGH.value
            outcome.validation_status = ValidationStatus.VALID.value
            return outcome

    except Exception as exc:
        outcome.validation_status = ValidationStatus.INVALID.value
        outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
        outcome.errors.append({"item": "raster", "code": "GEOTIFF_READ_ERROR", "message": f"خطا در خوانش GeoTIFF: {exc}"})
        return outcome


def _validate_shapefile_zip(file_path: Path) -> ValidationOutcome:
    outcome = ValidationOutcome(dataset_type=DatasetType.VECTOR.value, file_format=DatasetFormat.SHAPEFILE.value)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        with zipfile.ZipFile(file_path, "r") as zf:
            zf.extractall(tmp_path)

        shp_files = list(tmp_path.rglob("*.shp"))
        if not shp_files:
            outcome.validation_status = ValidationStatus.QUARANTINED.value
            outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
            outcome.errors.append({"item": "zip", "code": "MISSING_SHP", "message": "فایل .shp در آرشیو فشرده یافت نشد."})
            return outcome

        shp_file = shp_files[0]
        shx_file = shp_file.with_suffix(".shx")
        dbf_file = shp_file.with_suffix(".dbf")
        prj_file = shp_file.with_suffix(".prj")

        missing_companions = [ext for ext, p in ((".shx", shx_file), (".dbf", dbf_file), (".prj", prj_file)) if not p.exists()]
        if missing_companions:
            outcome.validation_status = ValidationStatus.QUARANTINED.value
            outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
            outcome.quality_flags.append("missing_shapefile_companions")
            outcome.errors.append(
                {
                    "item": "companions",
                    "code": "INCOMPLETE_SHAPEFILE",
                    "message": f"فایل‌های همراه ضروری Shapefile یافت نشدند: {', '.join(missing_companions)} (وجود فایل .prj برای CRS الزامی است).",
                }
            )
            return outcome

        try:
            wkt = prj_file.read_text(encoding="utf-8", errors="ignore").strip()
            parsed_crs = CRS.from_wkt(wkt)
            epsg = parsed_crs.to_epsg()
            source_crs = f"EPSG:{epsg}" if epsg else parsed_crs.to_string()
        except Exception as exc:
            outcome.validation_status = ValidationStatus.QUARANTINED.value
            outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
            outcome.errors.append({"item": "prj", "code": "INVALID_PRJ_CRS", "message": f"فایل .prj سیستم تصویر معتبری ندارد: {exc}"})
            return outcome

        try:
            sf = shapefile.Reader(str(shp_file))
            field_names = [f[0] for f in sf.fields[1:]]
            overall_bbox: Optional[list[float]] = None
            records: list[dict[str, Any]] = []

            for idx, shape_rec in enumerate(sf.iterShapeRecords()):
                geom_iface = shape_rec.shape.__geo_interface__
                props = dict(zip(field_names, shape_rec.record))
                try:
                    norm_geom, bbox, _ = validate_and_normalize_geojson_geometry(geom_iface, source_crs=source_crs)
                    overall_bbox = _update_overall_bbox(overall_bbox, bbox)
                    if len(records) < 500:
                        records.append(_extract_observation_props(props, norm_geom, idx))
                except ValueError as exc:
                    outcome.errors.append({"item": f"feature[{idx}]", "code": "INVALID_GEOMETRY", "message": str(exc)})

            sf.close()
            outcome.crs = "EPSG:4326"
            outcome.metadata["original_crs"] = source_crs
            outcome.metadata["fields"] = field_names
            outcome.bbox = overall_bbox
            outcome.feature_count = len(records)
            outcome.extracted_records = records
            if outcome.errors or len(records) == 0:
                outcome.validation_status = ValidationStatus.QUARANTINED.value
                outcome.quality_level = DataQualityLevel.LOW.value if records else DataQualityLevel.INSUFFICIENT.value
            else:
                outcome.validation_status = ValidationStatus.VALID.value
                outcome.quality_level = DataQualityLevel.HIGH.value
            return outcome
        except Exception as exc:
            outcome.validation_status = ValidationStatus.INVALID.value
            outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
            outcome.errors.append({"item": "shapefile", "code": "SHP_READ_ERROR", "message": f"خطا در خوانش Shapefile: {exc}"})
            return outcome


def _validate_geopackage(file_path: Path) -> ValidationOutcome:
    """Inspects GeoPackage SQLite metadata tables and documents explicit MVP limitation for binary GPKG geometry decoding."""
    outcome = ValidationOutcome(dataset_type=DatasetType.VECTOR.value, file_format=DatasetFormat.GEOPACKAGE.value)
    header = file_path.read_bytes()[:16]
    if not header.startswith(b"SQLite format 3"):
        outcome.validation_status = ValidationStatus.INVALID.value
        outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
        outcome.errors.append({"item": "header", "code": "INVALID_GPKG", "message": "فایل انتخابی یک GeoPackage/SQLite معتبر نیست."})
        return outcome

    try:
        conn = sqlite3.connect(f"file:{file_path}?mode=ro", uri=True)
        cur = conn.cursor()
        cur.execute(
            "SELECT table_name, data_type, min_x, min_y, max_x, max_y, srs_id FROM gpkg_contents"
        )
        contents = cur.fetchall()
        if not contents:
            conn.close()
            outcome.validation_status = ValidationStatus.QUARANTINED.value
            outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
            outcome.errors.append({"item": "gpkg_contents", "code": "EMPTY_GPKG", "message": "جدول gpkg_contents خالی است."})
            return outcome

        table_name, data_type, min_x, min_y, max_x, max_y, srs_id = contents[0]
        cur.execute(
            "SELECT organization, organization_coordsys_id FROM gpkg_spatial_ref_sys WHERE srs_id = ?",
            (srs_id,),
        )
        srs_row = cur.fetchone()
        conn.close()

        if srs_row and srs_row[0] and srs_row[1]:
            outcome.crs = f"{srs_row[0].upper()}:{srs_row[1]}"
        if all(v is not None for v in (min_x, min_y, max_x, max_y)):
            outcome.bbox = [round(float(min_x), 6), round(float(min_y), 6), round(float(max_x), 6), round(float(max_y), 6)]

        outcome.validation_status = ValidationStatus.UNSUPPORTED_PARTIAL.value
        outcome.quality_level = DataQualityLevel.MEDIUM.value
        outcome.quality_flags.append("gpkg_metadata_only_mvp")
        outcome.metadata = {
            "layers": [{"table_name": c[0], "data_type": c[1], "srs_id": c[6]} for c in contents],
            "limitation_notice": (
                "در نسخه MVP فراداده، جدول لایه‌ها، CRS و محدوده مکانی GeoPackage بررسی و ثبت شد؛ "
                "برای اجرای تحلیل شاخص‌ها، بارگذاری فرمت‌های GeoJSON، GeoTIFF، Shapefile (.zip)، CSV یا Excel توصیه می‌شود."
            ),
        }
        return outcome
    except Exception as exc:
        outcome.validation_status = ValidationStatus.QUARANTINED.value
        outcome.quality_level = DataQualityLevel.INSUFFICIENT.value
        outcome.errors.append({"item": "gpkg", "code": "GPKG_INSPECT_ERROR", "message": f"ساختار استاندارد OGC GeoPackage یافت نشد: {exc}"})
        return outcome


def profile_and_validate_dataset_file(
    file_path: Path,
    extension: str,
    declared_crs: Optional[str] = None,
    requested_dataset_type: Optional[str] = None,
) -> ValidationOutcome:
    file_format, auto_type = detect_format_from_extension(extension)
    if file_format == DatasetFormat.GEOJSON.value:
        outcome = _validate_geojson(file_path, declared_crs)
    elif file_format == DatasetFormat.CSV.value:
        outcome = _validate_csv(file_path, declared_crs)
    elif file_format == DatasetFormat.EXCEL.value:
        outcome = _validate_excel(file_path, declared_crs)
    elif file_format == DatasetFormat.GEOTIFF.value:
        outcome = _validate_geotiff(file_path)
    elif file_format == DatasetFormat.SHAPEFILE.value:
        outcome = _validate_shapefile_zip(file_path)
    elif file_format == DatasetFormat.GEOPACKAGE.value:
        outcome = _validate_geopackage(file_path)
    else:
        raise ValueError(f"فرمت ناشناخته: {file_format}")

    if requested_dataset_type in {t.value for t in DatasetType}:
        outcome.dataset_type = requested_dataset_type
    else:
        outcome.dataset_type = auto_type
    return outcome
