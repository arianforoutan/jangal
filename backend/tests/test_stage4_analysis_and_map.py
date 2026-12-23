import io

from fastapi.testclient import TestClient
import numpy as np
import rasterio
from rasterio.transform import from_bounds

from tests.conftest import auth_headers


def _create_project_and_area(client: TestClient, hdr: dict[str, str]) -> tuple[int, int]:
    proj = client.post(
        "/api/v1/projects",
        headers=hdr,
        json={"name": "پروژه تحلیل زاگرس", "region_name": "ایلام"},
    ).json()
    area = client.post(
        f"/api/v1/projects/{proj['id']}/areas",
        headers=hdr,
        json={
            "name": "محدوده پایش کبیرکوه",
            "geom": {
                "type": "Polygon",
                "coordinates": [[[46.30, 33.60], [46.40, 33.60], [46.40, 33.70], [46.30, 33.70], [46.30, 33.60]]],
            },
            "crs": "EPSG:4326",
        },
    ).json()
    return proj["id"], area["id"]


def _make_spectral_geotiff(red_val: float, nir_val: float, degraded_corner: bool = False) -> bytes:
    width, height = 8, 8
    transform = from_bounds(46.31, 33.61, 46.39, 33.69, width, height)
    red = np.full((height, width), red_val, dtype=np.float32)
    nir = np.full((height, width), nir_val, dtype=np.float32)
    if degraded_corner:
        # Top-left quadrant has sharp NIR drop and Red increase -> real NDVI drop!
        red[:4, :4] = 0.25
        nir[:4, :4] = 0.30
    with rasterio.MemoryFile() as mem:
        with mem.open(
            driver="GTiff",
            height=height,
            width=width,
            count=2,
            dtype=rasterio.float32,
            crs="EPSG:4326",
            transform=transform,
        ) as dst:
            dst.write(red, 1)
            dst.write(nir, 2)
            dst.set_band_description(1, "Red")
            dst.set_band_description(2, "NIR")
        return mem.read()


def test_at05_at07_at11_real_ndvi_analysis_job_map_and_reproducibility(client: TestClient) -> None:
    expert_hdr = auth_headers(client, "expert_test", "ExpertPass123!")
    proj_id, area_id = _create_project_and_area(client, expert_hdr)

    # Upload Baseline (2024) and Comparison (2025) 2-band GeoTIFF rasters
    ds_base = client.post(
        "/api/v1/datasets",
        headers=expert_hdr,
        data={
            "name": "رستر مرجع تابستان ۱۴۰۳",
            "source": "Sentinel-2 L2A",
            "project_id": str(proj_id),
            "area_id": str(area_id),
            "period_label": "2024-summer",
        },
        files={"file": ("s2_2024.tif", _make_spectral_geotiff(0.10, 0.50, degraded_corner=False), "image/tiff")},
    ).json()

    ds_comp = client.post(
        "/api/v1/datasets",
        headers=expert_hdr,
        data={
            "name": "رستر مقایسه تابستان ۱۴۰۴",
            "source": "Sentinel-2 L2A",
            "project_id": str(proj_id),
            "area_id": str(area_id),
            "period_label": "2025-summer",
        },
        files={"file": ("s2_2025.tif", _make_spectral_geotiff(0.10, 0.50, degraded_corner=True), "image/tiff")},
    ).json()

    # Baseline NDVI = (0.50 - 0.10)/(0.50 + 0.10) = 0.6667
    # Degraded corner Comparison NDVI = (0.30 - 0.25)/(0.30 + 0.25) = 0.0909 -> change = -0.5758 (4 blocks out of 16!)
    run_resp = client.post(
        "/api/v1/analyses",
        headers=expert_hdr,
        json={
            "project_id": proj_id,
            "area_id": area_id,
            "input_dataset_ids": [ds_base["id"], ds_comp["id"]],
            "metric": "NDVI",
            "baseline_period": "2024-summer",
            "comparison_period": "2025-summer",
            "change_threshold": -0.15,
            "description": "مقایسه واقعی باندهای Red و NIR بین تابستان ۱۴۰۳ و ۱۴۰۴",
        },
    )
    assert run_resp.status_code == 201, run_resp.text
    run_data = run_resp.json()
    assert run_data["job_id"].startswith("job_")

    # Check Job endpoint (AT-05)
    job_resp = client.get(f"/api/v1/jobs/{run_data['job_id']}", headers=expert_hdr)
    assert job_resp.status_code == 200
    job = job_resp.json()
    assert job["status"] == "completed"
    assert job["progress_percent"] == 100
    assert job["summary_json"]["detected_anomalies_count"] == 4

    # Check Map layers endpoint (AT-07)
    map_resp = client.get(f"/api/v1/map/layers?project_id={proj_id}", headers=expert_hdr)
    assert map_resp.status_code == 200
    map_data = map_resp.json()
    assert len(map_data["areas"]) == 1
    assert len(map_data["anomalies"]) == 4
    first_anom = map_data["anomalies"][0]
    assert first_anom["metric"] == "NDVI"
    assert abs(first_anom["baseline_value"] - 0.6667) < 0.01
    assert abs(first_anom["comparison_value"] - 0.0909) < 0.01
    assert first_anom["change_value"] < -0.55
    assert "علت زوال را مشخص نمی‌کند" in first_anom["limitations"]
    assert first_anom["status"] == "new"

    # Reproducibility rerun (AT-11)
    rerun_resp = client.post(f"/api/v1/analyses/{run_data['id']}/rerun", headers=expert_hdr)
    assert rerun_resp.status_code == 201
    assert rerun_resp.json()["summary_json"]["detected_anomalies_count"] == 4


def test_at06_quality_stop_on_cloudy_data_and_quarantine_block(client: TestClient) -> None:
    expert_hdr = auth_headers(client, "expert_test", "ExpertPass123!")
    proj_id, area_id = _create_project_and_area(client, expert_hdr)

    # 1. Cloudy CSV observations (>80% cloud cover) -> AnalysisRun stops cleanly with stopped_quality
    cloudy_csv = (
        "zone_id,lon,lat,date,nir,swir,cloud_cover\n"
        "Z1,46.35,33.65,2024-07-01,0.45,0.20,88.0\n"
        "Z1,46.35,33.65,2025-07-01,0.25,0.30,92.0\n"
    )
    ds_cloudy = client.post(
        "/api/v1/datasets",
        headers=expert_hdr,
        data={"name": "مشاهدات ابری", "project_id": str(proj_id)},
        files={"file": ("cloudy.csv", cloudy_csv.encode("utf-8"), "text/csv")},
    ).json()
    assert ds_cloudy["validation_status"] == "valid"

    run_cloudy = client.post(
        "/api/v1/analyses",
        headers=expert_hdr,
        json={
            "project_id": proj_id,
            "area_id": area_id,
            "input_dataset_ids": [ds_cloudy["id"]],
            "metric": "NDMI",
            "baseline_period": "2024",
            "comparison_period": "2025",
            "max_cloud_cover": 40.0,
        },
    )
    assert run_cloudy.status_code == 201
    assert run_cloudy.json()["status"] == "stopped_quality"
    assert "پوشش ابر" in (run_cloudy.json()["error_message"] or "")
