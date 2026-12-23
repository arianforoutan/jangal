from datetime import date, datetime, time, timezone
from statistics import median
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import AppError
from app.models.entities import Area, Project, SatelliteScene
from app.schemas.satellite import (
    AreaTimelineResponse,
    TimelineAggregatedPeriod,
    TimelineObservationPoint,
)

SEASON_ORDER = ["spring", "summer", "autumn", "winter"]
SEASON_LABELS_FA = {
    "spring": "بهار",
    "summer": "تابستان",
    "autumn": "پاییز",
    "winter": "زمستان",
}
SEASON_MONTHS = {
    "spring": {3, 4, 5},
    "summer": {6, 7, 8},
    "autumn": {9, 10, 11},
    "winter": {12, 1, 2},
}


def _month_to_season_and_year(d: date) -> tuple[int, str]:
    m = d.month
    if m in {3, 4, 5}:
        return d.year, "spring"
    if m in {6, 7, 8}:
        return d.year, "summer"
    if m in {9, 10, 11}:
        return d.year, "autumn"
    # December belongs to winter of that year/next year; keep calendar year grouping clear
    return d.year, "winter"


def build_area_timeline(
    db: Session,
    *,
    area_id: int,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    season_filter: str = "all",
    baseline_years: Optional[list[int]] = None,
    min_valid_pixel_percent: float = 25.0,
) -> AreaTimelineResponse:
    area = db.get(Area, area_id)
    if not area:
        raise AppError("محدوده مطالعاتی (AOI) یافت نشد.", status_code=404, code="AREA_NOT_FOUND")
    project = db.scalar(select(Project).where(Project.id == area.project_id, Project.deleted_at.is_(None)))
    if not project:
        raise AppError("پروژه مرتبط با این محدوده یافت نشد.", status_code=404, code="PROJECT_NOT_FOUND")

    sf = season_filter.strip().lower()
    if sf not in {"all", "spring", "summer", "autumn", "winter"}:
        sf = "all"

    effective_from = date_from or area.monitoring_start_date or date(2017, 1, 1)
    effective_to = date_to or datetime.now(timezone.utc).date()
    if effective_from > effective_to:
        effective_from, effective_to = effective_to, effective_from

    dt_from = datetime.combine(effective_from, time.min, tzinfo=timezone.utc)
    dt_to = datetime.combine(effective_to, time.max, tzinfo=timezone.utc)

    scenes = list(
        db.scalars(
            select(SatelliteScene)
            .options(joinedload(SatelliteScene.derived_products))
            .where(
                SatelliteScene.area_id == area.id,
                SatelliteScene.acquisition_date >= dt_from,
                SatelliteScene.acquisition_date <= dt_to,
            )
            .order_by(SatelliteScene.acquisition_date.asc())
        ).unique().all()
    )

    if sf != "all":
        allowed_months = SEASON_MONTHS[sf]
        scenes = [s for s in scenes if s.acquisition_date.month in allowed_months]

    observations: list[TimelineObservationPoint] = []
    has_ndre = False
    processed_count = 0

    for sc in scenes:
        prods_by_type = {p.product_type: p for p in (sc.derived_products or [])}
        ndvi_p = prods_by_type.get("NDVI")
        ndmi_p = prods_by_type.get("NDMI")
        ndre_p = prods_by_type.get("NDRE")
        rgb_p = prods_by_type.get("RGB")
        fc_p = prods_by_type.get("FALSE_COLOR")
        ref_p = ndvi_p or ndmi_p or ndre_p or rgb_p

        is_proc = sc.download_status == "processed" and (ndvi_p is not None or ndmi_p is not None or rgb_p is not None)
        if is_proc:
            processed_count += 1
        if ndre_p is not None and ndre_p.median_value is not None:
            has_ndre = True

        observations.append(
            TimelineObservationPoint(
                scene_id=sc.id,
                product_id=sc.product_id,
                acquisition_date=sc.acquisition_date.date(),
                cloud_cover_scene=sc.cloud_cover,
                aoi_coverage_percent=sc.aoi_coverage_percent,
                download_status=sc.download_status,
                is_processed=is_proc,
                valid_pixel_percent=ref_p.valid_pixel_percent if ref_p else None,
                cloud_masked_percent=ref_p.cloud_masked_percent if ref_p else None,
                ndvi_median=ndvi_p.median_value if ndvi_p else None,
                ndvi_p25=ndvi_p.p25_value if ndvi_p else None,
                ndvi_p75=ndvi_p.p75_value if ndvi_p else None,
                ndmi_median=ndmi_p.median_value if ndmi_p else None,
                ndmi_p25=ndmi_p.p25_value if ndmi_p else None,
                ndmi_p75=ndmi_p.p75_value if ndmi_p else None,
                ndre_median=ndre_p.median_value if ndre_p else None,
                ndre_p25=ndre_p.p25_value if ndre_p else None,
                ndre_p75=ndre_p.p75_value if ndre_p else None,
                rgb_product_id=rgb_p.id if rgb_p else None,
                false_color_product_id=fc_p.id if fc_p else None,
                ndvi_product_id=ndvi_p.id if ndvi_p else None,
                ndmi_product_id=ndmi_p.id if ndmi_p else None,
                ndre_product_id=ndre_p.id if ndre_p else None,
            )
        )

    # Determine range of years to aggregate (only from earliest discovered year to latest discovered year if scenes exist)
    if observations:
        min_yr = observations[0].acquisition_date.year
        max_yr = observations[-1].acquisition_date.year
    else:
        min_yr = max(effective_from.year, effective_to.year - 2)
        max_yr = effective_to.year

    # Group observations by (year, season)
    obs_by_period: dict[tuple[int, str], list[TimelineObservationPoint]] = {}
    for ob in observations:
        yr, seas = _month_to_season_and_year(ob.acquisition_date)
        obs_by_period.setdefault((yr, seas), []).append(ob)

    # Auto-determine baseline years if not explicitly provided: earliest half (or first 1-3 years) with processed data
    processed_years = sorted(
        {
            ob.acquisition_date.year
            for ob in observations
            if ob.is_processed and (ob.valid_pixel_percent or 0.0) >= min_valid_pixel_percent
        }
    )
    if baseline_years:
        resolved_baseline_years = sorted(set(baseline_years))
    elif len(processed_years) >= 2:
        cutoff = max(1, len(processed_years) // 2)
        resolved_baseline_years = processed_years[:cutoff]
    elif len(processed_years) == 1:
        resolved_baseline_years = processed_years[:]
    else:
        resolved_baseline_years = []

    seasons_to_emit = [sf] if sf != "all" else SEASON_ORDER
    raw_periods: list[TimelineAggregatedPeriod] = []

    for yr in range(min_yr, max_yr + 1):
        for seas in seasons_to_emit:
            p_obs = obs_by_period.get((yr, seas), [])
            # In 'all' mode, skip empty future/past seasons before first or after last observation unless inside observed span
            if sf == "all" and not p_obs and not any(obs_by_period.get((y2, seas)) for y2 in range(min_yr, max_yr + 1)):
                continue

            valid_obs = [
                o
                for o in p_obs
                if o.is_processed and (o.valid_pixel_percent is not None and o.valid_pixel_percent >= min_valid_pixel_percent)
            ]

            p_key = f"{yr}-{seas}"
            p_label = f"{SEASON_LABELS_FA[seas]} {yr}"

            if not p_obs:
                raw_periods.append(
                    TimelineAggregatedPeriod(
                        period_key=p_key,
                        period_label_fa=p_label,
                        year=yr,
                        season=seas,
                        status="missing",
                        valid_observations_count=0,
                        total_discovered_scenes=0,
                        value_type_fa="داده مفقود (بدون تصویر)",
                        quality_note_fa="داده مفقود — تصویری برای این دوره دریافت نشده است",
                    )
                )
                continue

            if not valid_obs:
                raw_periods.append(
                    TimelineAggregatedPeriod(
                        period_key=p_key,
                        period_label_fa=p_label,
                        year=yr,
                        season=seas,
                        status="insufficient_data",
                        valid_observations_count=0,
                        total_discovered_scenes=len(p_obs),
                        mean_cloud_cover=round(sum(o.cloud_cover_scene for o in p_obs) / len(p_obs), 1),
                        value_type_fa="داده ناکافی (پوشش ابر یا پردازش‌نشده)",
                        observation_dates=[o.acquisition_date for o in p_obs],
                        scene_product_ids=[o.product_id for o in p_obs],
                        quality_note_fa="داده ناکافی — تصویر پردازش‌شده با پیکسل معتبر کافی وجود ندارد",
                    )
                )
                continue

            ndvi_vals = [o.ndvi_median for o in valid_obs if o.ndvi_median is not None]
            ndmi_vals = [o.ndmi_median for o in valid_obs if o.ndmi_median is not None]
            ndre_vals = [o.ndre_median for o in valid_obs if o.ndre_median is not None]

            mean_valid_px = round(
                sum(o.valid_pixel_percent or 0.0 for o in valid_obs) / len(valid_obs), 1
            )
            mean_cloud = round(
                sum(o.cloud_cover_scene for o in valid_obs) / len(valid_obs), 1
            )

            st = "valid" if mean_valid_px >= 60.0 else "low_quality"
            val_type_fa = (
                "مقدار تصویر (میانه پیکسل‌های معتبر محدوده)"
                if len(valid_obs) == 1
                else f"میانه {len(valid_obs)} تصویر معتبر دوره (میانه پیکسل‌های محدوده)"
            )
            best_obs = max(valid_obs, key=lambda x: (x.valid_pixel_percent or 0.0, x.acquisition_date))
            note = (
                f"{len(valid_obs)} تصویر معتبر (درصد پیکسل معتبر: {mean_valid_px}%)"
                if st == "valid"
                else f"پوشش معتبر محدود ({mean_valid_px}%) — تفسیر با احتیاط"
            )

            raw_periods.append(
                TimelineAggregatedPeriod(
                    period_key=p_key,
                    period_label_fa=p_label,
                    year=yr,
                    season=seas,
                    status=st,
                    valid_observations_count=len(valid_obs),
                    total_discovered_scenes=len(p_obs),
                    mean_cloud_cover=mean_cloud,
                    mean_valid_pixel_percent=mean_valid_px,
                    ndvi_median=round(float(median(ndvi_vals)), 4) if ndvi_vals else None,
                    ndmi_median=round(float(median(ndmi_vals)), 4) if ndmi_vals else None,
                    ndre_median=round(float(median(ndre_vals)), 4) if ndre_vals else None,
                    value_type_fa=val_type_fa,
                    representative_scene_id=best_obs.scene_id,
                    observation_dates=[o.acquisition_date for o in valid_obs],
                    scene_product_ids=[o.product_id for o in valid_obs],
                    quality_note_fa=note,
                )
            )

    # Compute per-season baseline medians from resolved_baseline_years (same-season phenological comparison!)
    seasonal_baselines: dict[str, dict[str, Optional[float]]] = {}
    for seas in SEASON_ORDER:
        base_ps = [
            p
            for p in raw_periods
            if p.season == seas and p.year in resolved_baseline_years and p.status in {"valid", "low_quality"}
        ]
        b_ndvi = [p.ndvi_median for p in base_ps if p.ndvi_median is not None]
        b_ndmi = [p.ndmi_median for p in base_ps if p.ndmi_median is not None]
        b_ndre = [p.ndre_median for p in base_ps if p.ndre_median is not None]
        seasonal_baselines[seas] = {
            "NDVI": round(float(median(b_ndvi)), 4) if b_ndvi else None,
            "NDMI": round(float(median(b_ndmi)), 4) if b_ndmi else None,
            "NDRE": round(float(median(b_ndre)), 4) if b_ndre else None,
        }

    for p in raw_periods:
        sb = seasonal_baselines.get(p.season, {})
        p.baseline_ndvi = sb.get("NDVI")
        p.baseline_ndmi = sb.get("NDMI")
        p.baseline_ndre = sb.get("NDRE")
        if p.ndvi_median is not None and p.baseline_ndvi is not None:
            p.delta_ndvi = round(p.ndvi_median - p.baseline_ndvi, 4)
        if p.ndmi_median is not None and p.baseline_ndmi is not None:
            p.delta_ndmi = round(p.ndmi_median - p.baseline_ndmi, 4)
        if p.ndre_median is not None and p.baseline_ndre is not None:
            p.delta_ndre = round(p.ndre_median - p.baseline_ndre, 4)

    # Overall baseline summary for UI header
    all_b_ndvi = [v["NDVI"] for s, v in seasonal_baselines.items() if v["NDVI"] is not None and (sf == "all" or sf == s)]
    all_b_ndmi = [v["NDMI"] for s, v in seasonal_baselines.items() if v["NDMI"] is not None and (sf == "all" or sf == s)]
    all_b_ndre = [v["NDRE"] for s, v in seasonal_baselines.items() if v["NDRE"] is not None and (sf == "all" or sf == s)]
    baseline_summary = {
        "NDVI": round(float(median(all_b_ndvi)), 4) if all_b_ndvi else None,
        "NDMI": round(float(median(all_b_ndmi)), 4) if all_b_ndmi else None,
        "NDRE": round(float(median(all_b_ndre)), 4) if all_b_ndre else None,
    }

    availability_msg: Optional[str] = None
    if not observations:
        availability_msg = (
            "هیچ تصویر ماهواره‌ای واقعی برای این محدوده و بازه زمانی دریافت نشده است. "
            "لطفاً از بخش «تصاویر ماهواره‌ای» جست‌وجو در کاتالوگ Copernicus Sentinel-2 را اجرا کنید."
        )
    elif processed_count == 0:
        availability_msg = (
            f"{len(observations)} تصویر ماهواره‌ای در کاتالوگ شناسایی شده، اما هنوز هیچ‌کدام پردازش نشده‌اند. "
            "تصاویر مورد نظر را برای استخراج واقعی NDVI، NDMI و NDRE به صف پردازش ارسال کنید."
        )

    return AreaTimelineResponse(
        area_id=area.id,
        area_name=area.name,
        project_id=project.id,
        project_name=project.name,
        area_ha=area.area_ha,
        is_demo=area.is_demo or project.is_demo,
        monitoring_start_date=area.monitoring_start_date,
        date_from=effective_from,
        date_to=effective_to,
        season_filter=sf,
        baseline_years=resolved_baseline_years,
        baseline_summary=baseline_summary,
        has_ndre_data=has_ndre,
        total_discovered_scenes=len(observations),
        total_processed_scenes=processed_count,
        observations=observations,
        aggregated_periods=raw_periods,
        data_availability_message=availability_msg,
    )
