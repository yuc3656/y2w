"""Exercise handoff against disposable sessions only."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import auth_router as auth


class HandoffTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(auth.router)
        app.dependency_overrides[auth.get_db] = lambda: None
        self.client = TestClient(app, base_url="http://127.0.0.1:3000", client=("127.0.0.1", 40500))
        self.addCleanup(self.client.close)
        self.user = SimpleNamespace(user_type="user", to_dict=lambda: {"user_no": 42})
        lookup = patch.object(auth, "get_current_user", return_value=self.user)
        self.lookup = lookup.start()
        self.addCleanup(lookup.stop)
        port = patch.object(auth, "_server_port", 3000)
        port.start()
        self.addCleanup(port.stop)
        self.addCleanup(auth._handoffs.clear)
        self.client.cookies.set(auth.TOKEN_COOKIE, "synthetic" * 8)
        self.url = "/api/auth/createhubs"

    def issue(self, origin=auth._HUB, **headers):
        response = self.client.post(self.url, headers={"origin": origin, **headers})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(set(response.json()), {"code"})
        self.assertNotIn("synthetic", response.text)
        return {"origin": origin, "code": response.json()["code"]}

    def exchange(self, data, **headers):
        return self.client.post(self.url + "/exchange", json=data, headers=headers)

    def test_single_use(self):
        data = self.issue()
        self.client.cookies.clear()
        for headers in ({"origin": auth._HUB}, {"x-forwarded-for": "192.0.2.2"}, {"host": "www.ai-y2w.com"}):
            self.assertEqual(self.exchange(data, **headers).status_code, 403)
        res = self.exchange(data)
        self.assertEqual(res.json(), {"user": {"user_no": 42}})
        self.assertIn("HttpOnly", res.headers["set-cookie"])
        self.assertEqual(self.exchange(data).status_code, 401)

    def test_scope_and_expiry(self):
        self.assertEqual(self.client.post(self.url, headers={"origin": "null"}).status_code, 403)
        data = self.issue()
        self.assertEqual(self.exchange(dict(data, origin="http://localhost:5000")).status_code, 401)
        with patch.object(auth, "_HANDOFF_TTL", 0):
            self.assertEqual(self.exchange(self.issue()).status_code, 401)
        data = self.issue()
        self.lookup.return_value = None
        self.assertEqual(self.exchange(data).status_code, 401)
        self.assertIsNone(self.issue()["code"])

    def test_local_top(self):
        self.user.user_type = auth.UserType.TOP
        self.assertIsNone(self.issue()["code"])
        local = "http://127.0.0.1:5000"
        self.assertEqual(self.exchange(self.issue(local)).status_code, 200)
        self.assertEqual(self.client.post(self.url, headers={"origin": local, "forwarded": "for=proxy"}).status_code, 403)
        self.client.cookies.clear()
        self.assertIsNone(self.issue()["code"])
