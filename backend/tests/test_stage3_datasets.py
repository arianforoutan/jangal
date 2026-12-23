import io
import json
from pathlib import Path
import tempfile
import zipfile

from fastapi.testclient import TestClient
import numpy as np
from openpyxl import Workbook
from pyproj import CRS
import rasterio
from rasterio.transform import from_bounds
import shapefile

from tests.conftest import auth_headers


def _make_geotiff_bytes(with_crs: bool = True) -> bytes:
    buf = io.BytesIO()
    width, height = 8, 8
    transform = from_bounds(46.34, 33.67, 46.38, 33.70, width, height)
    red = np.full((height, width), 0.12, dtype=np.float32)
    nir = np.full((height, width), 0.48, dtype=np.float32)
    with rasterio.MemoryFile() as memfile:
        with memfile.open(
            driver="GTiff",
            height=height,
            width=width,
            count=2,
            dtype=rasterio.float32,
            crs="EPSG:4326" if with_crs else None,
            transform=transform,
        ) as dst:
            dst.write(red, 1)
            dst.write(nir, 2)
            dst.set_band_description(1, "Red")
            dst.set_band_description(2, "NIR")
        buf.write(memfile.read())
    return buf.getvalue()


def _make_shapefile_zip_bytes(include_prj: bool = True) -> bytes:
    with tempfile.TemporaryDirectory() as tmpdir:
        base = Path(tmpdir) / "plots"
        w = shapefile.Writer(str(base))
        w.field("plot_code", "C", size=20)
        w.field("date", "C", size=16)
        w.field("ndvi", "N", decimal=3)
        w.point(46.355, 33.685)
        w.record("PLT-01", "2025-07-15", 0.42)
        w.close()

        if include_prj:
            base.with_suffix(".prj").write_text(CRS.from_epsg(4326).to_wkt(), encoding="utf-8")

        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in Path(tmpdir).iterdir():
                zf.write(p, arcname=p.name)
        return zbuf.getvalue()


