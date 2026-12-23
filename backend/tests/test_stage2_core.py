from fastapi.testclient import TestClient
from sqlalchemy import insert, select
from sqlalchemy.dialects import postgresql

from app.models.entities import Area
from tests.conftest import auth_headers


def test_at01_authentication_and_inactive_user(client: TestClient) -> None:
    # 1. Valid active user login
    resp = client.post("/api/v1/auth/login", json={"username": "admin_test", "password": "AdminPass123!"})
    assert resp.status_code == 200
    body = resp.json()
    assert "access_token" in body
    assert body["user"]["username"] == "admin_test"
    assert body["user"]["role"] == "admin"

    # 2. Wrong password rejected
    bad_resp = client.post("/api/v1/auth/login", json={"username": "admin_test", "password": "WrongPassword!"})
    assert bad_resp.status_code == 401

    # 3. Inactive user rejected
    dis_resp = client.post("/api/v1/auth/login", json={"username": "disabled_test", "password": "Disabled123!"})
    assert dis_resp.status_code == 403

    # 4. Authenticated /users/me works
    me_resp = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["full_name"] == "مدیر سامانه تست"


def test_at02_role_permissions_enforced_in_backend(client: TestClient) -> None:
    admin_hdr = auth_headers(client, "admin_test", "AdminPass123!")
    expert_hdr = auth_headers(client, "expert_test", "ExpertPass123!")
    viewer_hdr = auth_headers(client, "viewer_test", "ViewerPass123!")

    # Viewer & Expert cannot list or create users
    assert client.get("/api/v1/users", headers=viewer_hdr).status_code == 403
    assert client.get("/api/v1/users", headers=expert_hdr).status_code == 403
    assert client.get("/api/v1/audit-logs", headers=expert_hdr).status_code == 403

    # Admin can create user and view audit logs
    create_u = client.post(
        "/api/v1/users",
        headers=admin_hdr,
        json={
            "username": "new_forest_expert",
            "full_name": "دکتر رضایی",
            "password": "StrongPassword123",
            "role": "expert",
            "is_active": True,
        },
    )
    assert create_u.status_code == 201
    new_uid = create_u.json()["id"]

    # Deactivating user immediately revokes their token access
    new_hdr = auth_headers(client, "new_forest_expert", "StrongPassword123")
    deact = client.patch(f"/api/v1/users/{new_uid}", headers=admin_hdr, json={"is_active": False})
    assert deact.status_code == 200
    assert client.get("/api/v1/users/me", headers=new_hdr).status_code == 403

    # Viewer cannot create a project, but Expert can
    proj_payload = {"name": "پایلوت بلوط ایلام", "region_name": "ایلام - دالاب", "description": "تست"}
    assert client.post("/api/v1/projects", headers=viewer_hdr, json=proj_payload).status_code == 403
    created_proj = client.post("/api/v1/projects", headers=expert_hdr, json=proj_payload)
    assert created_proj.status_code == 201


def test_project_and_area_crud_and_spatial_validation(client: TestClient) -> None:
    expert_hdr = auth_headers(client, "expert_test", "ExpertPass123!")

    proj_resp = client.post(
        "/api/v1/projects",
        headers=expert_hdr,
        json={
            "name": "پروژه پایش زوال بلوط دالاب",
            "code": "PRJ-DALAB-01",
            "region_name": "زاگرس میانی - ایلام",
            "description": "محدوده پایلوت پایش تغییرات پوشش تاج بلوط ایرانی",
        },
    )
    assert proj_resp.status_code == 201
    proj_id = proj_resp.json()["id"]

    # Valid WGS84 polygon in Ilam Zagros oak forest (~46.35E, 33.68N)
    valid_poly = {
        "type": "Polygon",
        "coordinates": [
            [
                [46.3400, 33.6700],
                [46.3800, 33.6700],
                [46.3800, 33.7000],
                [46.3400, 33.7000],
                [46.3400, 33.6700],
            ]
        ],
    }
    area_resp = client.post(
        f"/api/v1/projects/{proj_id}/areas",
        headers=expert_hdr,
        json={
            "name": "زون ۱ - جنگل دالاب شمالی",
            "description": "تیپ غالب بلوط ایرانی",
            "geom": valid_poly,
            "crs": "EPSG:4326",
        },
    )
    assert area_resp.status_code == 201, area_resp.text
    area_data = area_resp.json()
    assert area_data["crs"] == "EPSG:4326"
    assert area_data["area_ha"] > 1000.0
    assert area_data["bbox_json"] == [46.34, 33.67, 46.38, 33.7]

    # Self-intersecting (bowtie) polygon must be rejected
    invalid_bowtie = {
        "type": "Polygon",
        "coordinates": [
            [
                [46.34, 33.67],
                [46.38, 33.70],
                [46.38, 33.67],
                [46.34, 33.70],
                [46.34, 33.67],
            ]
        ],
    }
    bad_area = client.post(
        f"/api/v1/projects/{proj_id}/areas",
        headers=expert_hdr,
        json={"name": "هندسه معیوب", "geom": invalid_bowtie, "crs": "EPSG:4326"},
    )
    assert bad_area.status_code == 400

    # Verify native PostGIS SQL compilation uses ST_SetSRID(ST_GeomFromGeoJSON(...), 4326) and ST_AsGeoJSON(...)
    pg_dialect = postgresql.dialect()
    ins_sql = str(insert(Area).values(project_id=1, name="x", geom=valid_poly).compile(dialect=pg_dialect))
    sel_sql = str(select(Area.geom).compile(dialect=pg_dialect))
    assert "ST_SetSRID(ST_GeomFromGeoJSON" in ins_sql
    assert "ST_AsGeoJSON" in sel_sql
