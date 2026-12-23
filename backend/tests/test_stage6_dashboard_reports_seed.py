import io

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy.orm import Session

from app.db.seed import seed_database
from tests.conftest import auth_headers
from tests.fixtures.demo_seed import seed_demo_fixtures_for_tests


def test_operational_seed_creates_zero_demo_data(client: TestClient, db_session: Session) -> None:
    """Verifies operational seed_database NEVER injects demo projects, datasets, or anomalies."""
    seed_database(db_session)
    viewer_hdr = auth_headers(client, "supervisor", "Viewer@Zagros1405")

    dash = client.get("/api/v1/dashboard/summary", headers=viewer_hdr).json()
    assert dash["projects_count"] == 0
    assert dash["areas_count"] == 0
    assert dash["datasets_count"] == 0
    assert dash["anomalies_count"] == 0
    assert dash["field_visits_count"] == 0
    assert dash["has_demo_data"] is False


def test_at10_dashboard_reports_exports_and_strict_demo_exclusion(client: TestClient, db_session: Session) -> None:
    seed_demo_fixtures_for_tests(db_session)
    seed_demo_fixtures_for_tests(db_session)  # idempotent no-op

    viewer_hdr = auth_headers(client, "supervisor", "Viewer@Zagros1405")
    expert_hdr = auth_headers(client, "expert", "Expert@Zagros1405")
    admin_hdr = auth_headers(client, "admin_test", "AdminPass123!")

    # 1. Operational endpoints exclude demo records by default (is_demo never leaks into operational views)
    dash_default = client.get("/api/v1/dashboard/summary", headers=viewer_hdr).json()
    assert dash_default["projects_count"] == 0
    assert dash_default["anomalies_count"] == 0
    assert dash_default["has_demo_data"] is False

    # 2. Now create a real operational project, area, dataset, analysis, and field visit via API
    proj = client.post(
        "/api/v1/projects",
        headers=expert_hdr,
        json={"name": "پروژه پایش جنگل ایلام", "region_name": "ایلام", "is_demo": False},
    ).json()
    area = client.post(
        f"/api/v1/projects/{proj['id']}/areas",
        headers=expert_hdr,
        json={
            "name": "محدوده جنگلی ایلام",
            "is_demo": False,
            "geom": {
                "type": "Polygon",
                "coordinates": [[[46.32, 33.66], [46.38, 33.66], [46.38, 33.70], [46.32, 33.70], [46.32, 33.66]]],
            },
        },
    ).json()

    csv_content = (
        "zone_id,title,lon,lat,date,nir,swir,cloud_cover\n"
        "ILM-01,پهنه بلوط ۱,46.35,33.68,2024-08-01,0.48,0.18,4.0\n"
        "ILM-01,پهنه بلوط ۱,46.35,33.68,2025-08-01,0.28,0.29,6.0\n"
    )
    ds = client.post(
        "/api/v1/datasets",
        headers=expert_hdr,
        data={"name": "مشاهدات طیفی ایلام", "project_id": str(proj["id"]), "area_id": str(area["id"])},
        files={"file": ("ilm.csv", csv_content.encode("utf-8"), "text/csv")},
    ).json()

    client.post(
        "/api/v1/analyses",
        headers=expert_hdr,
        json={
            "project_id": proj["id"],
            "area_id": area["id"],
            "input_dataset_ids": [ds["id"]],
            "metric": "NDMI",
            "baseline_period": "2024",
            "comparison_period": "2025",
            "change_threshold": -0.10,
        },
    )

    anoms = client.get("/api/v1/anomalies", headers=viewer_hdr).json()
    assert anoms["total"] == 1  # only the 1 real anomaly, zero demo anomalies!
    anom_id = anoms["items"][0]["id"]

    client.post(
        f"/api/v1/anomalies/{anom_id}/visits",
        headers=expert_hdr,
        json={
            "visit_date": "2025-09-10",
            "observer_name": "کارشناس پایش جنگل",
            "result": "drought_stress_observed",
            "canopy_condition": "moderate_dieback",
            "severity": "moderate",
            "notes": "مشاهده تنش خشکی در بازدید میدانی",
        },
    )

    # 3. Dashboard summary reflects strictly real DB counts
    dash_resp = client.get("/api/v1/dashboard/summary", headers=viewer_hdr)
    assert dash_resp.status_code == 200
    dash = dash_resp.json()
    assert dash["projects_count"] == 1
    assert dash["areas_count"] == 1
    assert dash["datasets_count"] == 1
    assert dash["anomalies_count"] == 1
    assert dash["field_visits_count"] == 1
    assert dash["has_demo_data"] is False

    # 4. Reports overview & exports contain strictly real records
    rep_resp = client.get("/api/v1/reports/summary", headers=viewer_hdr)
    assert rep_resp.status_code == 200
    rep = rep_resp.json()
    assert "پشتیبان تصمیم" in rep["disclaimer"]
    assert len(rep["project_summary"]) == 1
    assert len(rep["anomalies_report"]) == 1
    first_row = rep["anomalies_report"][0]
    assert first_row["baseline_period"] == "2024"
    assert first_row["comparison_period"] == "2025"
    assert first_row["data_mode"] == "عملیاتی"

    xl_resp = client.post(
        "/api/v1/reports/exports",
        headers=viewer_hdr,
        json={"report_type": "anomalies", "export_format": "xlsx"},
    )
    assert xl_resp.status_code == 200
    wb = load_workbook(io.BytesIO(xl_resp.content))
    assert wb.active.max_row >= 5

    csv_resp = client.post(
        "/api/v1/reports/exports",
        headers=viewer_hdr,
        json={"report_type": "field_visits", "export_format": "csv"},
    )
    assert csv_resp.status_code == 200
    csv_text = csv_resp.content.decode("utf-8-sig")
    assert "کارشناس پایش جنگل" in csv_text

    gj_resp = client.post(
        "/api/v1/reports/exports",
        headers=viewer_hdr,
        json={"report_type": "anomalies", "export_format": "geojson"},
    )
    assert gj_resp.status_code == 200
    assert len(gj_resp.json()["features"]) == 1

    logs_resp = client.get("/api/v1/audit-logs?action=REPORT_EXPORTED", headers=admin_hdr)
    assert logs_resp.status_code == 200
    assert len(logs_resp.json()) >= 3
