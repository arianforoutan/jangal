from functools import lru_cache
import math
from pathlib import Path
from typing import Any, Optional
import warnings

import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.enums import Resampling
from rasterio.errors import NotGeoreferencedWarning
from rasterio.io import MemoryFile
from rasterio.transform import from_bounds
from rasterio.warp import reproject, transform_bounds

from app.processing.satellite_pipeline import NODATA_FLOAT, NODATA_SCL, SCL_CLASS_LABELS_FA

ORIGIN_SHIFT = 20037508.342789244
TILE_SIZE = 256


def _encode_rgba_png(rgba: np.ndarray) -> bytes:
    """Encodes a (4, H, W) uint8 array to PNG bytes in-memory via Rasterio's GDAL PNG driver."""
    _, h, w = rgba.shape
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", NotGeoreferencedWarning)
        with MemoryFile() as memfile:
            with memfile.open(
                driver="PNG",
                width=w,
                height=h,
                count=4,
                dtype="uint8",
            ) as dst:
                dst.write(rgba)
            return memfile.read()


@lru_cache(maxsize=2)
def get_transparent_tile_png(size: int = TILE_SIZE) -> bytes:
    empty = np.zeros((4, size, size), dtype=np.uint8)
    return _encode_rgba_png(empty)


def xyz_tile_bounds_3857_and_4326(z: int, x: int, y: int) -> tuple[tuple[float, float, float, float], tuple[float, float, float, float]]:
    n = 2.0 ** z
    span = (2.0 * ORIGIN_SHIFT) / n
    minx = -ORIGIN_SHIFT + x * span
    maxx = minx + span
    maxy = ORIGIN_SHIFT - y * span
    miny = maxy - span

    lon_min = (x / n) * 360.0 - 180.0
    lon_max = ((x + 1) / n) * 360.0 - 180.0
    lat_max = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * y / n))))
    lat_min = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * (y + 1) / n))))

    return (minx, miny, maxx, maxy), (lon_min, lat_min, lon_max, lat_max)


def _bboxes_intersect(b1: tuple[float, float, float, float], b2: list[float]) -> bool:
    if len(b2) != 4:
        return True
    return not (b1[2] < b2[0] or b1[0] > b2[2] or b1[3] < b2[1] or b1[1] > b2[3])


def _apply_index_colormap(arr: np.ndarray, product_type: str) -> np.ndarray:
    """Maps a (H, W) float32 index raster with NaN/NODATA_FLOAT to a (4, H, W) uint8 RGBA array."""
    h, w = arr.shape
    rgba = np.zeros((4, h, w), dtype=np.uint8)
    valid = np.isfinite(arr) & (arr > -9000.0)
    if not np.any(valid):
        return rgba

    vals = arr[valid]
    pt = product_type.upper()

    if pt in {"NDVI", "NDRE"}:
        # Tailored semi-arid to dense forest palette [-0.05 .. 0.65]
        stops = np.array([-0.05, 0.10, 0.22, 0.36, 0.52, 0.68], dtype=np.float32)
        r_lut = np.array([161, 217, 163, 77, 21, 6], dtype=np.float32)
        g_lut = np.array([98, 179, 210, 175, 128, 78], dtype=np.float32)
        b_lut = np.array([7, 16, 53, 74, 61, 59], dtype=np.float32)
        alpha_vals = np.full(vals.shape, 228, dtype=np.uint8)
    elif pt == "NDMI":
        # Canopy moisture palette [-0.35 .. +0.35]: dry rust -> amber -> pale -> teal -> deep blue
        stops = np.array([-0.35, -0.15, 0.0, 0.15, 0.35], dtype=np.float32)
        r_lut = np.array([154, 234, 236, 20, 29], dtype=np.float32)
        g_lut = np.array([52, 179, 252, 184, 78], dtype=np.float32)
        b_lut = np.array([18, 8, 203, 166, 216], dtype=np.float32)
        alpha_vals = np.full(vals.shape, 228, dtype=np.uint8)
    else:
        # TEMPORAL_CHANGE diverging palette [-0.28 .. +0.28]: crimson decline -> translucent neutral -> emerald recovery
        stops = np.array([-0.28, -0.14, -0.05, 0.0, 0.06, 0.18, 0.28], dtype=np.float32)
        r_lut = np.array([136, 225, 251, 220, 110, 16, 4], dtype=np.float32)
        g_lut = np.array([19, 29, 146, 220, 231, 185, 120], dtype=np.float32)
        b_lut = np.array([55, 72, 60, 220, 183, 129, 87], dtype=np.float32)
        a_lut = np.array([238, 225, 195, 45, 175, 215, 235], dtype=np.float32)
        alpha_vals = np.clip(np.interp(vals, stops, a_lut), 0, 255).astype(np.uint8)

    rgba[0][valid] = np.clip(np.interp(vals, stops, r_lut), 0, 255).astype(np.uint8)
    rgba[1][valid] = np.clip(np.interp(vals, stops, g_lut), 0, 255).astype(np.uint8)
    rgba[2][valid] = np.clip(np.interp(vals, stops, b_lut), 0, 255).astype(np.uint8)
    rgba[3][valid] = alpha_vals
    return rgba


