from __future__ import annotations

from sqlalchemy import select

from app.models import ConfigChangeLog, SalesStageSla
from tests.helpers import (
    ORG_ID,
    OTHER_ORG_ID,
    SITE_A,
    SITE_B,
    configure_sla,
    make_user,
    sla_payload,
)

URL = "/api/sales/stage-sla"
CHANGES_URL = "/api/sales/stage-sla/changes"


def _headers(user) -> dict[str, str]:
    return {"X-User-Id": str(user.id)}


def test_ac4_consultant_put_is_forbidden(client, db):
    manager = make_user(db, "site_manager", SITE_A, "赵会所负责人")
    consultant = make_user(db, "consultant", SITE_A, "钱顾问")
    db.commit()
    response = client.put(URL, json=sla_payload(SITE_A), headers=_headers(consultant))
    assert response.status_code == 403
    assert "site manager" in response.json()["detail"]
    assert db.scalars(select(SalesStageSla)).all() == []
    assert db.scalars(select(ConfigChangeLog)).all() == []
    allowed = client.put(URL, json=sla_payload(SITE_A), headers=_headers(manager))
    assert allowed.status_code == 200
    assert len(allowed.json()["items"]) == 5


def test_consultant_can_read_defaults(client, db):
    consultant = make_user(db, "consultant", SITE_A, "钱顾问")
    db.commit()
    response = client.get(URL, params={"site_id": str(SITE_A)}, headers=_headers(consultant))
    assert response.status_code == 200
    body = response.json()
    assert body["site_id"] == str(SITE_A)
    items = {item["stage"]: item for item in body["items"]}
    assert list(items) == ["new", "contacted", "visit_scheduled", "quoting", "contracting"]
    assert items["new"]["limit_hours"] == 24
    assert items["contacted"]["limit_hours"] == 168
    assert items["visit_scheduled"]["limit_hours"] == 336
    assert items["quoting"]["limit_hours"] == 336
    assert items["contracting"]["limit_hours"] == 336
    assert all(item["remind_owner_at_pct"] == 80 for item in items.values())
    assert all(item["source"] == "default" for item in items.values())


def test_manager_put_replaces_group_and_writes_audit(client, db):
    manager = make_user(db, "site_manager", SITE_A, "赵会所负责人")
    db.commit()
    payload = sla_payload(SITE_A, {"new": {"limit_hours": 36, "remind_owner_at_pct": 70}})
    response = client.put(URL, json=payload, headers=_headers(manager))
    assert response.status_code == 200
    body = response.json()
    assert body["change_log_id"] is not None
    items = {item["stage"]: item for item in body["items"]}
    assert items["new"]["limit_hours"] == 36
    assert items["new"]["remind_owner_at_pct"] == 70
    assert items["new"]["source"] == "configured"
    rows = db.scalars(select(SalesStageSla)).all()
    assert len(rows) == 5
    changes = db.scalars(select(ConfigChangeLog)).all()
    assert len(changes) == 1
    assert changes[0].entity == "sales_stage_sla"
    assert changes[0].change_type == "replace"
    assert changes[0].before_json == []
    assert len(changes[0].after_json) == 5
    assert changes[0].created_by == manager.id


def test_second_put_soft_deletes_previous_rows_and_keeps_history(client, db):
    manager = make_user(db, "site_manager", SITE_A, "赵会所负责人")
    db.commit()
    client.put(URL, json=sla_payload(SITE_A, {"new": {"limit_hours": 48}}), headers=_headers(manager))
    second = client.put(URL, json=sla_payload(SITE_A, {"new": {"limit_hours": 72}}), headers=_headers(manager))
    assert second.status_code == 200
    all_rows = db.scalars(select(SalesStageSla)).all()
    active_rows = [row for row in all_rows if row.deleted_at is None]
    assert len(all_rows) == 10
    assert len(active_rows) == 5
    assert all(row.limit_hours == 72 for row in active_rows if row.stage == "new")
    changes = db.scalars(select(ConfigChangeLog).order_by(ConfigChangeLog.created_at)).all()
    assert len(changes) == 2
    assert changes[1].before_json[0]["limit_hours"] == 48
    assert changes[1].after_json[0]["limit_hours"] == 72


def test_put_requires_every_stage(client, db):
    manager = make_user(db, "site_manager", SITE_A, "赵会所负责人")
    db.commit()
    payload = sla_payload(SITE_A)
    payload["items"] = payload["items"][:4]
    assert client.put(URL, json=payload, headers=_headers(manager)).status_code == 422
    payload = sla_payload(SITE_A)
    payload["items"][1]["stage"] = "new"
    assert client.put(URL, json=payload, headers=_headers(manager)).status_code == 422


def test_put_rejects_out_of_range_values(client, db):
    manager = make_user(db, "site_manager", SITE_A, "赵会所负责人")
    db.commit()
    assert client.put(
        URL, json=sla_payload(SITE_A, {"new": {"remind_owner_at_pct": 101}}), headers=_headers(manager)
    ).status_code == 422
    assert client.put(
        URL, json=sla_payload(SITE_A, {"new": {"limit_hours": 0}}), headers=_headers(manager)
    ).status_code == 422


def test_manager_of_another_site_is_forbidden(client, db):
    manager_b = make_user(db, "site_manager", SITE_B, "孙分会所负责人")
    db.commit()
    response = client.put(URL, json=sla_payload(SITE_A), headers=_headers(manager_b))
    assert response.status_code == 403


def test_put_without_identity_header_is_rejected(client, db):
    db.commit()
    response = client.put(URL, json=sla_payload(SITE_A))
    assert response.status_code == 401


def test_put_rejects_site_of_another_organization(client, db):
    manager = make_user(db, "site_manager", SITE_A, "赵会所负责人")
    configure_sla(db, SITE_A, org_id=OTHER_ORG_ID)
    db.commit()
    response = client.put(URL, json=sla_payload(SITE_A), headers=_headers(manager))
    assert response.status_code == 403
    assert "organization" in response.json()["detail"]


def test_org_admin_can_put_any_site(client, db):
    admin = make_user(db, "org_admin", SITE_B, "周集团管理员", org_id=ORG_ID)
    db.commit()
    response = client.put(URL, json=sla_payload(SITE_A), headers=_headers(admin))
    assert response.status_code == 200


def test_changes_endpoint_lists_audit_rows(client, db):
    manager = make_user(db, "site_manager", SITE_A, "赵会所负责人")
    db.commit()
    client.put(URL, json=sla_payload(SITE_A), headers=_headers(manager))
    response = client.get(CHANGES_URL, params={"site_id": str(SITE_A)}, headers=_headers(manager))
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["after"][0]["stage"] == "new"
    assert body[0]["created_by"] == str(manager.id)

