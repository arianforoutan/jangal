from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, Response
from shapely.geometry import Point, shape
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, get_current_user_or_query_token
from app.core.exceptions import AppError
from app.db.session import get_db
from app.models.entities import Area, DerivedRasterProduct, SatelliteScene, User
from app.processing.tile_renderer import (
    render_dynamic_change_xyz_tile,
    render_product_preview_png,
    render_product_xyz_tile,
    sample_scene_products_at_lonlat,
)
from app.schemas.satellite import PixelInspectResponse
from app.services.file_service import get_storage_root, resolve_storage_path
from app.services.satellite_provider import _request_satellite_http

router = APIRouter(prefix="/rasters", tags=["Raster Tile Server & Pixel Inspector"])


def _get_product_and_path(db: Session, product_id: int) -> tuple[DerivedRasterProduct, Path]:
    stmt = (
        select(DerivedRasterProduct)
        .options(joinedload(DerivedRasterProduct.data_file))
        .where(DerivedRasterProduct.id == product_id)
    )
    prod = db.scalar(stmt)
    if not prod or not prod.data_file:
        raise AppError("محصول رستری مورد نظر یافت نشد.", status_code=404, code="RASTER_NOT_FOUND")
    disk_path = resolve_storage_path(prod.data_file.storage_key)
    if not disk_path.exists():
        raise AppError("فایل GeoTIFF محصول رستری روی دیسک یافت نشد.", status_code=404, code="RASTER_FILE_MISSING")
    return prod, disk_path


@router.get(
    "/{product_id}/tiles/{z}/{x}/{y}.png",
    summary="سروینگ کاشی XYZ شفاف (256x256 PNG) از فایل COG/GeoTIFF پردازش‌شده",
)
def serve_product_xyz_tile(
    product_id: int,
    z: int,
    x: int,
    y: int,
    _user: User = Depends(get_current_user_or_query_token),
    db: Session = Depends(get_db),
) -> Response:
    if z < 0 or z > 22:
        raise AppError("سطح بزرگ‌نمایی کاشی نامعتبر است.", status_code=400, code="INVALID_ZOOM")
    prod, tif_path = _get_product_and_path(db, product_id)
    png_bytes = render_product_xyz_tile(
        tif_path=tif_path,
        product_type=prod.product_type,
        wgs84_bounds=prod.wgs84_bounds_json or [],
        z=z,
        x=x,
        y=y,
    )
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.get(
    "/change-tiles/{before_product_id}/{after_product_id}/{z}/{x}/{y}.png",
    summary="سروینگ کاشی تغییرات زمانی (After - Before) بین دو تاریخ واقعی",
)
def serve_temporal_change_xyz_tile(
    before_product_id: int,
    after_product_id: int,
    z: int,
    x: int,
    y: int,
    _user: User = Depends(get_current_user_or_query_token),
    db: Session = Depends(get_db),
) -> Response:
    prod_b, path_b = _get_product_and_path(db, before_product_id)
    prod_a, path_a = _get_product_and_path(db, after_product_id)
    if prod_b.product_type in {"RGB", "FALSE_COLOR", "SCL_MASK"} or prod_a.product_type in {
        "RGB",
        "FALSE_COLOR",
        "SCL_MASK",
    }:
        raise AppError(
            "محاسبه تفاضل زمانی فقط روی لایه‌های شاخص عددی (NDVI, NDMI, NDRE) مجاز است.",
            status_code=400,
            code="INVALID_CHANGE_PRODUCTS",
        )

    bounds = prod_a.wgs84_bounds_json or prod_b.wgs84_bounds_json or []
    png_bytes = render_dynamic_change_xyz_tile(
        before_tif_path=path_b,
        after_tif_path=path_a,
        wgs84_bounds=bounds,
        z=z,
        x=x,
        y=y,
    )
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=1800"},
    )


