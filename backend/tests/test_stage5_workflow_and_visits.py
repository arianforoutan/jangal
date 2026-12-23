from fastapi.testclient import TestClient

from tests.conftest import auth_headers


def test_at08_at09_expert_workflow_and_field_visit_lifecycle(client: TestClient) -> None:
    expert_hdr = auth_headers(client, "expert_test", "ExpertPass123!")
    viewer_hdr = auth_headers(client, "viewer_test", "ViewerPass123!")

    # Setup project, area, dataset, and analysis run to generate real anomalies
    proj = client.post(
        "/api/v1/projects",
        headers=expert_hdr,
        json={"name": "پایلوت گردش کار کارشناسی", "region_name": "چهارمحال و بختیاری - لردگان"},
    ).json()
    area = client.post(
        f"/api/v1/projects/{proj['id']}/areas",
        headers=expert_hdr,
        json={
            "name": "پهنه جنگلی لردگان",
            "geom": {
                "type": "Polygon",
                "coordinates": [[[50.80, 31.50], [50.90, 31.50], [50.90, 31.60], [50.80, 31.60], [50.80, 31.50]]],
            },
            "crs": "EPSG:4326",
        },
    ).json()

    csv_content = (
        "zone_id,title,lon,lat,date,nir,swir,cloud_cover\n"
        "LRD-01,توده بلوط تنگه ۱,50.84,31.54,2024-08-01,0.48,0.18,5.0\n"
        "LRD-01,توده بلوط تنگه ۱,50.84,31.54,2025-08-01,0.31,0.29,8.0\n"
    )
    ds = client.post(
        "/api/v1/datasets",
        headers=expert_hdr,
        data={"name": "سری زمانی NDMI لردگان", "project_id": str(proj["id"]), "area_id": str(area["id"])},
        files={"file": ("lrd.csv", csv_content.encode("utf-8"), "text/csv")},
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

    # 1. List anomalies with pagination & search
    list_resp = client.get("/api/v1/anomalies?search=تنگه", headers=expert_hdr)
    assert list_resp.status_code == 200
    paged = list_resp.json()
    assert paged["total"] == 1
    anom_id = paged["items"][0]["id"]
    orig_alg_signal = paged["items"][0]["algorithm_signal"]
    orig_change_val = paged["items"][0]["change_value"]
    assert paged["items"][0]["status"] == "new"

    # Viewer cannot submit review action
    assert (
        client.post(
            f"/api/v1/anomalies/{anom_id}/reviews",
            headers=viewer_hdr,
            json={"action": "start_review", "comment": "تلاش غیرمجاز"},
        ).status_code
        == 403
    )

    # Invalid transition (cannot close directly from 'new')
    assert (
        client.post(
            f"/api/v1/anomalies/{anom_id}/reviews",
            headers=expert_hdr,
            json={"action": "close", "comment": "بستن مستقیم غیرمجاز"},
        ).status_code
        == 400
    )

    # 2. Expert starts review -> under_review
    r1 = client.post(
        f"/api/v1/anomalies/{anom_id}/reviews",
        headers=expert_hdr,
        json={
            "action": "start_review",
            "comment": "بررسی اولیه سری زمانی آغاز شد.",
            "internal_notes": "نزدیک جاده دسترسی جنگلبانی",
        },
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "under_review"

    # 3. Refer to field visit -> needs_field_visit
    r2 = client.post(
        f"/api/v1/anomalies/{anom_id}/reviews",
        headers=expert_hdr,
        json={"action": "refer_field_visit", "comment": "ارجاع به اکیپ پایش میدانی جهت بررسی تاج‌پوشش"},
    )
    assert r2.status_code == 200
    assert r2.json()["status"] == "needs_field_visit"

    # 4. Record Field Visit (AT-09) -> transitions to field_visit_completed & keeps algorithm values untouched!
    visit_resp = client.post(
        f"/api/v1/anomalies/{anom_id}/visits",
        headers=expert_hdr,
        json={
            "visit_date": "2025-09-12",
            "observer_name": "مهندس کاظمی",
            "result": "drought_stress_observed",
            "canopy_condition": "moderate_dieback",
            "severity": "moderate",
            "notes": "خشکیدگی سرشاخه‌ها در حدود ۳۰ درصد پایه‌های بلوط مشاهده شد؛ آثار آفت چوب‌خوار دیده نشد.",
            "geom": {"type": "Point", "coordinates": [50.8402, 31.5401]},
            "crs": "EPSG:4326",
        },
    )
    assert visit_resp.status_code == 201, visit_resp.text
    visit_id = visit_resp.json()["id"]

    # 5. Upload photo attachment to field visit & verify download
    fake_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    att_resp = client.post(
        f"/api/v1/visits/{visit_id}/attachments",
        headers=expert_hdr,
        data={"caption": "تصویر تاج درخت شماره ۴"},
        files={"file": ("canopy_photo.png", fake_png, "image/png")},
    )
    assert att_resp.status_code == 201, att_resp.text
    file_id = att_resp.json()["file_id"]

    dl_resp = client.get(f"/api/v1/files/{file_id}/download", headers=viewer_hdr)
    assert dl_resp.status_code == 200
    assert dl_resp.content == fake_png

    # 6. Approve and Close workflow, verifying full history persistence (AT-08)
    r3 = client.post(
        f"/api/v1/anomalies/{anom_id}/reviews",
        headers=expert_hdr,
        json={"action": "approve", "comment": "تأیید تنش خشکی بر اساس گزارش بازدید میدانی"},
    )
    assert r3.status_code == 200
    assert r3.json()["status"] == "approved"

    r4 = client.post(
        f"/api/v1/anomalies/{anom_id}/reviews",
        headers=expert_hdr,
        json={"action": "close", "comment": "ثبت در گزارش فصلی پایش و اختتام پرونده"},
    )
    assert r4.status_code == 200
    final_detail = r4.json()
    assert final_detail["status"] == "closed"
    # Algorithmic signal & change_value remain strictly separate from expert status & visit result
    assert final_detail["algorithm_signal"] == orig_alg_signal
    assert final_detail["change_value"] == orig_change_val
    assert len(final_detail["review_events"]) == 5
    assert len(final_detail["field_visits"]) == 1
    assert len(final_detail["field_visits"][0]["attachments"]) == 1
