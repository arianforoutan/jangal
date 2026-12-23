from dataclasses import dataclass, field
import json
import math
from typing import Any, Optional

from shapely.geometry import Point, mapping, shape

from app.db.spatial import validate_and_normalize_geojson_geometry
from app.models.enums import DataQualityLevel, MetricType
from app.processing.indices import resolve_record_metric_value

DEFAULT_LIMITATIONS = [
    "علت زوال را مشخص نمی‌کند",
    "نیازمند بررسی کارشناسی است",
    "تغییر شاخص ممکن است متأثر از تفاوت فنولوژیک فصلی، تنش خشکی یا عوامل مدیریتی باشد",
]

DEFAULT_WEIGHTS = {
    "intensity": 0.40,
    "persistence": 0.20,
    "extent": 0.15,
    "proximity": 0.10,
    "quality": 0.15,
}


@dataclass
class DetectedAnomalyCandidate:
    location_title: str
    geom: dict[str, Any]
    area_ha: float
    metric: str
    baseline_value: float
    comparison_value: float
    change_value: float
    algorithm_signal: str
    priority_score: float
    priority_label: str
    priority_breakdown: dict[str, Any]
    metric_values: dict[str, Any]
    evidence: dict[str, Any]
    data_quality: str
    data_quality_detail: dict[str, Any]
    explanation: str
    limitations: list[str] = field(default_factory=lambda: list(DEFAULT_LIMITATIONS))
    is_demo: bool = False


def _period_matches(record_date: Optional[str], dataset_period: Optional[str], target_period: str) -> bool:
    """Checks whether an observation date (or dataset period label when record has no date) belongs to target_period."""
    tp = target_period.strip()
    if record_date and str(record_date).strip():
        rd = str(record_date).strip()
        if "/" in tp:
            parts = [p.strip() for p in tp.split("/", 1)]
            if len(parts) == 2:
                start_p, end_p = parts
                cmp_slice = rd[: len(start_p)]
                return start_p <= cmp_slice <= end_p
        return rd.startswith(tp)
    if dataset_period and tp in dataset_period:
        return True
    return False


def _priority_label_for_score(score: float) -> str:
    if score >= 0.70:
        return "اولویت بررسی بالا"
    if score >= 0.45:
        return "اولویت بررسی متوسط"
    return "اولویت بررسی پایین"


def _buffer_point_to_stand_polygon(geom_dict: dict[str, Any]) -> tuple[dict[str, Any], float]:
    """If geometry is a Point, buffers slightly (~180m) so map & area_ha render a clear monitoring cell polygon, or keeps original polygon."""
    g = shape(geom_dict)
    if g.geom_type == "Point":
        # ~0.0018 deg is roughly ~180m in Zagros latitude (~3.5–4 ha stand cell)
        poly = g.buffer(0.0018, quad_segs=8)
        norm, _, area_ha = validate_and_normalize_geojson_geometry(json.loads(json.dumps(mapping(poly))))
        return norm, area_ha
    norm, _, area_ha = validate_and_normalize_geojson_geometry(geom_dict)
    return norm, area_ha


def _min_distance_deg_to_plots(geom_dict: dict[str, Any], plot_geoms: list[dict[str, Any]]) -> Optional[float]:
    if not plot_geoms:
        return None
    target = shape(geom_dict).centroid
    dists = [target.distance(shape(pg)) for pg in plot_geoms]
    return min(dists) if dists else None


