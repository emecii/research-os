"""Privacy, traceability and retrieval checks for the local handoff adapter."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from desktop import research_memory as memory


class TestResearchMemory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        env = patch.dict(os.environ, HOME=str(self.home))
        env.start()
        self.addCleanup(env.stop)
        self.project = self.home / "Research workspace"
        self.project.mkdir()
        self.sid = str(uuid4())
        self.codex = self.home / f".codex/sessions/2026/12/04/rollout-2026-12-04-{self.sid}.jsonl"
        self.claude = self.home / f".claude/projects/-workspace/{self.sid}.jsonl"
        self.req = dict(provider="codex", sessionId=self.sid, question="What determined the initial amberbird threshold?")
        self.meta = dict(type="session_meta", payload=dict(id=self.sid, cwd=str(self.project)))
        self.user = dict(type="event_msg", payload=dict(type="user_message", message="Study latency and quality."))
        self.answer = dict(type="event_msg", payload=dict(type="agent_message", message="Preliminary results at 8 ms."))

    @staticmethod
    def write(path, records):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records))

    def test_query_retrieves_middle_of_early_reply_with_large_history(self):
        early = dict(type="event_msg", payload=dict(type="agent_message",
            message="start " * 500 + "Amberbird threshold 41 is fixed for calibration. " + "end " * 500))
        filler = [dict(type="event_msg", payload=dict(type="agent_message",
            message=f"Experiment {n} has returned its report.")) for n in range(100)]
        self.write(self.codex, [self.meta, self.user, early, *filler, self.answer,
            dict(type="event_msg", payload=dict(type="user_message", message="give me the session id")),
            dict(type="event_msg", payload=dict(type="agent_message", message=self.sid))])
        data = memory.prepare(self.req)
        self.assertEqual(data["messageCount"], 105)
        self.assertIn("Amberbird threshold 41", data["prompt"])
        self.assertIn("M2", data["prompt"])
        self.assertIn("8 ms", data["checkpoint"])
        self.assertNotIn("give me the session id", data["prompt"])
        self.assertNotIn(self.sid, data["prompt"])
        self.assertLess(len(data["prompt"]), 15000)
        self.assertEqual(data["cwd"], str(self.project))
        self.assertEqual(data, memory.prepare(dict(self.req, path=str(self.codex))))

    def test_confidential_and_duplicate_streams_are_excluded(self):
        def item(kind, value, phase=None):
            return dict(type="event_msg", payload=dict(type="item_completed",
                item=dict(type=kind, phase=phase, content=[dict(type="text", text=value)])))
        self.write(self.codex, [self.meta,
            item("UserMessage", "Goal is to study latency. My email is hidden@example.org."),
            item("UserMessage", "<environment_context>PRIVATE</environment_context>"),
            item("AgentMessage", "PRIVATE", "commentary"),
            item("AgentMessage", "Result in /Users/hidden/hidden.md api_key=PRIVATE", "final_answer"),
            dict(type="response_item", payload=dict(type="reasoning", text="PRIVATE")),
            dict(type="response_item", payload=dict(type="function_call_output", output="PRIVATE")),
            dict(type="compacted", payload=dict(message="PRIVATE")),
            dict(type="response_item", payload=dict(type="message", role="developer", content="PRIVATE")),
            self.answer])
        data = memory.prepare(self.req)
        self.assertEqual(data["messageCount"], 2)
        self.assertNotIn("PRIVATE", str(data))
        self.assertNotIn("hidden", data["prompt"])
        self.assertNotIn("/Users", data["prompt"])
        self.assertIn("[email]", data["prompt"])

    def test_history_finds_matching_checkpoint_citations_and_avoids_filler(self):
        self.write(self.codex, [self.meta, self.user, self.answer])
        def search(query):
            return memory.prepare(dict(self.req, question=query))["history"]
        self.assertEqual(search("latency")[0]["index"], 1)
        self.assertEqual(search("[M2]")[0]["text"], self.answer["payload"]["message"])
        self.assertEqual(search("M99999"), [])
        self.assertEqual(search("nonexistent-query"), [])

    def test_attachment_header_does_not_become_an_objective(self):
        self.user["payload"]["message"] = (
            "# Files pasted by the user:\n\n## PRIVATE preview\n\n## My request:\n"
            "Assess whether the observed improvement generalizes to held-out cases.")
        self.write(self.codex, [self.meta, self.user, self.answer])
        data = memory.prepare(self.req)
        self.assertIn("Assess whether", data["checkpoint"])
        self.assertNotIn("Files pasted", str(data))
        self.assertNotIn("PRIVATE", str(data))

    def test_claude_only_visible_blocks(self):
        def row(role, content, **extra):
            return dict(type=role, sessionId=self.sid, cwd=str(self.project),
                        message=dict(role=role, content=content), **extra)
        self.write(self.claude, [
            row("user", "目标是验证新实验的准确率"),
            row("user", "PRIVATE", isMeta=True), row("user", "PRIVATE", isSidechain=True),
            row("user", "PRIVATE", isCompactSummary=True),
            row("user", [dict(type="tool_result", content="PRIVATE")]),
            row("assistant", [dict(type="thinking", thinking="PRIVATE"), dict(type="tool_use", input="PRIVATE"),
                              dict(type="text", text="结果 5/8，仍需验证。")])])
        data = memory.prepare(dict(self.req, provider="claude", cwd=str(self.project)))
        self.assertEqual(data["messageCount"], 2)
        self.assertNotIn("PRIVATE", str(data))
        self.assertIn("5/8", data["prompt"])
        self.assertEqual(data["provider"], "claude")

    def test_only_directly_cited_workspace_evidence(self):
        report = self.project / "analysis" / "report.md"
        report.parent.mkdir()
        report.write_text("DO NOT SEND")
        (self.project / "other.md").write_text("PRIVATE")
        (self.project / "credentials.json").write_text("PRIVATE")
        (self.project / "secret-link").symlink_to(report.parent)
        (self.project / "linked").symlink_to(report.parent)
        (self.project / "hard.md").hardlink_to(self.project / "other.md")
        (self.home / "outside.md").write_text("PRIVATE")
        refs = ["analysis/report.md", "../outside.md", "linked/report.md", "hard.md",
                "credentials.json", str(self.home / "outside.md")]
        self.answer["payload"]["message"] = "Results " + " ".join(f"[see]({r})" for r in refs)
        self.write(self.codex, [self.meta, self.user, self.answer])
        before = memory.prepare(self.req)
        self.assertEqual(before["evidence"], [{"path": "analysis/report.md", "index": 2,
                        "sha256": sha256(report.read_bytes()).hexdigest(), "bytes": report.stat().st_size}])
        self.assertNotIn("DO NOT SEND", str(before))
        self.assertNotIn(str(self.home), before["prompt"])
        report.write_text("Different version")
        self.assertNotEqual(memory.prepare(self.req)["evidence"], before["evidence"])

    def test_wrong_workspace_mixed_identity_and_unsafe_paths(self):
        self.write(self.codex, [self.meta, self.user, self.answer])
        with self.assertRaises(ValueError):
            memory.prepare(dict(self.req, cwd=str(self.home)))
        with self.assertRaises(ValueError):
            memory.prepare(dict(self.req, path=str(self.home / self.codex.name)))
        with self.assertRaises(ValueError):
            memory.prepare(dict(self.req, provider="claude", path=str(self.codex)))
        self.write(self.codex, [self.meta, self.user, dict(type="session_meta", payload=dict(id=str(uuid4())))])
        with self.assertRaises(ValueError):
            memory.prepare(self.req)
        target = self.codex.rename(self.home / "source")
        self.codex.symlink_to(target)
        with self.assertRaises(OSError):
            memory.prepare(self.req)

    def test_fork_inherits_only_pre_fork_visible_snapshot(self):
        parent = str(uuid4())
        original = self.codex.with_name(f"rollout-2026-12-03-{parent}.jsonl")
        meta = dict(type="session_meta", payload=dict(id=parent, cwd=str(self.project)))
        self.write(original, [meta, self.user, self.answer])
        offset = original.stat().st_size
        later = dict(type="event_msg", payload=dict(type="user_message", message="PRIVATE later decision."))
        self.write(original, [meta, self.user, self.answer, later])
        self.meta["payload"].update(forked_from_id=parent, forked_from_ordinal_exclusive=3,
                                     history_base=dict(thread_id=parent, end_ordinal_exclusive=3,
                                                       end_byte_offset=offset))
        branch = dict(type="event_msg", payload=dict(type="user_message", message="Test the fork result."))
        self.write(self.codex, [dict(self.meta, ordinal=3), branch])
        request = dict(self.req, ancestorId=parent)
        data = memory.prepare(request)
        self.assertEqual(data["messageCount"], 3)
        self.assertIn("Test the fork result", data["prompt"])
        self.assertIn("8 ms", data["prompt"])
        self.assertNotIn("PRIVATE", str(data))
        self.assertEqual(memory.prepare(self.req)["messageCount"], 1)
        self.write(self.codex, [self.meta, self.user, self.answer, branch])
        self.assertEqual(memory.prepare(request)["messageCount"], 3)
        with self.assertRaises(ValueError):
            memory.prepare(dict(request, ancestorId=str(uuid4())))
        self.meta["payload"]["cwd"] = str(self.home)
        self.write(self.codex, [self.meta, branch])
        with self.assertRaises(ValueError):
            memory.prepare(request)

    def test_operational_checks_do_not_replace_project_decisions(self):
        self.user["payload"]["message"] = "We decided to use the local small model and limit compute."
        check = dict(type="event_msg", payload=dict(type="user_message",
            message="Continuity check only. What experiment should we run next? Limit to 40 words."))
        self.write(self.codex, [self.meta, self.user, self.answer, check])
        data = memory.prepare(self.req)
        self.assertIn("local small model", data["prompt"])
        self.assertNotIn("40 words", data["prompt"])

    def test_fork_cannot_add_an_unrelated_or_unbounded_session(self):
        self.write(self.codex, [self.meta, self.user, self.answer])
        with self.assertRaises(ValueError):
            memory.prepare(dict(self.req, ancestorId=str(uuid4())))
        self.meta["payload"]["forked_from_id"] = str(uuid4())
        self.write(self.codex, [self.meta, self.user])
        with self.assertRaises(ValueError):
            memory.prepare(dict(self.req, ancestorId=self.meta["payload"]["forked_from_id"]))

    def test_cli_output_is_json_without_sensitive_diagnostics(self):
        result = subprocess.run([sys.executable, "-I", memory.__file__], input=b'{"path":"/PRIVATE"}',
                                capture_output=True, check=True)
        self.assertIn("error", json.loads(result.stdout))
        self.assertNotIn(b"PRIVATE", result.stdout)
        self.assertFalse(result.stderr)


if __name__ == "__main__":
    unittest.main()
