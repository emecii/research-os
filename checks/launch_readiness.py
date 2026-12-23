"""Synthetic launch rehearsal. No real accounts, external network or model calls.

Run from the repository root with PYTHONPATH=. python checks/launch_readiness.py.
"""

from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from starlette.testclient import TestClient

from gateway import application
import lab_access


ORIGIN = "https://rehearsal.test"


class LaunchDrill(unittest.TestCase):
    def request(self, client, route, key=None, data=None, status=200):
        headers = {"Authorization": "Bearer " + key} if key else {}
        result = client.request(
            "POST" if data is not None else "GET",
            "/api/" + route, headers=headers, json=data,
        )
        self.assertEqual(result.status_code, status, route)
        self.assertEqual(result.headers.get("cache-control"), "no-store")
        return result.json()

    def test_import_handoff_and_recovery(self):
        with TemporaryDirectory() as folder:
            original = str(Path(folder) / "source.db")
            restored = str(Path(folder) / "restore.db")
            lead = lab_access.issue(original, "example", "Lead", "lead")
            peer = lab_access.issue(original, "example", "Peer", "researcher")
            other = lab_access.issue(original, "external", "Lead", "lead")
            with TestClient(application(original, ORIGIN), base_url=ORIGIN) as client:
                self.request(client, "sessions", status=401)
                study = self.request(client, "sessions", lead, {
                    "title": "Pilot study", "harness": "claude", "model": "sonnet",
                    "imported": {"provider": "codex", "messages": [
                        {"role": "user", "text": "owner-only marker"},
                        {"role": "assistant", "text": "Four odd numbers sum to 16."},
                    ]},
                })
                self.assertEqual(study["status"], "idle")
                runner_path = f"sessions/{study['id']}/"
                runner = self.request(client, runner_path + "key", lead, {})["token"]
                self.request(client, "sessions", runner, status=403)
                roster = self.request(client, "sessions", lead)["members"]
                peer_id = next(row["id"] for row in roster if row["name"] == "Peer")
                self.request(client, "handoffs/delegate", lead, {
                    "session_id": study["id"], "request_key": "drill",
                    "tasks": [{"message_id": 2, "title": "Generalize",
                               "brief": "Prove the claim for n",
                               "criteria": "Include the induction step",
                               "assignee_id": peer_id}],
                })
                self.assertEqual(self.request(client, "sessions", other)["handoffs"], [])
                shared = self.request(client, "sessions", peer)
                self.assertEqual(shared["sessions"], [])
                self.assertEqual(len(shared["handoffs"]), 1)
                self.assertNotIn("owner-only marker", str(shared))
                branch = self.request(
                    client, f"handoffs/{shared['handoffs'][0]['id']}/continue",
                    peer, {"harness": "codex", "model": "test"},
                )
                self.assertNotIn("owner-only marker", str(branch))
                self.assertIn("Prove the claim for n", str(branch["files"]))

            # Recover in isolation. A replacement identity with the same display
            # name would lose ownership of the original private workspace.
            with closing(sqlite3.connect(original)) as src, closing(sqlite3.connect(restored)) as dst:
                src.backup(dst)
                self.assertEqual(dst.execute("PRAGMA integrity_check").fetchone(), ("ok",))
                ids = {key: dst.execute(
                    "SELECT id FROM credentials WHERE digest=?", (lab_access.digest(key),)
                ).fetchone()[0] for key in (lead, other)}
            # Compare the two procedures on disposable copies of the same lab.
            lab_access.revoke(original, ids[lead])
            fresh = lab_access.issue(original, "example", "Lead", "lead")
            with TestClient(application(original, ORIGIN), base_url=ORIGIN) as client:
                self.assertEqual(self.request(client, "sessions", fresh)["sessions"], [])

            new_lead = lab_access.rotate_member(restored, ids[lead])
            new_peer = lab_access.rotate_member(restored, peer_id)
            lab_access.revoke(restored, ids[other])
            with TestClient(application(restored, ORIGIN), base_url=ORIGIN) as client:
                for old in (lead, peer, other):
                    self.request(client, "sessions", old, status=401)
                self.request(client, runner_path + "poll", runner, {}, status=401)
                owner_data = self.request(client, "sessions", new_lead)
                self.assertEqual(owner_data["sessions"][0]["messages"], study["messages"])
                peer_data = self.request(client, "sessions", new_peer)
                self.assertEqual(peer_data["sessions"][0]["files"], branch["files"])
                self.assertNotIn("owner-only marker", str(peer_data))


if __name__ == "__main__":
    unittest.main(verbosity=2)
