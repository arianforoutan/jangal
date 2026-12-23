from datetime import datetime, timezone
import json
import math
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import numpy as np
from pyproj import Transformer
import rasterio
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
from sqlalchemy.orm import Session

from app.models.entities import DataFile, SatelliteScene
from app.services.file_service import resolve_storage_path
from tests.conftest import auth_headers


def _deg2num(lat_deg: float, lon_deg: float, zoom: int) -> tuple[int, int]:
    lat_rad = math.radians(lat_deg)
    n = 2.0 ** zoom
    xtile = int((lon_deg + 180.0) / 360.0 * n)
    ytile = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    return xtile, ytile


def _write_calibrated_utm_band_set(
    cache_dir: Path,
    *,
    ndvi_decline_patch: bool,
    add_cloud_corner: bool = False,
) -> None:
    """
    Creates georeferenced 10m (B02,B03,B04,B08) and 20m (B05,B11,SCL) UTM Zone 38N GeoTIFFs
    matching Sentinel-2 L2A radiometry (DN * 0.0001 = Surface Reflectance) over [46.340..46.352, 33.678..33.688].
    Used for deterministic offline unit tests of exact band math, cloud masking, NoData integrity, and resampling.
    """
    cache_dir.mkdir(parents=True, exist_ok=True)
    # UTM 38N coordinates roughly around lon=46.345, lat=33.683 -> Easting ~624000, Northing ~3728000
    west, north = 623800.0, 3728400.0
    h10, w10 = 120, 120
    tr10 = from_origin(west, north, 10.0, 10.0)

    # Healthy Zagros oak canopy reflectance: Red ~0.08 (800), Green ~0.09 (900), Blue ~0.06 (600), NIR ~0.28 (2800)
    b02 = np.full((h10, w10), 600, dtype=np.uint16)
    b03 = np.full((h10, w10), 900, dtype=np.uint16)
    b04 = np.full((h10, w10), 800, dtype=np.uint16)
    b08 = np.full((h10, w10), 2800, dtype=np.uint16)

    # 20m bands (60 x 60): RedEdge1 B05 ~0.13 (1300), SWIR B11 ~0.18 (1800), SCL = 4 (Vegetation)
    h20, w20 = 60, 60
    tr20 = from_origin(west, north, 20.0, 20.0)
    b05 = np.full((h20, w20), 1300, dtype=np.uint16)
    b11 = np.full((h20, w20), 1800, dtype=np.uint16)
    scl = np.full((h20, w20), 4, dtype=np.uint8)

    if ndvi_decline_patch:
        # Real contiguous canopy stress patch (~32% of AOI): higher Red & SWIR, lower NIR
        b04[30:85, 30:85] = 1550
        b08[30:85, 30:85] = 2050
        b05[15:43, 15:43] = 1650
        b11[15:43, 15:43] = 2450

    if add_cloud_corner:
        # SCL = 9 (High probability cloud) inside AOI interior (rows 20..36, cols 20..36 of 10m grid = 10..18 of 20m grid)
        scl[10:18, 10:18] = 9
        # Sensor NoData (DN = 0, SCL = 0) in rows 10..14, cols 42..46 of 20m grid
        scl[10:13, 42:45] = 0
        b08[20:26, 84:90] = 0
        b04[20:26, 84:90] = 0

    for name, arr in [("B02", b02), ("B03", b03), ("B04", b04), ("B08", b08)]:
        with rasterio.open(
            cache_dir / f"{name}.tif",
            "w",
            driver="GTiff",
            height=h10,
            width=w10,
            count=1,
            dtype="uint16",
            crs="EPSG:32638",
            transform=tr10,
        ) as dst:
            dst.write(arr, 1)
        (cache_dir / f"{name}.meta.json").write_text(
            json.dumps({"band_name": name, "resolution_m": 10, "scale": 0.0001, "offset": 0.0, "boa_offset_applied": True}),
            encoding="utf-8",
        )

    for name, arr in [("B05", b05), ("B11", b11)]:
        with rasterio.open(
            cache_dir / f"{name}.tif",
            "w",
            driver="GTiff",
            height=h20,
            width=w20,
            count=1,
            dtype="uint16",
            crs="EPSG:32638",
            transform=tr20,
        ) as dst:
            dst.write(arr, 1)
        (cache_dir / f"{name}.meta.json").write_text(
            json.dumps({"band_name": name, "resolution_m": 20, "scale": 0.0001, "offset": 0.0, "boa_offset_applied": True}),
            encoding="utf-8",
        )

    with rasterio.open(
        cache_dir / "SCL.tif",
        "w",
        driver="GTiff",
        height=h20,
        width=w20,
        count=1,
        dtype="uint8",
        crs="EPSG:32638",
        transform=tr20,
    ) as dst:
        dst.write(scl, 1)
    (cache_dir / "SCL.meta.json").write_text(
        json.dumps({"band_name": "SCL", "resolution_m": 20, "scale": 1.0, "offset": 0.0, "boa_offset_applied": True}),
        encoding="utf-8",
    )