def test_at03_valid_spatial_and_tabular_uploads(client: TestClient) -> None:
    data_hdr = auth_headers(client, "data_test", "DataPass123!")

    # Create project first
    proj = client.post(
        "/api/v1/projects",
        headers=data_hdr,
        json={"name": "پایلوت داده‌های زاگرس", "region_name": "لرستان"},
    ).json()

    # 1. Valid GeoJSON with sample plots
    geojson_doc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"plot_code": "ZAG-01", "date": "2025-06-10", "ndvi": 0.44, "canopy_cover": 62.5},
                "geometry": {"type": "Point", "coordinates": [48.251, 33.482]},
            },
            {
                "type": "Feature",
                "properties": {"plot_code": "ZAG-02", "date": "2025-06-10", "ndvi": 0.31, "canopy_cover": 41.0},
                "geometry": {"type": "Point", "coordinates": [48.265, 33.491]},
            },
        ],
    }
    resp_gj = client.post(
        "/api/v1/datasets",
        headers=data_hdr,
        data={
            "name": "قطعات نمونه بلوط لرستان",
            "source": "پایش میدانی ۱۴۰۴",
            "project_id": str(proj["id"]),
            "dataset_type": "field_samples",
        },
        files={"file": ("plots.geojson", json.dumps(geojson_doc).encode("utf-8"), "application/geo+json")},
    )
    assert resp_gj.status_code == 201, resp_gj.text
    ds_gj = resp_gj.json()
    assert ds_gj["validation_status"] == "valid"
    assert ds_gj["crs"] == "EPSG:4326"
    assert ds_gj["feature_count"] == 2
    assert ds_gj["bbox_json"] == [48.251, 33.482, 48.265, 33.491]
    assert ds_gj["metadata_json"]["ingested_sample_plots"] == 2

    # 2. Valid Excel (.xlsx)
    wb = Workbook()
    ws = wb.active
    ws.append(["zone_id", "lon", "lat", "date", "red", "nir", "swir"])
    ws.append(["Z-101", 46.35, 33.68, "2025-07-01", 0.14, 0.46, 0.22])
    xbuf = io.BytesIO()
    wb.save(xbuf)
    resp_xl = client.post(
        "/api/v1/datasets",
        headers=data_hdr,
        data={"name": "مشاهدات طیفی اکسل", "source": "آزمایشگاه سنجش‌ازدور"},
        files={"file": ("spectral.xlsx", xbuf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert resp_xl.status_code == 201
    assert resp_xl.json()["validation_status"] == "valid"
    assert resp_xl.json()["feature_count"] == 1

    # 3. Valid GeoTIFF
    tiff_bytes = _make_geotiff_bytes(with_crs=True)
    resp_tif = client.post(
        "/api/v1/datasets",
        headers=data_hdr,
        data={"name": "تصویر Sentinel-2 نمونه", "source": "Sentinel-2 L2A"},
        files={"file": ("s2_clip.tif", tiff_bytes, "image/tiff")},
    )
    assert resp_tif.status_code == 201, resp_tif.text
    ds_tif = resp_tif.json()
    assert ds_tif["validation_status"] == "valid"
    assert ds_tif["crs"] == "EPSG:4326"
    assert ds_tif["bbox_json"] == [46.34, 33.67, 46.38, 33.7]
    assert ds_tif["feature_count"] == 16  # 4x4 grid blocks extracted

    # 4. Valid Shapefile (.zip)
    shp_zip = _make_shapefile_zip_bytes(include_prj=True)
    resp_shp = client.post(
        "/api/v1/datasets",
        headers=data_hdr,
        data={"name": "شیپ‌فایل قطعات پایش", "source": "اداره کل منابع طبیعی"},
        files={"file": ("plots_shp.zip", shp_zip, "application/zip")},
    )
    assert resp_shp.status_code == 201, resp_shp.text
    assert resp_shp.json()["validation_status"] == "valid"
    assert resp_shp.json()["crs"] == "EPSG:4326"


def test_at04_quarantine_invalid_or_missing_crs_and_zip_security(client: TestClient) -> None:
    data_hdr = auth_headers(client, "data_test", "DataPass123!")
    viewer_hdr = auth_headers(client, "viewer_test", "ViewerPass123!")

    # Viewer role cannot upload datasets
    assert (
        client.post(
            "/api/v1/datasets",
            headers=viewer_hdr,
            data={"name": "غیرمجاز"},
            files={"file": ("a.csv", b"lon,lat,date\n46,33,2025-01-01", "text/csv")},
        ).status_code
        == 403
    )

    # 1. GeoTIFF without CRS -> Quarantined
    no_crs_tif = _make_geotiff_bytes(with_crs=False)
    resp_q1 = client.post(
        "/api/v1/datasets",
        headers=data_hdr,
        data={"name": "رستر فاقد سیستم تصویر", "source": "نامشخص"},
        files={"file": ("nocrs.tif", no_crs_tif, "image/tiff")},
    )
    assert resp_q1.status_code == 201
    assert resp_q1.json()["validation_status"] == "quarantined"
    assert any(e["code"] == "MISSING_RASTER_CRS" for e in resp_q1.json()["validation_errors_json"])

    # 2. Shapefile missing .prj -> Quarantined
    no_prj_zip = _make_shapefile_zip_bytes(include_prj=False)
    resp_q2 = client.post(
        "/api/v1/datasets",
        headers=data_hdr,
        data={"name": "شیپ‌فایل بدون prj"},
        files={"file": ("noprj.zip", no_prj_zip, "application/zip")},
    )
    assert resp_q2.status_code == 201
    assert resp_q2.json()["validation_status"] == "quarantined"
    assert any(e["code"] == "INCOMPLETE_SHAPEFILE" for e in resp_q2.json()["validation_errors_json"])

    # 3. CSV without temporal column or with out-of-range coordinates -> Quarantined with row errors
    bad_csv = "id,lon,lat,ndvi\n1,46.35,33.68,0.45\n2,999.0,33.68,1.5\n"
    resp_q3 = client.post(
        "/api/v1/datasets",
        headers=data_hdr,
        data={"name": "جدول دارای خطای ردیف"},
        files={"file": ("bad.csv", bad_csv.encode("utf-8"), "text/csv")},
    )
    assert resp_q3.status_code == 201
    q3_data = resp_q3.json()
    assert q3_data["validation_status"] == "quarantined"
    assert len(q3_data["validation_errors_json"]) >= 2

    # 4. Security: Zip Slip path traversal must be rejected with 400
    evil_zip = io.BytesIO()
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../../evil.shp", b"malicious")
    resp_evil = client.post(
        "/api/v1/datasets",
        headers=data_hdr,
        data={"name": "آرشیو مخرب"},
        files={"file": ("evil.zip", evil_zip.getvalue(), "application/zip")},
    )
    assert resp_evil.status_code == 400
    assert resp_evil.json()["code"] == "UNSAFE_ZIP_PATH"
