from fastapi import FastAPI
from fastapi.testclient import TestClient


def test_login_and_rbac_admin_routes(temp_db):
    from app.routers.auth import router as auth_router
    from app.routers.admin import router as admin_router

    app = FastAPI()
    app.include_router(auth_router)
    app.include_router(admin_router)
    client = TestClient(app)

    # Inspector logs in
    r = client.post("/api/auth/login", json={"email": "inspector@complilens.local", "password": "inspector123"})
    assert r.status_code == 200
    insp_token = r.json()["access_token"]

    # /me returns inspector role
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {insp_token}"})
    assert me.status_code == 200
    assert me.json()["role"] == "inspector"

    # Inspector blocked from admin routes
    r_forbidden = client.get("/api/admin/users", headers={"Authorization": f"Bearer {insp_token}"})
    assert r_forbidden.status_code == 403

    # Admin logs in, creates a user, updates rule weight + global threshold
    r_adm = client.post("/api/auth/login", json={"email": "admin@complilens.local", "password": "admin123"})
    assert r_adm.status_code == 200
    adm_token = r_adm.json()["access_token"]
    headers = {"Authorization": f"Bearer {adm_token}"}

    created = client.post(
        "/api/admin/users",
        json={
            "name": "Ravi Officer",
            "email": "ravi@complilens.local",
            "password": "pass1234",
            "role": "inspector",
            "badge_id": "LMO-22",
        },
        headers=headers,
    )
    assert created.status_code == 201
    assert created.json()["email"] == "ravi@complilens.local"

    upd_rule = client.patch("/api/admin/rules/R-04", json={"weight_critical": 20}, headers=headers)
    assert upd_rule.status_code == 200
    assert upd_rule.json()["weight_critical"] == 20

    upd = client.patch("/api/admin/settings", json={"min_blur_variance": 95.0}, headers=headers)
    assert upd.status_code == 200
    assert upd.json()["min_blur_variance"] == 95.0
