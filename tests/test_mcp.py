"""Optional stdio integration check with an isolated local board."""

import importlib.util
import pathlib
import sys
import tempfile
import threading
import unittest
from server import make_server
from worker import api


@unittest.skipUnless(importlib.util.find_spec("mcp"), "install requirements-mcp.txt")
class AgentTest(unittest.IsolatedAsyncioTestCase):
    async def test_agent_cycle(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        script = pathlib.Path(__file__).resolve().parents[1] / "agent_bridge.py"
        with (
            tempfile.TemporaryDirectory() as tmp,
            make_server(0, tmp + "/test.db") as httpd,
        ):
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            config = StdioServerParameters(
                command=sys.executable,
                args=[str(script)],
                env={"RESEARCH_OS_PORT": str(httpd.server_port)},
            )
            try:
                async with (
                    stdio_client(config) as streams,
                    ClientSession(*streams) as client,
                ):
                    await client.initialize()
                    names = {tool.name for tool in (await client.list_tools()).tools}
                    self.assertEqual(len(names), 16)

                    async def call(tool_name, **kwargs):
                        result = await client.call_tool(tool_name, kwargs)
                        self.assertFalse(result.isError, result.content)
                        return result.content[0].text

                    await call(
                        "post_objective",
                        objective="Mean of these observations?",
                        context="Sample: 1, 2, 3",
                    )
                    self.assertIn("planning", await call("list_objectives"))
                    self.assertIn(
                        "objective:1",
                        await call("search_knowledge", query="observations"),
                    )
                    self.assertIn(
                        "objective:1",
                        await call("knowledge_neighbors", node_id="objective:1"),
                    )
                    self.assertIn("cpu", await call("list_harnesses"))
                    self.assertIn("daily_limit", await call("worker_capacity"))
                    await call(
                        "post_objective",
                        objective="Check the record",
                        model="bridge-model",
                        max_steps=1,
                    )
                    identity = dict(
                        name="Planner", model="bridge-model", stages=["plan", "execute"]
                    )
                    response = await call("next_stage", **identity)
                    self.assertNotIn('"lease"', response)
                    self.assertNotIn('"secret"', response)
                    self.assertIn("plan", response)
                    self.assertIn("true", (await call("renew_stage")).lower())
                    await call(
                        "finish_stage",
                        objective_id=2,
                        stage="plan",
                        index=0,
                        output={
                            "steps": [
                                {"title": "Check", "instruction": "Inspect the record."}
                            ]
                        },
                    )
                    self.assertIn("execute", await call("next_stage", **identity))
                    await call(
                        "finish_stage",
                        objective_id=2,
                        stage="execute",
                        index=0,
                        output={"summary": "No evidence", "evidence": "Missing data"},
                    )
                    self.assertIn("verifying", await call("list_objectives"))
                    await call(
                        "post_task",
                        title="Test",
                        description="Count",
                        criteria=["n"],
                        model="any",
                    )
                    self.assertIn("Test", await call("list_tasks"))
                    for action in ("release_task", "submit_findings"):
                        response = await call(
                            "claim_task", task_id=1, worker="lab", model="local"
                        )
                        self.assertNotIn('"lease"', response)
                        await call("report_progress", task_id=1, message="Counting")
                        if action == "release_task":
                            await call(action, task_id=1, message="Interrupted")
                        else:
                            await call(action, task_id=1, findings="n=1", artifacts=[])
                    self.assertEqual(
                        api(f"http://127.0.0.1:{httpd.server_port}")[0]["status"],
                        "review",
                    )
            finally:
                httpd.shutdown()
                thread.join()