BASEMAP_UPSTREAMS: dict[str, list[str]] = {
    "osm": [
        "https://{sub}.tile.openstreetmap.org/{z}/{x}/{y}.png",
        "https://{sub}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png",
    ],
    "topo": [
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}",
        "https://{sub}.tile.openstreetmap.org/{z}/{x}/{y}.png",
    ],
    "imagery": [
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    ],
}


@router.get(
    "/basemap/{style}/{z}/{x}/{y}.png",
    summary="سروینگ پایدار و کش‌شده کاشی نقشه پایه برای جلوگیری از کاشی‌های خاکستری در اختلال پروکسی",
)
def serve_cached_basemap_tile(
    style: str,
    z: int,
    x: int,
    y: int,
) -> Response:
    clean_style = style.lower().strip()
    if clean_style not in BASEMAP_UPSTREAMS:
        clean_style = "osm"
    max_idx = (1 << z) - 1 if 0 <= z <= 20 else -1
    if z < 0 or z > 20 or x < 0 or y < 0 or x > max_idx or y > max_idx:
        raise AppError("مختصات کاشی نقشه پایه نامعتبر است.", status_code=400, code="INVALID_BASEMAP_TILE")

    ext = "jpg" if clean_style == "imagery" else "png"
    media = "image/jpeg" if clean_style == "imagery" else "image/png"
    cache_file = get_storage_root() / "basemap_cache" / clean_style / str(z) / str(x) / f"{y}.{ext}"
    if cache_file.exists() and cache_file.stat().st_size > 64:
        return Response(
            content=cache_file.read_bytes(),
            media_type=media,
            headers={"Cache-Control": "public, max-age=604800"},
        )

    sub = ("a", "b", "c")[(x + y) % 3]
    headers = {"User-Agent": "RIFR-Zagros-Forest-Monitoring-GIS/1.0"}
    for tmpl in BASEMAP_UPSTREAMS[clean_style]:
        url = tmpl.format(sub=sub, z=z, x=x, y=y)
        try:
            resp = _request_satellite_http("GET", url, timeout=8.0, connect_timeout=4.0, headers=headers)
            if resp.status_code == 200 and len(resp.content) > 64:
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_bytes(resp.content)
                resp_ct = resp.headers.get("content-type", media).split(";")[0].strip() or media
                return Response(
                    content=resp.content,
                    media_type=resp_ct,
                    headers={"Cache-Control": "public, max-age=604800"},
                )
        except Exception:
            continue

    raise AppError("کاشی نقشه پایه در این بزرگ‌نمایی در دسترس نیست.", status_code=503, code="BASEMAP_TILE_UNAVAILABLE")


