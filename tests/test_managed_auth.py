"""Scoped desktop and invite-only Auth checks without a real identity provider."""
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen
from uuid import uuid4

import lab_access as access
import managed_auth as auth
from server import make_server, tasks


URL = "https://lab-fixture.supabase.co"
KEY = "sb_publishable_" + "x" * 28
EMAIL = "member@example.org"


class ManagedAuth(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "lab.db"
        config = patch.dict(os.environ, RESEARCH_OS_SUPABASE_URL=URL + "/",
                            RESEARCH_OS_SUPABASE_KEY=KEY, RESEARCH_OS_STUDIO_SESSION_DAYS="30")
        config.start()
        self.addCleanup(config.stop)
        self.lead = access.issue(self.db, "pilot", "Professor", "lead", days=60)
        self.worker = access.issue(self.db, "pilot", "Machine", "worker")
        self.identity = dict(id=str(uuid4()), role="authenticated", email=EMAIL.upper(),
                             email_confirmed_at="2024-08-17T10:11:12Z", is_anonymous=False)

    def call(self, route, data=None, token=None):
        return tasks(self.db, "/api/" + route, data, "Bearer " + token if token else None, True)

    def denied(self, status, fn, *args):
        with self.assertRaises(access.Problem) as caught:
            fn(*args)
        self.assertEqual(status, caught.exception.status)

    def exchange(self, **changes):
        with patch.object(auth, "_user", return_value=dict(self.identity, **changes)):
            return self.call("managed/exchange", {"access_token": "fixture"}, self.lead)["token"]

    def test_config_only_exposes_valid_public_settings(self):
        self.assertEqual(self.call("managed"), dict(url=URL, publishableKey=KEY, enabled=True))
        disabled = dict(url="", publishableKey="", enabled=False)
        self.assertEqual(tasks(self.db, "/api/managed", shared=False), disabled)
        for origin, key in (("http://lab.supabase.co", KEY), (URL + "/malicious", KEY),
                            (URL + ".example.org", KEY), (URL + "; img-src *", KEY),
                            (URL, "sb_secret_" + "x"*29), (URL, "jwt.legacy.signature")):
            with patch.dict(os.environ, RESEARCH_OS_SUPABASE_URL=origin, RESEARCH_OS_SUPABASE_KEY=key):
                self.assertEqual(self.call("managed"), disabled)
                self.assertEqual(auth.connect_src(), "")
                self.denied(404, self.call, "managed/exchange", {})
        with make_server(0, self.db, shared=True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True, kwargs={"poll_interval":0.01}).start()
            try:
                with urlopen(f"http://127.0.0.1:{srv.server_port}/api/managed",timeout=5) as response:
                    self.assertIn("connect-src 'self' " + URL, response.headers["Content-Security-Policy"])
            finally:
                srv.shutdown()

    def test_exact_provider_request_and_failure_handling(self):
        auth.enroll(self.db, 1, EMAIL)
        with patch.object(auth, "build_opener") as opener:
            request = opener.return_value.open
            response = request.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = json.dumps(self.identity).encode()
            for bad in ({}, {"access_token":"a\nb"}, {"access_token":"fixture", "member":1}):
                self.denied(400, self.call, "managed/exchange", bad)
            request.assert_not_called()
            token = self.call("managed/exchange", {"access_token":"access.fixture"}, self.lead)["token"]
            self.assertRegex(token, "^" + auth.TOKEN + "$")
            self.assertEqual(self.call("publications/identity", token=token)["member"], 1)
            req = request.call_args.args[0]
            self.assertEqual(req.full_url, URL+"/auth/v1/user")
            self.assertEqual(req.get_header("Authorization"), "Bearer access.fixture")
            self.assertEqual(req.get_header("Apikey"), KEY)
            self.assertIsNone(opener.call_args.args[1].redirect_request(req))
            for status, expect in ((302,401), (401,401), (429,503), (503,503)):
                request.side_effect = HTTPError(URL, status, "failure", {}, None)
                self.denied(expect, self.call, "managed/exchange", {"access_token":"fixture"})

    def test_invites_reject_unverified_and_pin_provider_identity(self):
        self.denied(403, self.exchange)
        self.denied(403, auth.enroll, self.db, 2, EMAIL)
        auth.enroll(self.db, 1, EMAIL)
        self.denied(409, auth.enroll, self.db, 1, "another@example.org")
        for change in (dict(is_anonymous=True), dict(email_confirmed_at=None, confirmed_at="2024-01-01"),
                       dict(email_confirmed_at="", user_metadata={"email_verified":True}),
                       dict(new_email="changed@example.org"), dict(id="unknown"), dict(role="anon")):
            with self.subTest(change=change):
                self.denied(401, lambda: self.exchange(**change))
        self.denied(403, lambda: self.exchange(email="other@example.org", user_metadata={"email":EMAIL}))
        token = self.exchange()
        self.assertEqual(self.call("problems", token=token)["me"]["id"], 1)
        self.denied(403, lambda: self.exchange(id=str(uuid4())))
        with patch.dict(os.environ, RESEARCH_OS_SUPABASE_URL="https://other.supabase.co"):
            self.denied(403, self.exchange)
            self.denied(401, self.call, "problems", None, token)
        auth.enroll(self.db, 1, None)
        self.denied(401, self.call, "problems", None, token)
        self.denied(403, self.exchange)

    def test_scopes_no_elevation_logout_and_revocation(self):
        with patch.dict(os.environ, RESEARCH_OS_SUPABASE_KEY=""):
            self.denied(403, self.call, "managed/session", {}, self.worker)
            self.denied(401, self.call, "managed/session", {}, None)
            token = self.call("managed/session", {}, self.lead)["token"]
            for route in ("delegations", "problems", "publications", "publications/identity"):
                self.call(route, token=token)
            for route, body in (("managed/session",{}), ("agent-keys",{}), ("sessions",None),
                                ("session",None), ("dashboard",None), ("tasks",None), ("workers",None)):
                self.denied(401, self.call, route, body, token)
            view = self.call("dashboard/login", {}, token)["token"]
            self.call("dashboard", token=view)
            self.denied(401, self.call, "managed/session", {}, view)
            self.denied(401, self.call, "managed/logout", {}, self.lead)
            self.assertTrue(self.call("managed/logout", {}, token)["ok"])
            self.denied(401, self.call, "delegations", None, token)
        auth.enroll(self.db, 1, EMAIL)
        previous = [self.exchange(), self.call("managed/session", {}, self.lead)["token"]]
        replacement = access.rotate_member(self.db, 1)
        for old in previous:
            self.denied(401, self.call, "problems", None, old)
        session = self.call("managed/session", {}, replacement)["token"]
        self.call("problems", token=session)
        access.revoke(self.db, 1)
        self.denied(401, self.call, "problems", None, session)
        self.denied(403, self.exchange)

    def test_email_activation_requires_matching_personal_token_and_resets_on_rotation(self):
        auth.enroll(self.db, 1, EMAIL)
        args = ("managed/exchange", {"access_token": "fixture"})
        with patch.object(auth, "_user", return_value=self.identity):
            self.denied(428, self.call, *args)
            scoped = self.call("managed/session", {}, self.lead)["token"]
            other = access.issue(self.db, "pilot", "Peer", "researcher")
            for invalid in (self.worker, other, scoped):
                self.denied(403, self.call, *args, invalid)
            with access.transaction(self.db) as db:
                self.assertIsNone(db.execute("SELECT subject FROM managed_invites").fetchone()[0])
            self.call(*args, self.lead)
            self.call(*args)
            new = access.rotate_member(self.db, 1)
            self.denied(428, self.call, *args)
            self.denied(403, self.call, *args, self.lead)
            self.call(*args, new)
            auth.enroll(self.db, 1, None)
            auth.enroll(self.db, 1, EMAIL)
            self.denied(428, self.call, *args)

    def test_session_lifetime_and_storage(self):
        with patch.dict(os.environ, RESEARCH_OS_STUDIO_SESSION_DAYS="2"):
            token = self.call("managed/session", {}, self.lead)["token"]
        now = time.time()
        with access.transaction(self.db) as db:
            hashed, expires = db.execute("SELECT digest,expires FROM studio_sessions").fetchone()
            self.assertEqual(hashed, access.digest(token))
            self.assertAlmostEqual(expires, now+2*86400, delta=5)
        with patch("time.time", return_value=now+2*86400+1):
            self.denied(401, self.call, "problems", None, token)
        with patch.dict(os.environ, RESEARCH_OS_STUDIO_SESSION_DAYS="180"):
            self.call("managed/session", {}, self.lead)
        with access.transaction(self.db) as db:
            expiry = db.execute("SELECT expires FROM credentials WHERE id=1").fetchone()[0]
            self.assertEqual(db.execute("SELECT max(expires) FROM studio_sessions").fetchone()[0], expiry)
