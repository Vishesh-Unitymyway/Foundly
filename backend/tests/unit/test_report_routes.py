import os

from fastapi.testclient import TestClient

from app.api.v1.container import (
    get_audit_repository,
    get_candidate_service,
    get_claim_repository,
    get_handover_service,
    get_match_notification_service,
    get_match_repository,
    get_notification_repository,
    get_organization_application_repository,
    get_organization_repository,
    get_report_repository,
    get_report_service,
    get_upload_repository,
    get_upload_service,
    get_venue_repository,
)
from app.core.config import get_settings
from app.domain.entities.venue import Venue
from app.main import app

HEADERS = {
    "X-Demo-User-Id": "demo-member",
    "X-Demo-User-Email": "member@example.com",
}


def setup_function() -> None:
    os.environ["MOCK_AUTH_ENABLED"] = "true"
    os.environ["ENVIRONMENT"] = "local"
    get_settings.cache_clear()
    get_report_repository.cache_clear()
    get_upload_repository.cache_clear()
    get_report_service.cache_clear()
    get_upload_service.cache_clear()
    get_match_repository.cache_clear()
    get_candidate_service.cache_clear()
    get_claim_repository.cache_clear()
    get_audit_repository.cache_clear()
    get_handover_service.cache_clear()
    get_venue_repository.cache_clear()
    get_organization_repository.cache_clear()
    get_organization_application_repository.cache_clear()
    get_notification_repository.cache_clear()
    get_match_notification_service.cache_clear()


def create_lost_report(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/reports",
        headers={**HEADERS, "Idempotency-Key": "lost-report-test"},
        json={
            "venue_id": "campus-main",
            "organization_id": "demo-parul-university",
            "report_type": "LOST",
            "item_name": "Black backpack",
            "public_description": "A black backpack with a red keychain",
            "category": "backpack",
            "approximate_colour": "black",
            "distinctive_features": ["red keychain"],
            "private_attributes": {"serial_number": "PRIVATE-SERIAL"},
        },
    )
    assert response.status_code == 201
    return response.json()


def test_create_and_list_lost_report() -> None:
    client = TestClient(app)
    created = create_lost_report(client)
    listed = client.get("/api/v1/reports/mine?limit=10&offset=0", headers=HEADERS)

    assert created["status"] == "ACTIVE"
    assert "serial_number" not in created
    assert "private_attributes" not in created
    assert listed.status_code == 200
    assert listed.json()["items"][0]["report_id"] == created["report_id"]


def test_active_organizations_are_publicly_discoverable() -> None:
    response = TestClient(app).get("/api/v1/venues")

    assert response.status_code == 200
    assert response.json()["items"][0]["venue_id"] == "campus-main"
    assert response.json()["items"][0]["name"] == "Main Campus"


def test_report_organization_directory_contains_only_verified_organizations() -> None:
    response = TestClient(app).get("/api/v1/organizations")

    assert response.status_code == 200
    organizations = response.json()["items"]
    assert [item["organization_id"] for item in organizations] == ["demo-parul-university"]
    assert organizations[0]["name"] == "Parul University — DEMO"
    assert organizations[0]["venues"][0]["venue_id"] == "campus-main"


