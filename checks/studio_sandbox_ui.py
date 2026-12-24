"""Studio sandbox UI. Set RESEARCH_OS_DOCKER_TEST=1 to run the real offline fixture."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = """from pathlib import Path
text = Path('input.txt').read_text()
Path('output/report.txt').write_text(text)
print('Paired cases = 4')
"""
UNTRUSTED = "<img src=x onerror=alert(1)>"
FIXTURE = dict(name="Paired fixture", files=[dict(name="experiment.py", content=SCRIPT),
               dict(name="input.txt", content=UNTRUSTED)], entrypoint="experiment.py", timeout=5)
REAL = os.environ.get("RESEARCH_OS_DOCKER_TEST") == "1"


def fixture(request):
    if REAL:
        runner = subprocess.run([sys.executable, "-I", "-B", "-u", ROOT / "desktop/experiment_turn.py"],
                                input=json.dumps(request), text=True, capture_output=True, timeout=30, check=True)
        response = json.loads(runner.stdout)
        assert "result" in response, response
        return response["result"]
    sha = lambda x: hashlib.sha256(x.encode()).hexdigest()
    return dict(exit_code=0, stdout="Paired cases = 4\n", stderr="", platform="linux/arm64",
                image_id="sha256:"+"a"*64, image_digest="python@sha256:"+"b"*64, duration_ms=83,
                input_sha256={i["name"]: sha(i["content"]) for i in request["files"]},
                files=[dict(name="report.txt", content=UNTRUSTED, sha256=sha(UNTRUSTED))])


def exercise(browser, root):
    local = root / "offline"
    shutil.copytree(ROOT / "desktop/offline", local)
    shutil.copyfile(ROOT / "desktop/continuation.js", local / "continuation.js")
    for name in ("delegation.js", "markdown-it.min.js", "katex.min.js", "research-text.js", "session-import.js"):
        shutil.copyfile(ROOT / "static" / name, local / name)
    ctx = browser.new_context(viewport={"width": 1120, "height": 800})
    p = ctx.new_page()
    p.set_default_timeout(30000 if REAL else 5000)
    vault = dict(revision=0, state=None)
    calls, errors = [], []

    def bridge(req):
        op = req.pop("action")
        if op == "load":
            return vault
        if op == "save":
            assert req["revision"] == vault["revision"]
            vault.update(revision=vault["revision"] + 1, state=req["state"])
            return dict(revision=vault["revision"])
        assert op == "experiment", op
        calls.append(req)
        assert not set(req) - {"files", "timeout", "entrypoint", "image_id"}
        assert "Private note" not in json.dumps(req)
        if len(calls) == 1:
            raise RuntimeError("Sandbox approval cancelled")
        result = fixture(req)
        if len(calls) == 4:
            result["stderr"] = "Changed output"
        return result

    def choose(package):
        p.locator("#experiment-file").set_input_files(dict(
            name="test.json", mimeType="application/json", buffer=json.dumps(package).encode()))

    p.on("pageerror", lambda exc: errors.append(str(exc)))
    p.on("request", lambda req: errors.append(req.url) if not req.url.startswith("file:") else None)
    p.expose_function("studioBridge", bridge)
    p.add_init_script("window.webkit={messageHandlers:{studio:{postMessage:r=>window.studioBridge(r)}}}")
    p.goto((local / "index.html").as_uri())
    expect(p.locator("#studio")).to_be_visible()
    p.fill("#draft", "Private note")
    p.click("#note")
    p.fill("#draft", "Private note\n```python\nprint(1)\n```\n```py\nprint(2)\n```")
    p.click("#note")
    p.get_by_role("button",name="Prepare experiment").click()
    expect(p.get_by_label("Python script")).to_have_value("print(1)\n")
    p.get_by_label("Python block").select_option("1")
    expect(p.get_by_label("Python script")).to_have_value("print(2)\n")
    p.locator("#experiment-input").set_input_files(dict(name="data.csv",mimeType="text/csv",buffer=b"a,b"))
    p.get_by_text("data.csv",exact=False).first.click()
    p.get_by_role("button",name="Remove input").click()
    assert not calls
    p.click("#close")
    p.click("#experiments")
    choose(dict(files=[dict(name="../bad.py", content="print(1)")]))
    expect(p.locator("#problem")).to_contain_text("flat filenames")
    choose(dict(FIXTURE, image_id="not-a-selector", extra="not sent"))
    expect(p.get_by_label("Experiment name")).to_have_value("Paired fixture")
    expect(p.get_by_label("Python script")).to_have_value(SCRIPT)
    assert not calls
    run = p.get_by_role("button", name="Run in sandbox", exact=True)
    run.click()
    expect(p.locator("#problem")).to_contain_text("Sandbox approval cancelled")
    assert len(calls) == 1 and "experiments" not in vault["state"]["sessions"][0]
    run.click()
    expect(p.locator(".experiment-stdout")).to_contain_text("Paired cases = 4")
    assert "image_id" not in calls[1]
    p.get_by_text("report.txt ·", exact=False).first.click()
    expect(p.locator("#fields")).to_contain_text(UNTRUSTED)
    assert p.locator("#fields img").count() == 0
    expect(p.locator("#fields")).to_contain_text(hashlib.sha256(UNTRUSTED.encode()).hexdigest())
    assert p.evaluate("window.flushStudio()")
    p.reload()
    p.locator(".experiment-strip").click()
    replay = p.get_by_role("button", name="Replay exact run")
    replay.click()
    expect(p.locator(".experiment-verdict")).to_have_text("Replay matched")
    p.get_by_role("button",name="Add to notebook").click()
    expect(p.get_by_role("button",name="Added to notebook")).to_be_disabled()
    p.click("#close")
    p.get_by_role("button",name="View evidence").click()
    first, second = vault["state"]["sessions"][0]["experiments"]
    assert first["replayOf"] == second["id"] and first["match"] is True
    assert calls[2] == dict(calls[1], image_id=second["result"]["image_id"])
    replay.click()
    expect(p.locator(".experiment-verdict")).to_contain_text("stderr")
    p.get_by_role("button", name="Experiments", exact=True).last.click()
    expect(p.locator("#fields")).to_contain_text("Previous runs (3)")
    assert not errors, errors
    ctx.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        try:
            exercise(browser, Path(folder))
        finally:
            browser.close()
    print("Studio import, privacy, cancellation, artifact capture, restore, replay and mismatch passed.",
          "Docker" if REAL else "Simulated runner")