def render_product_xyz_tile(
    tif_path: Path,
    product_type: str,
    wgs84_bounds: list[float],
    z: int,
    x: int,
    y: int,
) -> bytes:
    bounds_3857, bounds_4326 = xyz_tile_bounds_3857_and_4326(z, x, y)
    if not _bboxes_intersect(bounds_4326, wgs84_bounds):
        return get_transparent_tile_png()

    dst_transform = from_bounds(*bounds_3857, TILE_SIZE, TILE_SIZE)
    pt = product_type.upper()

    with rasterio.open(tif_path) as src:
        if pt in {"RGB", "FALSE_COLOR"} and src.count >= 4:
            src_rgba = src.read()
            src_w = (src_rgba[3].astype(np.float32)) / 255.0
            if not np.any(src_w > 0):
                return get_transparent_tile_png()

            dst_w = np.zeros((TILE_SIZE, TILE_SIZE), dtype=np.float32)
            reproject(
                source=src_w,
                destination=dst_w,
                src_transform=src.transform,
                src_crs=src.crs,
                src_nodata=0.0,
                dst_transform=dst_transform,
                dst_crs="EPSG:3857",
                dst_nodata=0.0,
                resampling=Resampling.bilinear,
            )
            valid_px = dst_w > 0.03
            if not np.any(valid_px):
                return get_transparent_tile_png()

            dst_rgba = np.zeros((4, TILE_SIZE, TILE_SIZE), dtype=np.uint8)
            for b_idx in range(3):
                src_premult = src_rgba[b_idx].astype(np.float32) * src_w
                dst_premult = np.zeros((TILE_SIZE, TILE_SIZE), dtype=np.float32)
                reproject(
                    source=src_premult,
                    destination=dst_premult,
                    src_transform=src.transform,
                    src_crs=src.crs,
                    src_nodata=0.0,
                    dst_transform=dst_transform,
                    dst_crs="EPSG:3857",
                    dst_nodata=0.0,
                    resampling=Resampling.bilinear,
                )
                unpremult = np.zeros((TILE_SIZE, TILE_SIZE), dtype=np.float32)
                unpremult[valid_px] = dst_premult[valid_px] / dst_w[valid_px]
                dst_rgba[b_idx] = np.clip(np.round(unpremult), 0, 255).astype(np.uint8)

            dst_rgba[3][valid_px] = np.clip(np.round(dst_w[valid_px] * 255.0), 0, 255).astype(np.uint8)
            return _encode_rgba_png(dst_rgba)

        dst_float = np.full((TILE_SIZE, TILE_SIZE), np.nan, dtype=np.float32)
        reproject(
            source=rasterio.band(src, 1),
            destination=dst_float,
            src_transform=src.transform,
            src_crs=src.crs,
            src_nodata=src.nodata if src.nodata is not None else NODATA_FLOAT,
            dst_transform=dst_transform,
            dst_crs="EPSG:3857",
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )
        rgba = _apply_index_colormap(dst_float, pt)
        if not np.any(rgba[3] > 0):
            return get_transparent_tile_png()
        return _encode_rgba_png(rgba)