def test_report_rejects_an_organization_not_in_the_active_directory() -> None:
    response = TestClient(app).post(
        "/api/v1/reports",
        headers=HEADERS,
        json={
            "organization_id": "unknown-org",
            "venue_id": "unregistered-venue",
            "report_type": "LOST",
            "item_name": "Green laptop bag",
            "public_description": "A black backpack with a red keychain",
            "category": "backpack",
        },
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ORGANIZATION_NOT_FOUND"


def test_report_rejects_venue_from_a_different_organization() -> None:
    get_venue_repository().save(
        Venue(venue_id="unrelated-venue", name="Unrelated", organization_id="org-other")
    )
    response = TestClient(app).post(
        "/api/v1/reports",
        headers=HEADERS,
        json={
            "organization_id": "demo-parul-university",
            "venue_id": "unrelated-venue",
            "report_type": "LOST",
            "item_name": "Black wallet",
            "public_description": "A black leather wallet with a silver zipper",
            "category": "wallet",
        },
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ORGANIZATION_NOT_FOUND"


def test_organization_dashboard_lists_only_assigned_organization_reports() -> None:
    client = TestClient(app)
    own_report = create_lost_report(client)
    get_venue_repository().save(
        Venue(
            venue_id="other-org",
            name="Other Organization",
            organization_id="demo-parul-university",
        )
    )
    other_report = client.post(
        "/api/v1/reports",
        headers={**HEADERS, "Idempotency-Key": "other-org-report"},
        json={
            "organization_id": "demo-parul-university",
            "venue_id": "other-org",
            "report_type": "FOUND",
            "item_name": "Blue bottle",
            "public_description": "A blue water bottle with a silver cap",
            "category": "bottle",
            "private_attributes": {"hidden_mark": "PRIVATE-OTHER"},
        },
    )
    assert other_report.status_code == 201

    response = client.get(
        "/api/v1/admin/reports?venue_id=other-org",
        headers={**HEADERS, "X-Demo-User-Role": "ORGANIZATION_ADMIN"},
    )

    assert response.status_code == 200
    assert [report["report_id"] for report in response.json()] == [own_report["report_id"]]
    assert "private_attributes" not in response.json()[0]
    assert "PRIVATE-OTHER" not in response.text


def test_member_cannot_list_organization_dashboard_reports() -> None:
    response = TestClient(app).get("/api/v1/admin/reports", headers=HEADERS)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ADMIN_ACCESS_REQUIRED"


def test_member_cannot_fetch_another_users_report_by_changing_its_id() -> None:
    client = TestClient(app)
    report = create_lost_report(client)
    response = client.get(
        f"/api/v1/reports/{report['report_id']}",
        headers={
            "X-Demo-User-Id": "different-user",
            "X-Demo-User-Email": "different@example.com",
        },
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "REPORT_ACCESS_DENIED"


def test_report_requires_authenticated_demo_session() -> None:
    client = TestClient(app)
    response = client.post(
        "/api/v1/reports",
        json={
            "organization_id": "demo-parul-university",
            "venue_id": "campus-main",
            "report_type": "LOST",
            "item_name": "Black backpack",
            "public_description": "A black backpack with a red keychain",
            "category": "backpack",
        },
    )
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"


def test_report_rejects_whitespace_only_description() -> None:
    client = TestClient(app)
    response = client.post(
        "/api/v1/reports",
        headers=HEADERS,
        json={
            "venue_id": "campus-main",
            "organization_id": "demo-parul-university",
            "report_type": "LOST",
            "item_name": "Backpack",
            "public_description": "          ",
            "category": "backpack",
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][-1] == "public_description"


def test_current_user_profile_is_returned_from_authenticated_identity() -> None:
    client = TestClient(app)
    response = client.get("/api/v1/users/me", headers=HEADERS)

    assert response.status_code == 200
    assert response.json()["user_id"] == "demo-member"
    assert response.json()["application_role"] == "MEMBER"
    assert response.json()["authorised_venue_ids"] == []


def test_admin_cannot_read_audit_events_for_another_venue() -> None:
    from datetime import UTC, datetime

    from app.domain.entities.report import NormalisedAttributes, Report
    from app.domain.enums import FoundReportStatus, ReportType

    report = Report(
        report_id="other-venue-report",
        venue_id="campus-west",
        report_type=ReportType.FOUND,
        public_description="A blue backpack found near the library",
        normalised_attributes=NormalisedAttributes(
            category="backpack",
            canonical_description_en="A blue backpack found near the library",
        ),
        private_attributes={},
        created_by="other-member",
        status=FoundReportStatus.REPORTED,
        created_at=datetime.now(UTC),
    )
    get_report_repository().create(report)
    response = TestClient(app).get(
        "/api/v1/admin/audit/other-venue-report",
        headers={**HEADERS, "X-Demo-User-Role": "VENUE_ADMIN"},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ADMIN_ACCESS_REQUIRED"


def test_production_report_route_rejects_missing_jwt(monkeypatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("MOCK_AUTH_ENABLED", "false")
    get_settings.cache_clear()
    client = TestClient(app)
    response = client.post(
        "/api/v1/reports",
        json={
            "venue_id": "campus-main",
            "report_type": "LOST",
            "public_description": "A black backpack with a red keychain",
            "category": "backpack",
        },
    )
    assert response.status_code == 401


def test_cancel_report_changes_status() -> None:
    client = TestClient(app)
    created = create_lost_report(client)
    response = client.post(
        f"/api/v1/reports/{created['report_id']}/cancel",
        headers=HEADERS,
    )
    assert response.status_code == 200
    assert response.json()["status"] == "CANCELLED"


def test_local_upload_accepts_png_then_allows_report_reference() -> None:
    client = TestClient(app)
    presigned = client.post(
        "/api/v1/uploads/presign",
        headers=HEADERS,
        json={
            "filename": "backpack.png",
            "mime_type": "image/png",
            "size_bytes": 8,
        },
    )
    assert presigned.status_code == 200
    object_key = presigned.json()["object_key"]

    png = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x00"
    uploaded = client.put(
        f"/api/v1/uploads/local/{object_key}",
        headers={**HEADERS, "Content-Type": "image/png"},
        content=png,
    )
    assert uploaded.status_code == 200

    response = client.post(
        "/api/v1/reports",
        headers={**HEADERS, "Idempotency-Key": "image-report-test"},
        json={
            "organization_id": "demo-parul-university",
            "venue_id": "campus-main",
            "report_type": "FOUND",
            "item_name": "Blue backpack",
            "public_description": "A blue backpack found near the library",
            "category": "backpack",
            "image_object_keys": [object_key],
        },
    )
    assert response.status_code == 201
    assert response.json()["image_object_keys"] == [object_key]


def test_claim_rejects_evidence_uploaded_by_another_user() -> None:
    client = TestClient(app)
    found = client.post(
        "/api/v1/reports",
        headers=HEADERS,
        json={
            "organization_id": "demo-parul-university",
            "venue_id": "campus-main",
            "report_type": "FOUND",
            "item_name": "Blue backpack",
            "public_description": "A blue backpack found near the library",
            "category": "backpack",
        },
    ).json()
    presigned = client.post(
        "/api/v1/uploads/presign",
        headers=HEADERS,
        json={
            "filename": "evidence.png",
            "mime_type": "image/png",
            "size_bytes": 12,
        },
    ).json()
    client.put(
        f"/api/v1/uploads/local/{presigned['object_key']}",
        headers={**HEADERS, "Content-Type": "image/png"},
        content=b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\x00",
    )

    response = client.post(
        f"/api/v1/found-reports/{found['report_id']}/claims",
        headers={
            "X-Demo-User-Id": "other-member",
            "X-Demo-User-Email": "other@example.com",
        },
        json={
            "lost_report_id": "lost-report-not-used",
            "supporting_evidence_keys": [presigned["object_key"]],
        },
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "UPLOAD_OWNER_MISMATCH"


def test_matches_are_generated_between_lost_and_found_reports() -> None:
    client = TestClient(app)
    lost = create_lost_report(client)
    found = client.post(
        "/api/v1/reports",
        headers={**HEADERS, "Idempotency-Key": "found-match-test"},
        json={
            "organization_id": "demo-parul-university",
            "venue_id": "campus-main",
            "report_type": "FOUND",
            "item_name": "Black backpack",
            "public_description": "Found a black backpack with a red keychain",
            "category": "backpack",
            "approximate_colour": "black",
            "distinctive_features": ["red keychain"],
            "location_zone": "canteen",
        },
    )
    assert found.status_code == 201

    matches = client.get(
        f"/api/v1/reports/{lost['report_id']}/matches",
        headers=HEADERS,
    )
    assert matches.status_code == 200
    assert len(matches.json()) == 1
    assert matches.json()[0]["found_report_id"] == found.json()["report_id"]
    assert matches.json()[0]["matching_method"] == "deterministic_hybrid_fallback"


def test_lost_owner_sees_later_found_match_and_both_users_get_notifications() -> None:
    client = TestClient(app)
    lost_owner = {
        "X-Demo-User-Id": "lost-owner",
        "X-Demo-User-Email": "lost@example.com",
    }
    found_owner = {
        "X-Demo-User-Id": "found-owner",
        "X-Demo-User-Email": "found@example.com",
    }
    lost = client.post(
        "/api/v1/reports",
        headers=lost_owner,
        json={
            "organization_id": "demo-parul-university",
            "venue_id": "campus-main",
            "report_type": "LOST",
            "item_name": "Black backpack",
            "public_description": "Black backpack with a red keychain and silver zipper",
            "category": "backpack",
            "approximate_colour": "black",
            "distinctive_features": ["red keychain", "silver zipper"],
            "private_attributes": {"hidden_item": "a small blue patch inside"},
        },
    )
    found = client.post(
        "/api/v1/reports",
        headers=found_owner,
        json={
            "organization_id": "demo-parul-university",
            "venue_id": "campus-main",
            "report_type": "FOUND",
            "item_name": "Black backpack",
            "public_description": "Found a black backpack with red keychain and silver zipper",
            "category": "backpack",
            "approximate_colour": "black",
            "distinctive_features": ["red keychain", "silver zipper"],
            "location_zone": "campus library",
        },
    )
    assert lost.status_code == found.status_code == 201

    lost_matches = client.get(
        f"/api/v1/reports/{lost.json()['report_id']}/matches",
        headers=lost_owner,
    )
    found_matches = client.get(
        f"/api/v1/reports/{found.json()['report_id']}/matches",
        headers=found_owner,
    )
    lost_notifications = client.get("/api/v1/reports/matches/mine", headers=lost_owner)
    found_notifications = client.get("/api/v1/reports/matches/mine", headers=found_owner)

    assert lost_matches.status_code == found_matches.status_code == 200
    assert lost_matches.json()[0]["counterpart_report"]["report_id"] == found.json()["report_id"]
    assert found_matches.json()[0]["counterpart_report"]["report_id"] == lost.json()["report_id"]
    assert "private_attributes" not in lost_matches.json()[0]["counterpart_report"]
    assert len(lost_notifications.json()) == len(found_notifications.json()) == 1
    assert lost_notifications.json()[0]["report_id"] == lost.json()["report_id"]
    assert found_notifications.json()[0]["report_id"] == found.json()["report_id"]


def test_realistic_lost_to_returned_handover_flow() -> None:
    client = TestClient(app)
    lost_owner = {
        "X-Demo-User-Id": "handover-owner",
        "X-Demo-User-Email": "owner@example.com",
    }
    found_owner = {
        "X-Demo-User-Id": "handover-finder",
        "X-Demo-User-Email": "finder@example.com",
    }
    venue_admin = {
        "X-Demo-User-Id": "venue-admin",
        "X-Demo-User-Email": "admin@example.com",
        "X-Demo-User-Role": "VENUE_ADMIN",
    }
    lost = client.post(
        "/api/v1/reports",
        headers=lost_owner,
        json={
            "organization_id": "demo-parul-university",
            "venue_id": "campus-main",
            "report_type": "LOST",
            "item_name": "Navy laptop sleeve",
            "public_description": "Navy laptop sleeve with two small yellow stickers",
            "category": "laptop",
            "approximate_colour": "navy",
            "distinctive_features": ["two yellow stickers"],
            "private_attributes": {"inside_label": "VJ-042"},
        },
    ).json()
    found = client.post(
        "/api/v1/reports",
        headers=found_owner,
        json={
            "organization_id": "demo-parul-university",
            "venue_id": "campus-main",
            "report_type": "FOUND",
            "item_name": "Navy laptop sleeve",
            "public_description": "Found a navy laptop sleeve with two yellow stickers",
            "category": "laptop",
            "approximate_colour": "navy",
            "distinctive_features": ["two yellow stickers"],
            "location_zone": "campus reception",
        },
    ).json()
    match = client.get(
        f"/api/v1/reports/{lost['report_id']}/matches",
        headers=lost_owner,
    ).json()[0]
    assert match["counterpart_report"]["report_id"] == found["report_id"]
    assert "VJ-042" not in str(match)

    claim = client.post(
        f"/api/v1/found-reports/{found['report_id']}/claims",
        headers=lost_owner,
        json={
            "lost_report_id": lost["report_id"],
            "answers": {"inside_label": "VJ-042"},
        },
    )
    assert claim.status_code == 200
    staff_claims = client.get("/api/v1/admin/claims", headers=venue_admin)
    assert staff_claims.json()[0]["responses_to_private_questions"]["inside_label"] == "VJ-042"

    custody = client.post(
        f"/api/v1/admin/found-reports/{found['report_id']}/confirm-custody",
        headers=venue_admin,
    )
    review = client.post(
        f"/api/v1/admin/claims/{claim.json()['claim_id']}/review",
        headers=venue_admin,
        json={"decision": "UNDER_REVIEW", "reviewer_notes": "Details are being verified."},
    )
    approved = client.post(
        f"/api/v1/admin/claims/{claim.json()['claim_id']}/review",
        headers=venue_admin,
        json={"decision": "APPROVED", "reviewer_notes": "Verified at the venue."},
    )
    session = client.post(
        f"/api/v1/admin/found-reports/{found['report_id']}/handover-sessions",
        headers=venue_admin,
    )
    completed = client.post(
        f"/api/v1/admin/handover-sessions/{session.json()['session_id']}/complete",
        headers=venue_admin,
        json={"code": session.json()["one_time_code"]},
    )
    returned_report = client.get(
        f"/api/v1/reports/{found['report_id']}",
        headers=found_owner,
    )

    assert custody.status_code == 200
    assert review.status_code == approved.status_code == 200
    assert session.status_code == completed.status_code == 200
    assert returned_report.json()["status"] == "RETURNED"
    assert client.get("/api/v1/reports/matches/mine", headers=lost_owner).json() == []
