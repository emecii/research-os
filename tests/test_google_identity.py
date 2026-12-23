"""Offline Google login tests. No network, provider account or production keys."""

import base64
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from urllib.parse import parse_qs, urlsplit

import google_identity as auth
import lab_access as access
import server

CLIENT = "123-client.apps.googleusercontent.com"
CONFIG = dict(RESEARCH_OS_ORIGIN="https://research.example.edu",
              RESEARCH_OS_GOOGLE_CLIENT_ID=CLIENT, RESEARCH_OS_GOOGLE_CLIENT_SECRET="fixture")
EMAIL = "researcher@gmail.com"


class GoogleIdentity(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "board.db"
        env = patch.dict(os.environ, CONFIG)
        env.start()
        self.addCleanup(env.stop)
        self.key = access.issue(self.path, "lab", "Researcher", "researcher")
        auth.enroll(self.path, 1, EMAIL)

    def call(self, route="", data=None, token=None):
        return auth.dispatch(self.path, auth.BASE + route, data, token, True)

    def begin(self):
        response = self.call("/start", {})
        url = urlsplit(response["url"])
        params = parse_qs(url.query)
        self.assertEqual(url.netloc, "accounts.google.com")
        self.assertEqual(params["redirect_uri"], ["https://research.example.edu/"])
        self.assertEqual(params["scope"], ["openid email"])
        self.assertNotIn(response["verifier"], response["url"])
        self.assertNotIn(CONFIG["RESEARCH_OS_GOOGLE_CLIENT_SECRET"], response["url"])
        self.assertEqual(params["nonce"], [response["state"]])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        challenge = base64.urlsafe_b64encode(access.digest(response["verifier"])).rstrip(b"=")
        self.assertEqual(params["code_challenge"], [challenge.decode()])
        return dict(code="one-use-code", state=response["state"], verifier=response["verifier"])

    def login(self, **claims):
        request = self.begin()
        identity = dict(sub="123", email=EMAIL, email_verified=True, nonce=request["state"])
        identity.update(claims)
        with patch.object(auth, "_verified", return_value=identity):
            session = self.call("/exchange", request)
        return "Bearer " + session["token"]

    def denied(self, status, fn, *args, **kw):
        with self.assertRaises(access.Problem) as caught:
            fn(*args, **kw)
        self.assertEqual(caught.exception.status, status)

    def test_disabled_without_credentials_or_registered_hostname(self):
        self.assertTrue(self.call()["enabled"])
        self.assertFalse(auth.dispatch(self.path, auth.BASE, None, None, False)["enabled"])
        for key, value in (("ORIGIN", "https://107.170.16.15"), ("GOOGLE_CLIENT_ID", ""),
                           ("GOOGLE_CLIENT_SECRET", ""), ("ORIGIN", "http://research.example.edu")):
            with patch.dict(os.environ, {"RESEARCH_OS_" + key: value}):
                self.assertFalse(self.call()["enabled"])
                self.denied(404, self.call, "/start", {})

    def test_invalid_and_replayed_authorization_response(self):
        request = self.begin()
        with patch.object(auth, "_verified", side_effect=access.Problem(401, "Denied")) as provider:
            self.denied(401, self.call, "/exchange", dict(request, verifier="A" * 43))
            self.denied(401, self.call, "/exchange", dict(request, state="A" * 43))
            provider.assert_not_called()
            self.denied(401, self.call, "/exchange", request)
            self.denied(401, self.call, "/exchange", request)
            provider.assert_called_once()
            other = self.begin()
            with patch("time.time", return_value=time.time() + 700):
                self.denied(401, self.call, "/exchange", other)
            provider.assert_called_once()

    def test_membership_and_account_pinning(self):
        self.denied(401, self.login, nonce="different")
        self.denied(401, self.login, email_verified=False)
        self.denied(401, self.login, azp="other-client")
        self.denied(403, self.login, email="nobody@gmail.com")
        self.login(email=EMAIL.upper())
        self.denied(403, self.login, sub="someone-else")
        self.denied(409, auth.enroll, self.path, 1, "new@example.edu")
        auth.enroll(self.path, 1, None)
        auth.enroll(self.path, 1, "new@example.edu")
        self.denied(403, self.login, email="new@example.edu")
        self.login(email="new@example.edu", hd="example.edu")
        access.issue(self.path, "lab", "Worker", "worker")
        self.denied(400, auth.enroll, self.path, 2, "worker@gmail.com")

    def test_dashboard_only_and_revocation(self):
        def request(token, route="/api/session", data=None):
            return server.tasks(self.path, route, data, token, True)
        self.assertTrue(request(None, auth.BASE)["enabled"])
        token = self.login()
        self.assertEqual(request(token), dict(project="lab", name="Researcher", role="researcher"))
        request(token, "/api/dashboard")
        for route, data in (("/api/dashboard", {}), ("/api/session", {}), ("/api/sessions", None),
                            ("/api/agent-keys", {}), ("/api/tasks", {}), ("/api/tasks", None),
                            ("/api/handoffs", None), ("/api/tasks/1/files", None)):
            self.denied(401, request, token, route, data)
        with self.assertRaises(access.Problem):
            with access.authorized(self.path, token):
                self.fail("Dashboard token accepted as a member credential")
        self.assertNotIn(token.split()[1].encode(), self.path.read_bytes())
        with patch("time.time", return_value=time.time() + auth.SESSION_TTL + 1):
            self.denied(401, request, token)
        self.call("/logout", {}, token)
        self.denied(401, request, token)
        token = self.login()
        access.rotate_member(self.path, 1)
        self.denied(401, request, token)
        token = self.login()
        auth.enroll(self.path, 1, None)
        self.denied(401, request, token)
        auth.enroll(self.path, 1, EMAIL)
        token = self.login()
        access.revoke(self.path, 1)
        self.denied(401, request, token)
        self.denied(403, self.login)

    def test_expiry_never_exceeds_membership(self):
        deadline = time.time() + 120
        with access.transaction(self.path) as db:
            db.execute("UPDATE credentials SET expires=? WHERE id=1", (deadline,))
        token = self.login()
        with access.transaction(self.path) as db:
            self.assertEqual(db.execute("SELECT expires FROM google_sessions").fetchone()[0], deadline)
        with patch("time.time", return_value=deadline + 1):
            self.denied(401, server.tasks, self.path, "/api/session", None, token, True)
            self.denied(403, self.login)

    def test_gateway_receives_callback_at_dashboard_root(self):
        try:
            import httpx
            from gateway import application
            from starlette.testclient import TestClient
        except ImportError:
            self.skipTest("Install the gateway test dependencies")
        origin = CONFIG["RESEARCH_OS_ORIGIN"]
        with TestClient(application(self.path, origin), base_url=origin) as client:
            start = client.post(auth.BASE + "/start", json={}).json()
            redirect = parse_qs(urlsplit(start["url"]).query)["redirect_uri"][0]
            callback = client.get(redirect, params={"state": start["state"], "code": "sample"})
            self.assertEqual(callback.status_code, 200)
            self.assertIn("Research OS", callback.text)
            self.assertNotIn(start["verifier"], callback.text)
            self.assertEqual(callback.headers["referrer-policy"], "no-referrer")
            claims = dict(sub="123", email=EMAIL, email_verified=True, nonce=start["state"])
            data = dict(code="sample", state=start["state"], verifier=start["verifier"])
            with patch.object(auth, "_verified", return_value=claims):
                response = client.post(auth.BASE + "/exchange", json=data)
            self.assertEqual(response.status_code, 200)
            client.headers["Authorization"] = "Bearer " + response.json()["token"]
            self.assertEqual(client.get("/api/dashboard").status_code, 200)
            self.assertEqual(client.get("/api/sessions").status_code, 401)
            self.assertEqual(client.post(auth.BASE + "/logout", json={}).status_code, 200)
            self.assertEqual(client.get("/api/dashboard").status_code, 401)

    def test_google_auth_checks_signed_claims_offline(self):
        try:
            from google.auth import crypt, jwt
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import rsa
            import requests
        except ImportError:
            self.skipTest("Install the server dependencies for signed ID token tests")
        private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = private.public_key().public_bytes(serialization.Encoding.PEM,
                                                   serialization.PublicFormat.SubjectPublicKeyInfo)
        cert = Mock(status=200, data=b"")
        import json
        cert.data = json.dumps({"test-key": public.decode()}).encode()
        for overrides in ({}, {"iss": "https://other.test"}, {"aud": "other"}, {"exp": 1}):
            request = self.begin()
            now = int(time.time())
            claims = dict(iss="https://accounts.google.com", aud=CLIENT, sub="case",
                          nonce=request["state"], email_verified=True, email=EMAIL,
                          iat=now, exp=now + 300)
            claims.update(overrides)
            token = jwt.encode(crypt.RSASigner(private, "test-key"), claims).decode()
            response = Mock(status_code=200)
            response.json.return_value = {"id_token": token}
            with patch.object(requests.Session, "post", return_value=response) as post, \
                 patch("google.auth.transport.requests.Request.__call__", return_value=cert):
                if overrides:
                    self.denied(401, self.call, "/exchange", request)
                else:
                    self.assertTrue(self.call("/exchange", request)["token"].startswith("ros_web_"))
                self.assertEqual(post.call_args.kwargs["data"]["code_verifier"], request["verifier"])
                self.assertFalse(post.call_args.kwargs["allow_redirects"])
