import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import auth as auth_routes
from app.api.routes import workspaces as workspace_routes
from app.infrastructure.database.repository import SQLiteRepository


class TestLocalAuthFallback(unittest.TestCase):
    def setUp(self):
        self.repo = SQLiteRepository(db_path=":memory:")
        self.app = FastAPI()
        self.app.include_router(auth_routes.router)
        self.app.include_router(workspace_routes.router)
        self.client = TestClient(self.app)

    def test_register_login_me_and_auth_enforcement(self):
        with patch.object(auth_routes, "get_database_repository", return_value=self.repo), patch.object(
            workspace_routes, "get_database_repository", return_value=self.repo
        ), patch.object(auth_routes, "is_supabase_auth_reachable", return_value=False):
            # Status endpoint works publicly and recommends local mode when Supabase is down
            status_resp = self.client.get("/auth/status")
            self.assertEqual(status_resp.status_code, 200)
            self.assertTrue(status_resp.json()["local_auth_enabled"])
            self.assertFalse(status_resp.json()["supabase_available"])
            self.assertEqual(status_resp.json()["recommended_mode"], "local")

            # Unauthenticated /auth/me still returns 401
            self.assertEqual(self.client.get("/auth/me").status_code, 401)

            # Invalid token still returns 401 (with unreachable Supabase)
            with patch("app.api.dependencies.auth.httpx.AsyncClient") as mock_client:
                import httpx
                mock_client.return_value.__aenter__.return_value.get.side_effect = httpx.ConnectError("paused")
                bad_resp = self.client.get("/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"})
                self.assertEqual(bad_resp.status_code, 503)

            # Register a local user
            reg_resp = self.client.post(
                "/auth/register",
                json={"email": "analyst@example.com", "password": "secret123", "full_name": "Local Analyst"},
            )
            self.assertEqual(reg_resp.status_code, 200)
            reg_data = reg_resp.json()
            token = reg_data["access_token"]
            self.assertEqual(reg_data["user"]["email"], "analyst@example.com")

            # Duplicate email rejected
            dup_resp = self.client.post(
                "/auth/register",
                json={"email": "analyst@example.com", "password": "secret123"},
            )
            self.assertEqual(dup_resp.status_code, 409)

            # Wrong password rejected
            bad_login = self.client.post(
                "/auth/login",
                json={"email": "analyst@example.com", "password": "wrongpassword"},
            )
            self.assertEqual(bad_login.status_code, 401)

            # Login succeeds
            login_resp = self.client.post(
                "/auth/login",
                json={"email": "analyst@example.com", "password": "secret123"},
            )
            self.assertEqual(login_resp.status_code, 200)
            login_token = login_resp.json()["access_token"]

            # Local token authenticates /auth/me and /workspaces/default without hitting Supabase
            me_resp = self.client.get("/auth/me", headers={"Authorization": f"Bearer {login_token}"})
            self.assertEqual(me_resp.status_code, 200)
            self.assertEqual(me_resp.json()["email"], "analyst@example.com")
            self.assertEqual(me_resp.json()["name"], "Local Analyst")

            ws_resp = self.client.post("/workspaces/default", headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(ws_resp.status_code, 200)
            self.assertEqual(ws_resp.json()["workspace_id"], f"default-{reg_data['user']['id']}")

            # Register second user and verify isolation
            reg_b = self.client.post(
                "/auth/register",
                json={"email": "other@example.com", "password": "secret123", "full_name": "Other User"},
            )
            self.assertEqual(reg_b.status_code, 200)
            token_b = reg_b.json()["access_token"]
            other_ws = self.client.get(
                f"/workspaces/{ws_resp.json()['workspace_id']}",
                headers={"Authorization": f"Bearer {token_b}"},
            )
            self.assertEqual(other_ws.status_code, 404)


if __name__ == "__main__":
    unittest.main()