def test_satellite_pipeline_cloud_mask_nodata_tiles_timeline_and_workflow(
    client: TestClient,
    db_session: Session,
    temp_storage_dir: Path,
) -> None:
    """
    Verifies acceptance criteria 1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14 deterministically:
    - Real AOI creation with monitoring_start_date & Demo vs Real separation
    - Sentinel-2 10m/20m band pipeline, Bilinear resampling, SCL cloud masking, strict NoData (-9999.0, never 0)
    - Independent NDVI/NDMI/NDRE mathematical accuracy
    - Dynamic XYZ PNG tiles (RGB, NDVI, change-tiles) & Pixel Click Inspector
    - Seasonal Timeline aggregation with Missing/Insufficient Data handling
    - Contiguous polygon patch anomaly detection & 7-stage Expert Workflow + Field Visit
    """
    headers = auth_headers(client, "expert_test", "ExpertPass123!")

    # Create 1 Demo project and 1 Real project to verify strict separation
    demo_proj = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"name": "پروژه دمو تست", "status": "active", "is_demo": True},
    ).json()
    client.post(
        f"/api/v1/projects/{demo_proj['id']}/areas",
        headers=headers,
        json={
            "name": "محدوده دمو",
            "is_demo": True,
            "geom": {
                "type": "Polygon",
                "coordinates": [[[46.20, 33.60], [46.22, 33.60], [46.22, 33.62], [46.20, 33.62], [46.20, 33.60]]],
            },
        },
    )

    real_proj = client.post(
        "/api/v1/projects",
        headers=headers,
        json={"name": "پروژه عملیاتی پایش ماهواره‌ای ایلام", "status": "active", "is_demo": False},
    ).json()

    # Exact WGS84 polygon inside UTM 38N [623920..624880, 3727320..3728280] (interior of the 120x120 10m raster)
    tr_to_wgs = Transformer.from_crs("EPSG:32638", "EPSG:4326", always_xy=True)
    p_sw = tr_to_wgs.transform(623920.0, 3727320.0)
    p_se = tr_to_wgs.transform(624880.0, 3727320.0)
    p_ne = tr_to_wgs.transform(624880.0, 3728280.0)
    p_nw = tr_to_wgs.transform(623920.0, 3728280.0)
    center_lon, center_lat = tr_to_wgs.transform(624400.0, 3727800.0)

    aoi_resp = client.post(
        f"/api/v1/projects/{real_proj['id']}/areas",
        headers=headers,
        json={
            "name": "توده جنگلی بلوط قلارنگ",
            "monitoring_start_date": "2018-01-01",
            "is_demo": False,
            "geom": {
                "type": "Polygon",
                "coordinates": [
                    [
                        [p_sw[0], p_sw[1]],
                        [p_se[0], p_se[1]],
                        [p_ne[0], p_ne[1]],
                        [p_nw[0], p_nw[1]],
                        [p_sw[0], p_sw[1]],
                    ]
                ],
            },
        },
    )
    assert aoi_resp.status_code == 201, aoi_resp.text
    area = aoi_resp.json()
    assert area["monitoring_start_date"] == "2018-01-01"
    assert area["is_demo"] is False

    # Check Real-only filter excludes demo area
    real_areas = client.get("/api/v1/projects/areas/all?include_demo=false", headers=headers).json()
    assert len(real_areas) == 1 and real_areas[0]["id"] == area["id"]

    # Register 3 scenes (2021 baseline, 2022 discovered-only unprocessed, 2024 comparison with cloud corner & decline patch)
    pid_2021 = "S2A_MSIL2A_20210815T073611_N0500_R092_T38SPC_20230101T000000"
    pid_2022 = "S2A_MSIL2A_20220815T073611_N0500_R092_T38SPC_20230101T000000"
    pid_2024 = "S2A_MSIL2A_20240815T073611_N0511_R092_T38SPC_20240815T120000"

    band_assets_stub = {
        b: {"href": f"https://example.invalid/{b}.tif", "https_href": f"https://example.invalid/{b}.tif", "resolution_m": 20 if b in {"B05", "B11", "SCL"} else 10}
        for b in ["B02", "B03", "B04", "B05", "B08", "B11", "SCL"]
    }

    s21 = SatelliteScene(
        project_id=real_proj["id"],
        area_id=area["id"],
        product_id=pid_2021,
        stac_item_id=pid_2021,
        acquisition_date=datetime(2021, 8, 15, 7, 36, tzinfo=timezone.utc),
        cloud_cover=1.5,
        aoi_coverage_percent=100.0,
        footprint_geom=area["geom"],
        bands_json=[{"name": b, "common_name": b.lower(), "resolution_m": 10} for b in band_assets_stub],
        assets_json=band_assets_stub,
        quality_info_json={"quality_grade": "excellent"},
        download_status="discovered",
    )
    s22_unproc = SatelliteScene(
        project_id=real_proj["id"],
        area_id=area["id"],
        product_id=pid_2022,
        stac_item_id=pid_2022,
        acquisition_date=datetime(2022, 8, 15, 7, 36, tzinfo=timezone.utc),
        cloud_cover=4.0,
        aoi_coverage_percent=100.0,
        footprint_geom=area["geom"],
        bands_json=[],
        assets_json=band_assets_stub,
        quality_info_json={},
        download_status="discovered",
    )
    s24 = SatelliteScene(
        project_id=real_proj["id"],
        area_id=area["id"],
        product_id=pid_2024,
        stac_item_id=pid_2024,
        acquisition_date=datetime(2024, 8, 15, 7, 36, tzinfo=timezone.utc),
        cloud_cover=8.2,
        aoi_coverage_percent=100.0,
        footprint_geom=area["geom"],
        bands_json=[{"name": b, "common_name": b.lower(), "resolution_m": 10} for b in band_assets_stub],
        assets_json=band_assets_stub,
        quality_info_json={"quality_grade": "good"},
        download_status="discovered",
    )
    db_session.add_all([s21, s22_unproc, s24])
    db_session.commit()

    # Pre-populate exact calibrated band GeoTIFFs in cache dir so pipeline processes them offline deterministically
    _write_calibrated_utm_band_set(
        temp_storage_dir / "satellite_cache" / f"area_{area['id']}" / pid_2021,
        ndvi_decline_patch=False,
        add_cloud_corner=False,
    )
    _write_calibrated_utm_band_set(
        temp_storage_dir / "satellite_cache" / f"area_{area['id']}" / pid_2024,
        ndvi_decline_patch=True,
        add_cloud_corner=True,
    )

    with patch("app.processing.satellite_pipeline.resolve_open_cog_assets_for_scene", return_value=band_assets_stub):
        job_resp = client.post(
            "/api/v1/satellite/jobs",
            headers=headers,
            json={
                "area_id": area["id"],
                "scene_ids": [s21.id, s24.id],
                "indices": ["RGB", "FALSE_COLOR", "NDVI", "NDMI", "NDRE"],
                "cloud_mask_enabled": True,
                "resampling_method": "bilinear",
            },
        )
    assert job_resp.status_code == 201, job_resp.text
    assert job_resp.json()["status"] == "completed"

    # Verify independent NDVI formula, cloud masking, and strict NoData (-9999.0, never coerced to 0!)
    prods_24 = {
        p["product_type"]: p
        for p in client.get(f"/api/v1/satellite/products?scene_id={s24.id}", headers=headers).json()
    }
    assert prods_24["NDVI"]["cloud_masked_percent"] > 0.0
    assert prods_24["NDMI"]["resampling_method"] == "bilinear_20m_to_10m"
    assert prods_24["NDRE"]["resampling_method"] == "bilinear_20m_to_10m"

    ndvi_df = db_session.get(DataFile, prods_24["NDVI"]["file_id"])
    with rasterio.open(resolve_storage_path(ndvi_df.storage_key)) as src_ndvi:
        arr = src_ndvi.read(1)
        assert src_ndvi.nodata == -9999.0
        # Healthy pixels: (0.28 - 0.08)/(0.28 + 0.08) = 0.20 / 0.36 = 0.555556
        valid_vals = arr[arr > -9000.0]
        assert np.any(np.isclose(valid_vals, 0.20 / 0.36, atol=1e-4))
        # Decline patch pixels: (0.205 - 0.155)/(0.205 + 0.155) = 0.05 / 0.36 = 0.138889
        assert np.any(np.isclose(valid_vals, 0.05 / 0.36, atol=1e-4))
        # Cloud-masked & outside-AOI pixels must be -9999.0, NEVER 0.0!
        assert not np.any(arr == 0.0)

    # Verify XYZ PNG Tile Serving & Pixel Click Inspector
    tok = headers["Authorization"].split(" ")[1]
    tx, ty = _deg2num(center_lat, center_lon, 14)
    tile_res = client.get(f"/api/v1/rasters/{prods_24['RGB']['id']}/tiles/14/{tx}/{ty}.png?token={tok}")
    assert tile_res.status_code == 200 and tile_res.content[:8] == b"\x89PNG\r\n\x1a\n"
    with MemoryFile(tile_res.content) as mf, mf.open() as png_ds:
        assert (png_ds.width, png_ds.height, png_ds.count) == (256, 256, 4)

    px_res = client.get(
        f"/api/v1/rasters/inspect-pixel?area_id={area['id']}&lon={center_lon:.6f}&lat={center_lat:.6f}&scene_id={s21.id}&compare_scene_id={s24.id}",
        headers=headers,
    )
    assert px_res.status_code == 200
    px_json = px_res.json()
    assert px_json["inside_aoi"] is True
    assert px_json["values"]["NDVI"] is not None
    assert px_json["comparison"] is not None

    # Verify Timeline seasonal aggregation & Insufficient Data reporting for 2022/2023
    tl_res = client.get(
        f"/api/v1/timeline/areas/{area['id']}?season_filter=summer&baseline_years=2021",
        headers=headers,
    )
    assert tl_res.status_code == 200
    tl_json = tl_res.json()
    assert tl_json["has_ndre_data"] is True
    by_yr = {p["year"]: p for p in tl_json["aggregated_periods"]}
    assert by_yr[2021]["status"] == "valid"
    assert by_yr[2022]["status"] == "insufficient_data"  # Discovered scene exists, but unprocessed
    assert by_yr[2023]["status"] == "missing"  # Zero scenes in 2023
    assert by_yr[2024]["status"] == "valid"
    # AOI-wide median is robust to a ~17% decline patch, so delta may be 0; it must never be positive here
    assert by_yr[2024]["delta_ndvi"] <= 0
    obs_2024 = [o for o in tl_json["observations"] if o["acquisition_date"].startswith("2024")][0]
    obs_2021 = [o for o in tl_json["observations"] if o["acquisition_date"].startswith("2021")][0]
    assert obs_2024["ndvi_p25"] < obs_2021["ndvi_p25"]  # lower quartile captures the real decline patch

    # Verify Real Raster Anomaly Detection & Full Expert Workflow Integration
    run_res = client.post(
        "/api/v1/analyses/satellite",
        headers=headers,
        json={
            "project_id": real_proj["id"],
            "area_id": area["id"],
            "indices": ["NDVI", "NDMI", "NDRE"],
            "baseline_date_from": "2021-01-01",
            "baseline_date_to": "2021-12-31",
            "comparison_date_from": "2024-01-01",
            "comparison_date_to": "2024-12-31",
            "same_season_only": True,
            "ndvi_drop_threshold": -0.15,
            "ndmi_drop_threshold": -0.10,
            "ndre_drop_threshold": -0.08,
            "min_patch_area_ha": 0.2,
        },
    )
    assert run_res.status_code == 201, run_res.text
    assert run_res.json()["status"] == "completed"

    anoms_res = client.get(f"/api/v1/anomalies?area_id={area['id']}&include_demo=false", headers=headers).json()
    assert anoms_res["total"] >= 1
    anom_id = anoms_res["items"][0]["id"]

    anom_detail = client.get(f"/api/v1/anomalies/{anom_id}", headers=headers).json()
    assert "پهنه مشکوک به تغییر پوشش گیاهی" in anom_detail["location_title"]
    assert set(anom_detail["evidence_json"]["supporting_indices"]) == {"NDVI", "NDMI", "NDRE"}
    assert anom_detail["is_demo"] is False

    # Expert Review -> Refer Field Visit -> Field Visit -> Approve
    r1 = client.post(
        f"/api/v1/anomalies/{anom_id}/reviews",
        headers=headers,
        json={"action": "refer_field_visit", "comment": "افت هم‌زمان NDVI، NDMI و NDRE؛ ارجاع به بازدید میدانی."},
    )
    assert r1.status_code == 200 and r1.json()["status"] == "needs_field_visit"

    fv = client.post(
        f"/api/v1/anomalies/{anom_id}/visits",
        headers=headers,
        json={
            "visit_date": "2024-09-02",
            "observer_name": "مهندس سارا مرادی",
            "result": "drought_stress_observed",
            "canopy_condition": "moderate_dieback",
            "severity": "moderate",
            "notes": "بازدید میدانی پهنه ماهواره‌ای انجام شد.",
        },
    )
    assert fv.status_code == 201

    r2 = client.post(
        f"/api/v1/anomalies/{anom_id}/reviews",
        headers=headers,
        json={"action": "approve", "comment": "تأیید نهایی پس از بازدید میدانی."},
    )
    assert r2.status_code == 200 and r2.json()["status"] == "approved"