def run_baseline_anomaly_detection(
    *,
    metric: str,
    baseline_period: str,
    comparison_period: str,
    dataset_Bundles: list[dict[str, Any]],
    sample_plot_geoms: list[dict[str, Any]],
    params: dict[str, Any],
    method_version: str = "baseline-rule-v1",
) -> tuple[list[DetectedAnomalyCandidate], dict[str, Any]]:
    """
    Executes transparent baseline comparison on validated dataset records.
    Returns (detected_anomalies, run_summary_dict).
    Raises ValueError with code prefix 'QUALITY_STOP:' if data quality is insufficient for analysis (AT-06).
    """
    drop_threshold = float(params.get("change_threshold", -0.10))
    severe_threshold = float(params.get("severe_threshold", -0.20))
    max_cloud_cover = float(params.get("max_cloud_cover", 50.0))
    weights = {**DEFAULT_WEIGHTS, **(params.get("weights") or {})}

    # Group observations by zone_id
    grouped: dict[str, dict[str, Any]] = {}
    total_records_checked = 0
    high_cloud_records = 0
    any_demo = False
    source_codes: list[str] = []

    for bundle in dataset_Bundles:
        ds_code = bundle["code"]
        source_codes.append(ds_code)
        ds_period = bundle.get("period_label")
        ds_role = bundle.get("temporal_role")  # optional 'baseline' | 'comparison'
        if bundle.get("is_demo"):
            any_demo = True

        for rec in bundle.get("records") or []:
            val = resolve_record_metric_value(rec, metric)
            if val is None:
                continue
            total_records_checked += 1
            cloud = rec.get("cloud_cover")
            if cloud is not None and float(cloud) > max_cloud_cover:
                high_cloud_records += 1
                continue

            zid = str(rec.get("zone_id") or f"unit_{rec.get('index', 0)}")
            entry = grouped.setdefault(
                zid,
                {
                    "title": rec.get("title") or zid,
                    "geometry": rec["geometry"],
                    "baseline_vals": [],
                    "comparison_vals": [],
                    "time_series": [],
                    "clouds": [],
                    "sources": set(),
                },
            )
            entry["sources"].add(ds_code)
            if cloud is not None:
                entry["clouds"].append(float(cloud))
            rec_date = rec.get("date")
            if rec_date:
                entry["time_series"].append({"date": rec_date, "value": val, "source": ds_code})

            if ds_role == "baseline" or _period_matches(rec_date, ds_period, baseline_period):
                entry["baseline_vals"].append(val)
            elif ds_role == "comparison" or _period_matches(rec_date, ds_period, comparison_period):
                entry["comparison_vals"].append(val)

    # Fallback when exactly 2 raster/vector datasets without per-feature dates were selected (1st=baseline, 2nd=comparison)
    if total_records_checked > 0 and all(
        not g["baseline_vals"] or not g["comparison_vals"] for g in grouped.values()
    ) and len(dataset_Bundles) >= 2:
        grouped.clear()
        for b_idx, bundle in enumerate(dataset_Bundles[:2]):
            role = "baseline" if b_idx == 0 else "comparison"
            for rec in bundle.get("records") or []:
                val = resolve_record_metric_value(rec, metric)
                if val is None:
                    continue
                zid = str(rec.get("zone_id") or f"unit_{rec.get('index', 0)}")
                entry = grouped.setdefault(
                    zid,
                    {
                        "title": rec.get("title") or zid,
                        "geometry": rec["geometry"],
                        "baseline_vals": [],
                        "comparison_vals": [],
                        "time_series": [],
                        "clouds": [],
                        "sources": set(),
                    },
                )
                entry["sources"].add(bundle["code"])
                entry["time_series"].append(
                    {
                        "date": baseline_period if role == "baseline" else comparison_period,
                        "value": val,
                        "source": bundle["code"],
                    }
                )
                entry[f"{role}_vals"].append(val)

    if total_records_checked == 0:
        raise ValueError(
            f"QUALITY_STOP: در مجموعه داده‌های انتخاب‌شده هیچ مقدار یا باند معتبری برای محاسبه شاخص {metric} یافت نشد."
        )

    if high_cloud_records == total_records_checked:
        raise ValueError(
            f"QUALITY_STOP: تمامی مشاهدات دارای پوشش ابر بالای حد مجاز ({max_cloud_cover}%) هستند؛ تحلیل متوقف شد."
        )

    comparable_units = [
        (zid, info) for zid, info in grouped.items() if info["baseline_vals"] and info["comparison_vals"]
    ]
    if not comparable_units:
        raise ValueError(
            f"QUALITY_STOP: داده کافی برای هر دو دوره مرجع ({baseline_period}) و دوره مقایسه ({comparison_period}) یافت نشد."
        )

    candidates: list[DetectedAnomalyCandidate] = []
    for zid, info in comparable_units:
        base_mean = float(sum(info["baseline_vals"]) / len(info["baseline_vals"]))
        comp_mean = float(sum(info["comparison_vals"]) / len(info["comparison_vals"]))
        change_val = round(comp_mean - base_mean, 4)

        # Only negative change exceeding drop_threshold (e.g. <= -0.10) is flagged as canopy/vegetation decline alert
        if change_val > drop_threshold:
            continue

        poly_geom, area_ha = _buffer_point_to_stand_polygon(info["geometry"])

        # Quality assessment
        flags: list[str] = []
        avg_cloud = (sum(info["clouds"]) / len(info["clouds"])) if info["clouds"] else 0.0
        obs_count = len(info["baseline_vals"]) + len(info["comparison_vals"])
        if avg_cloud > 20.0:
            flags.append("partial_cloud_cover")
        if obs_count < 3:
            flags.append("limited_temporal_observations")
        if any_demo:
            flags.append("demo_not_validated")

        if avg_cloud > 35.0 or obs_count < 2:
            q_level = DataQualityLevel.LOW.value
            q_score = 0.45
        elif flags and "partial_cloud_cover" in flags:
            q_level = DataQualityLevel.MEDIUM.value
            q_score = 0.75
        else:
            q_level = DataQualityLevel.HIGH.value
            q_score = 1.0

        # Component scores [0..1] for transparent priority scoring (PRD 3-5)
        s_intensity = min(1.0, abs(change_val) / 0.35)
        persistent_drops = sum(1 for v in info["comparison_vals"] if (v - base_mean) <= drop_threshold)
        s_persistence = min(1.0, persistent_drops / max(1, len(info["comparison_vals"])))
        s_extent = min(1.0, math.log1p(max(area_ha, 1.0)) / math.log1p(50.0))

        dist_deg = _min_distance_deg_to_plots(poly_geom, sample_plot_geoms)
        if dist_deg is None:
            s_proximity = 0.5
        else:
            # Closer to ground sample plots -> easier verification / stronger reference context
            s_proximity = round(max(0.15, min(1.0, 1.0 - (dist_deg / 0.15))), 3)

        raw_priority = (
            weights["intensity"] * s_intensity
            + weights["persistence"] * s_persistence
            + weights["extent"] * s_extent
            + weights["proximity"] * s_proximity
            + weights["quality"] * q_score
        )
        priority_score = round(max(0.05, min(0.99, raw_priority)), 2)
        priority_label = _priority_label_for_score(priority_score)
        signal = "severe_negative_deviation" if change_val <= severe_threshold else "moderate_negative_deviation"

        rel_pct = round((change_val / abs(base_mean)) * 100.0, 1) if abs(base_mean) > 1e-6 else 0.0
        explanation = (
            f"در پهنه «{info['title']}» میانگین شاخص {metric} از {base_mean:.3f} در دوره مرجع ({baseline_period}) "
            f"به {comp_mean:.3f} در دوره بررسی ({comparison_period}) تغییر یافته است (اختلاف: {change_val:+.3f} معادل {rel_pct:+.1f}%). "
            f"این مورد صرفاً هشدار اولویت بازدید میدانی است و تشخیص علت زوال محسوب نمی‌شود."
        )

        sorted_ts = sorted(info["time_series"], key=lambda x: str(x.get("date", "")))
        candidates.append(
            DetectedAnomalyCandidate(
                location_title=str(info["title"]),
                geom=poly_geom,
                area_ha=area_ha,
                metric=metric.upper(),
                baseline_value=round(base_mean, 4),
                comparison_value=round(comp_mean, 4),
                change_value=change_val,
                algorithm_signal=signal,
                priority_score=priority_score,
                priority_label=priority_label,
                priority_breakdown={
                    "formula": "weighted_linear_v1",
                    "weights": weights,
                    "components": {
                        "intensity": round(s_intensity, 3),
                        "persistence": round(s_persistence, 3),
                        "extent": round(s_extent, 3),
                        "proximity_to_sample_plots": round(s_proximity, 3),
                        "data_quality_factor": round(q_score, 3),
                    },
                },
                metric_values={
                    "metric": metric.upper(),
                    "baseline_mean": round(base_mean, 4),
                    "comparison_mean": round(comp_mean, 4),
                    "change_value": change_val,
                    "relative_change_percent": rel_pct,
                },
                evidence={
                    "metric": metric.upper(),
                    "baseline_period": baseline_period,
                    "comparison_period": comparison_period,
                    "change_value": change_val,
                    "observation_count": obs_count,
                    "source_datasets": sorted(info["sources"]),
                    "time_series": sorted_ts,
                },
                data_quality=q_level,
                data_quality_detail={
                    "level": q_level,
                    "flags": flags,
                    "average_cloud_cover_percent": round(avg_cloud, 1),
                    "observation_count": obs_count,
                },
                explanation=explanation,
                limitations=list(DEFAULT_LIMITATIONS),
                is_demo=any_demo,
            )
        )

    candidates.sort(key=lambda c: c.priority_score, reverse=True)
    summary = {
        "total_records_checked": total_records_checked,
        "comparable_spatial_units": len(comparable_units),
        "detected_anomalies_count": len(candidates),
        "high_cloud_filtered_records": high_cloud_records,
        "method_version": method_version,
        "change_threshold": drop_threshold,
        "source_datasets": source_codes,
        "is_demo": any_demo,
    }
    return candidates, summary