@router.get(
    "/{product_id}/preview.png",
    summary="پیش‌نمایش تصویری محصول رستری برای Timeline و پرونده شواهد ناهنجاری",
)
def serve_product_preview_png(
    product_id: int,
    max_dim: int = Query(default=420, ge=64, le=1024),
    bbox: Optional[str] = Query(default=None, description="کادر برش اختیاری WGS84 به صورت minLon,minLat,maxLon,maxLat"),
    _user: User = Depends(get_current_user_or_query_token),
    db: Session = Depends(get_db),
) -> Response:
    prod, tif_path = _get_product_and_path(db, product_id)
    parsed_bbox: Optional[tuple[float, float, float, float]] = None
    if bbox:
        try:
            parts = [float(v.strip()) for v in bbox.split(",")]
            if len(parts) == 4 and parts[0] < parts[2] and parts[1] < parts[3]:
                parsed_bbox = (parts[0], parts[1], parts[2], parts[3])
        except ValueError:
            parsed_bbox = None
    png_bytes = render_product_preview_png(
        tif_path,
        prod.product_type,
        max_dim=max_dim,
        crop_wgs84_bbox=parsed_bbox,
    )
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.get(
    "/inspect-pixel",
    response_model=PixelInspectResponse,
    summary="بازرسی مقادیر واقعی شاخص‌ها و کلاس پوشش/ابر در نقطه کلیک‌شده روی نقشه",
)
def inspect_map_pixel(
    area_id: int = Query(...),
    lon: float = Query(..., ge=-180.0, le=180.0),
    lat: float = Query(..., ge=-90.0, le=90.0),
    scene_id: Optional[int] = Query(default=None),
    compare_scene_id: Optional[int] = Query(default=None),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PixelInspectResponse:
    area = db.get(Area, area_id)
    if not area:
        raise AppError("محدوده مطالعاتی یافت نشد.", status_code=404, code="AREA_NOT_FOUND")

    aoi_shape = shape(area.geom)
    pt = Point(lon, lat)
    if not aoi_shape.contains(pt) and not aoi_shape.touches(pt):
        return PixelInspectResponse(
            lon=lon,
            lat=lat,
            inside_aoi=False,
            pixel_status="outside_aoi",
        )

    # Resolve primary scene (specified scene_id or latest processed scene for this AOI)
    if scene_id is not None:
        scene = db.scalar(select(SatelliteScene).where(SatelliteScene.id == scene_id, SatelliteScene.area_id == area.id))
    else:
        scene = db.scalar(
            select(SatelliteScene)
            .where(SatelliteScene.area_id == area.id, SatelliteScene.download_status == "processed")
            .order_by(SatelliteScene.acquisition_date.desc())
        )

    if not scene:
        return PixelInspectResponse(
            lon=lon,
            lat=lat,
            inside_aoi=True,
            pixel_status="no_raster",
        )

    prods = list(
        db.scalars(
            select(DerivedRasterProduct)
            .options(joinedload(DerivedRasterProduct.data_file))
            .where(DerivedRasterProduct.scene_id == scene.id, DerivedRasterProduct.area_id == area.id)
        ).all()
    )
    paths_by_type: dict[str, Path] = {}
    for p in prods:
        if p.data_file:
            dp = resolve_storage_path(p.data_file.storage_key)
            if dp.exists():
                paths_by_type[p.product_type] = dp

    sampled = sample_scene_products_at_lonlat(paths_by_type, lon=lon, lat=lat)

    comparison_info: Optional[dict[str, Any]] = None
    if compare_scene_id is not None and compare_scene_id != scene.id:
        cmp_scene = db.scalar(
            select(SatelliteScene).where(SatelliteScene.id == compare_scene_id, SatelliteScene.area_id == area.id)
        )
        if cmp_scene:
            cmp_prods = list(
                db.scalars(
                    select(DerivedRasterProduct)
                    .options(joinedload(DerivedRasterProduct.data_file))
                    .where(DerivedRasterProduct.scene_id == cmp_scene.id, DerivedRasterProduct.area_id == area.id)
                ).all()
            )
            cmp_paths = {
                p.product_type: resolve_storage_path(p.data_file.storage_key)
                for p in cmp_prods
                if p.data_file and resolve_storage_path(p.data_file.storage_key).exists()
            }
            cmp_sampled = sample_scene_products_at_lonlat(cmp_paths, lon=lon, lat=lat)
            deltas: dict[str, Optional[float]] = {}
            for k in ("NDVI", "NDMI", "NDRE"):
                v_curr = sampled["values"].get(k)
                v_cmp = cmp_sampled["values"].get(k)
                if v_curr is not None and v_cmp is not None:
                    deltas[k] = round(v_cmp - v_curr, 4)
                else:
                    deltas[k] = None
            comparison_info = {
                "compare_scene_id": cmp_scene.id,
                "compare_date": cmp_scene.acquisition_date.date().isoformat(),
                "compare_pixel_status": cmp_sampled["pixel_status"],
                "compare_values": cmp_sampled["values"],
                "delta_after_minus_before": deltas,
            }

    return PixelInspectResponse(
        lon=lon,
        lat=lat,
        inside_aoi=True,
        scene_id=scene.id,
        product_id=scene.product_id,
        acquisition_date=scene.acquisition_date.date(),
        pixel_status=sampled["pixel_status"],
        scl_class=sampled["scl_class"],
        scl_label_fa=sampled["scl_label_fa"],
        values=sampled["values"],
        comparison=comparison_info,
    )
