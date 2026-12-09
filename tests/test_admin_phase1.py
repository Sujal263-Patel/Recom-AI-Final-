"""Test Phase 1: Auto-assignment, Tax Officer creation, and Client Reassignment."""
import pytest
from app.core.security import hash_password
from app.db.models import Client, User
from app.db.session import SessionLocal


def test_admin_create_tax_officer_and_workload(api, new_client_workspace):
    # Ensure admin exists in throwaway test db
    with SessionLocal() as db:
        admin = db.query(User).filter(User.role == "admin").first()
        if not admin:
            admin = User(
                id="usr_admin_phase1",
                name="System Admin",
                email="admin.demo@reconai.local",
                password_hash=hash_password("Demo@123"),
                role="admin",
                email_verified=True,
                status="active",
            )
            db.add(admin)
            db.commit()

    # Log in as admin
    admin_login = api.post(
        "/api/auth/login",
        json={"email": "admin.demo@reconai.local", "password": "Demo@123"},
    )
    assert admin_login.status_code == 200
    token = admin_login.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Create a new Tax Officer
    new_ca_email = "ca.phase1.test@reconai.local"
    res = api.post(
        "/api/admin/tax-officers",
        headers=headers,
        json={
            "name": "CA Anita Sharma",
            "email": new_ca_email,
            "password": "Password@123",
            "phone": "+91 9876543210",
            "firmName": "Sharma & Associates",
            "icaiNumber": "ICAI-998877",
            "city": "Bengaluru",
            "specialization": "GST Advisory",
        },
    )
    assert res.status_code == 201
    officer_data = res.json()["taxOfficer"]
    assert officer_data["email"] == new_ca_email
    assert officer_data["icaiNumber"] == "ICAI-998877"
    new_ca_id = officer_data["id"]

    # 2. Check Tax Officers Workload API
    workload_res = api.get("/api/admin/tax-officers/workload", headers=headers)
    assert workload_res.status_code == 200
    workload = workload_res.json()["taxOfficers"]
    found = next((item for item in workload if item["id"] == new_ca_id), None)
    assert found is not None
    assert found["name"] == "CA Anita Sharma"
    assert found["clientCount"] == 0
    assert found["workloadStatus"] == "Available"

    # 3. Create a client and test Reassign Client
    ws = new_client_workspace("Phase1Client")
    reassign_res = api.put(
        f"/api/admin/clients/{ws.client_id}/reassign",
        headers=headers,
        json={"newCaId": new_ca_id, "reason": "Portfolio rebalancing for Bengaluru division."},
    )
    assert reassign_res.status_code == 200
    assert reassign_res.json()["client"]["caId"] == new_ca_id

    # 4. Verify in DB
    with SessionLocal() as db:
        c = db.get(Client, ws.client_id)
        assert c.ca_id == new_ca_id


def test_automatic_load_balanced_assignment(api, new_client_workspace):
    """Verify that when multiple active CAs exist, new clients are assigned to the least-loaded CA."""
    # Ensure admin exists
    with SessionLocal() as db:
        admin = db.query(User).filter(User.role == "admin").first()
        if not admin:
            admin = User(
                id="usr_admin_phase1_lb",
                name="System Admin",
                email="admin.demo@reconai.local",
                password_hash=hash_password("Demo@123"),
                role="admin",
                email_verified=True,
                status="active",
            )
            db.add(admin)
            db.commit()

    admin_login = api.post(
        "/api/auth/login",
        json={"email": "admin.demo@reconai.local", "password": "Demo@123"},
    )
    headers = {"Authorization": f"Bearer {admin_login.json()['token']}"}

    # Create CA 1 (fresh)
    ca1_res = api.post(
        "/api/admin/tax-officers",
        headers=headers,
        json={"name": "CA Load 1", "email": "ca.load1@reconai.local", "password": "Password@123"},
    )
    ca1_id = ca1_res.json()["taxOfficer"]["id"]

    # Create CA 2 (fresh)
    ca2_res = api.post(
        "/api/admin/tax-officers",
        headers=headers,
        json={"name": "CA Load 2", "email": "ca.load2@reconai.local", "password": "Password@123"},
    )
    ca2_id = ca2_res.json()["taxOfficer"]["id"]

    # Give CA 1 a client manually
    ws_existing = new_client_workspace("ExistingClientForCA1")
    api.put(f"/api/admin/clients/{ws_existing.client_id}/reassign", headers=headers, json={"newCaId": ca1_id})

    # Now CA 1 has at least 1 client, and CA 2 has 0 clients.
    # When a new client registers, it should be assigned to CA 2 (least loaded)!
    ws_new = new_client_workspace("BrandNewAutoClient")

    with SessionLocal() as db:
        new_client_row = db.get(Client, ws_new.client_id)
        assert new_client_row.ca_id == ca2_id


def test_admin_user_directory_and_status_update(api):
    """Verify that admin can fetch user directory with email_verified status and update user status."""
    with SessionLocal() as db:
        admin = db.query(User).filter(User.role == "admin").first()
        if not admin:
            admin = User(
                id="usr_admin_dir_test",
                name="System Admin",
                email="admin.demo@reconai.local",
                password_hash=hash_password("Demo@123"),
                role="admin",
                email_verified=True,
                status="active",
            )
            db.add(admin)
            db.commit()

        # Create a sample user
        test_user = db.query(User).filter(User.email == "test.user.status@reconai.local").first()
        if not test_user:
            test_user = User(
                id="usr_test_status_123",
                name="Test Status User",
                email="test.user.status@reconai.local",
                password_hash=hash_password("Password@123"),
                role="client",
                email_verified=True,
                status="active",
            )
            db.add(test_user)
            db.commit()

    admin_login = api.post(
        "/api/auth/login",
        json={"email": "admin.demo@reconai.local", "password": "Demo@123"},
    )
    headers = {"Authorization": f"Bearer {admin_login.json()['token']}"}

    # 1. Fetch users
    res = api.get("/api/admin/users", headers=headers)
    assert res.status_code == 200
    user_list = res.json()["users"]
    found_user = next((u for u in user_list if u["email"] == "test.user.status@reconai.local"), None)
    assert found_user is not None
    assert found_user["emailVerified"] is True
    assert found_user["status"] == "active"

    # 2. Update user status to 'suspended'
    update_res = api.put(
        f"/api/admin/users/{found_user['id']}/status",
        headers=headers,
        json={"status": "suspended"},
    )
    assert update_res.status_code == 200
    assert update_res.json()["status"] == "suspended"

    # 3. Verify in DB
    with SessionLocal() as db:
        refreshed = db.get(User, found_user["id"])
        assert refreshed.status == "suspended"