def render_dynamic_change_xyz_tile(
    before_tif_path: Path,
    after_tif_path: Path,
    wgs84_bounds: list[float],
    z: int,
    x: int,
    y: int,
) -> bytes:
    bounds_3857, bounds_4326 = xyz_tile_bounds_3857_and_4326(z, x, y)
    if not _bboxes_intersect(bounds_4326, wgs84_bounds):
        return get_transparent_tile_png()

    dst_transform = from_bounds(*bounds_3857, TILE_SIZE, TILE_SIZE)
    arr_before = np.full((TILE_SIZE, TILE_SIZE), np.nan, dtype=np.float32)
    arr_after = np.full((TILE_SIZE, TILE_SIZE), np.nan, dtype=np.float32)

    with rasterio.open(before_tif_path) as src_b:
        reproject(
            source=rasterio.band(src_b, 1),
            destination=arr_before,
            src_transform=src_b.transform,
            src_crs=src_b.crs,
            src_nodata=src_b.nodata if src_b.nodata is not None else NODATA_FLOAT,
            dst_transform=dst_transform,
            dst_crs="EPSG:3857",
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )

    with rasterio.open(after_tif_path) as src_a:
        reproject(
            source=rasterio.band(src_a, 1),
            destination=arr_after,
            src_transform=src_a.transform,
            src_crs=src_a.crs,
            src_nodata=src_a.nodata if src_a.nodata is not None else NODATA_FLOAT,
            dst_transform=dst_transform,
            dst_crs="EPSG:3857",
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )

    both_valid = np.isfinite(arr_before) & (arr_before > -9000.0) & np.isfinite(arr_after) & (arr_after > -9000.0)
    if not np.any(both_valid):
        return get_transparent_tile_png()

    delta = np.full((TILE_SIZE, TILE_SIZE), np.nan, dtype=np.float32)
    delta[both_valid] = arr_after[both_valid] - arr_before[both_valid]
    rgba = _apply_index_colormap(delta, "TEMPORAL_CHANGE")
    return _encode_rgba_png(rgba)


def _autocrop_rgba(rgba: np.ndarray, pad: int = 3) -> np.ndarray:
    """Trims completely transparent outer borders while preserving aspect framing."""
    mask = rgba[3] > 5
    if not np.any(mask):
        return rgba
    rows = np.where(mask.any(axis=1))[0]
    cols = np.where(mask.any(axis=0))[0]
    r0 = max(0, int(rows[0]) - pad)
    r1 = min(rgba.shape[1], int(rows[-1]) + 1 + pad)
    c0 = max(0, int(cols[0]) - pad)
    c1 = min(rgba.shape[2], int(cols[-1]) + 1 + pad)
    return rgba[:, r0:r1, c0:c1]


def render_product_preview_png(
    tif_path: Path,
    product_type: str,
    max_dim: int = 420,
    crop_wgs84_bbox: Optional[tuple[float, float, float, float]] = None,
) -> bytes:
    """
    Renders a north-up (EPSG:3857) anti-aliased PNG preview of a processed AOI product
    without rotated UTM black wedge margins, optionally cropped around a WGS84 bbox.
    """
    pt = product_type.upper()
    with rasterio.open(tif_path) as src:
        if crop_wgs84_bbox is not None:
            minx, miny, maxx, maxy = transform_bounds("EPSG:4326", "EPSG:3857", *crop_wgs84_bbox, densify_pts=11)
        else:
            minx, miny, maxx, maxy = transform_bounds(src.crs, "EPSG:3857", *src.bounds, densify_pts=21)

        span_x = max(1.0, maxx - minx)
        span_y = max(1.0, maxy - miny)
        if span_x >= span_y:
            out_w = max(32, int(max_dim))
            out_h = max(32, int(round(max_dim * (span_y / span_x))))
        else:
            out_h = max(32, int(max_dim))
            out_w = max(32, int(round(max_dim * (span_x / span_y))))

        dst_transform = from_bounds(minx, miny, maxx, maxy, out_w, out_h)

        if pt in {"RGB", "FALSE_COLOR"} and src.count >= 4:
            src_rgba = src.read()
            src_w = src_rgba[3].astype(np.float32) / 255.0
            dst_w = np.zeros((out_h, out_w), dtype=np.float32)
            reproject(
                source=src_w,
                destination=dst_w,
                src_transform=src.transform,
                src_crs=src.crs,
                src_nodata=0.0,
                dst_transform=dst_transform,
                dst_crs="EPSG:3857",
                dst_nodata=0.0,
                resampling=Resampling.bilinear,
            )
            valid_px = dst_w > 0.03
            rgba = np.zeros((4, out_h, out_w), dtype=np.uint8)
            if np.any(valid_px):
                for b_idx in range(3):
                    src_premult = src_rgba[b_idx].astype(np.float32) * src_w
                    dst_premult = np.zeros((out_h, out_w), dtype=np.float32)
                    reproject(
                        source=src_premult,
                        destination=dst_premult,
                        src_transform=src.transform,
                        src_crs=src.crs,
                        src_nodata=0.0,
                        dst_transform=dst_transform,
                        dst_crs="EPSG:3857",
                        dst_nodata=0.0,
                        resampling=Resampling.bilinear,
                    )
                    unpremult = np.zeros((out_h, out_w), dtype=np.float32)
                    unpremult[valid_px] = dst_premult[valid_px] / dst_w[valid_px]
                    rgba[b_idx] = np.clip(np.round(unpremult), 0, 255).astype(np.uint8)
                rgba[3][valid_px] = np.clip(np.round(dst_w[valid_px] * 255.0), 0, 255).astype(np.uint8)
            if crop_wgs84_bbox is None:
                rgba = _autocrop_rgba(rgba)
            return _encode_rgba_png(rgba)

        dst_float = np.full((out_h, out_w), np.nan, dtype=np.float32)
        reproject(
            source=rasterio.band(src, 1),
            destination=dst_float,
            src_transform=src.transform,
            src_crs=src.crs,
            src_nodata=src.nodata if src.nodata is not None else NODATA_FLOAT,
            dst_transform=dst_transform,
            dst_crs="EPSG:3857",
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )
        rgba = _apply_index_colormap(dst_float, pt)
        if crop_wgs84_bbox is None:
            rgba = _autocrop_rgba(rgba)
        return _encode_rgba_png(rgba)


def sample_scene_products_at_lonlat(
    products_with_paths: dict[str, Path],
    lon: float,
    lat: float,
) -> dict[str, Any]:
    """Samples exact pixel values and SCL classification at (lon, lat) without coercion of NoData to 0."""
    values: dict[str, Optional[float]] = {}
    scl_class: Optional[int] = None
    scl_label_fa: Optional[str] = None
    pixel_status = "no_raster"

    if "SCL_MASK" in products_with_paths:
        with rasterio.open(products_with_paths["SCL_MASK"]) as src_scl:
            tr = Transformer.from_crs("EPSG:4326", src_scl.crs, always_xy=True)
            px_x, px_y = tr.transform(lon, lat)
            row, col = src_scl.index(px_x, px_y)
            if 0 <= row < src_scl.height and 0 <= col < src_scl.width:
                val = int(src_scl.read(1, window=rasterio.windows.Window(col, row, 1, 1))[0, 0])
                if val != NODATA_SCL:
                    scl_class = val
                    scl_label_fa = SCL_CLASS_LABELS_FA.get(val, f"کلاس {val}")
                    if val in {3, 8, 9, 10, 11}:
                        pixel_status = "cloud_masked"
                    elif val in {0, 1}:
                        pixel_status = "nodata"
                    else:
                        pixel_status = "valid"

    for idx_name in ("NDVI", "NDMI", "NDRE", "TEMPORAL_CHANGE"):
        if idx_name not in products_with_paths:
            continue
        with rasterio.open(products_with_paths[idx_name]) as src_idx:
            tr = Transformer.from_crs("EPSG:4326", src_idx.crs, always_xy=True)
            px_x, px_y = tr.transform(lon, lat)
            row, col = src_idx.index(px_x, px_y)
            if 0 <= row < src_idx.height and 0 <= col < src_idx.width:
                raw_v = float(src_idx.read(1, window=rasterio.windows.Window(col, row, 1, 1))[0, 0])
                if np.isfinite(raw_v) and raw_v > -9000.0:
                    values[idx_name] = round(raw_v, 4)
                    if pixel_status == "no_raster":
                        pixel_status = "valid"
                else:
                    values[idx_name] = None
                    if pixel_status == "no_raster":
                        pixel_status = "nodata"

    return {
        "pixel_status": pixel_status,
        "scl_class": scl_class,
        "scl_label_fa": scl_label_fa,
        "values": values,
    }
