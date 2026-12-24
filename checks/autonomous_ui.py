"""Exercise Studio selection, cancellation and persisted experiment history without a live provider."""
import json
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from roundtrip_ui import Client, ROOT, PRIVATE, STAMP
from live_review_ui import execute
from lab_access import issue


class LocalClient(Client):
    def bridge(self, req):
        if req["action"] == "computeProfiles":
            return dict(science=dict(image_id="sha256:123",packages=dict(numpy="2.1")),metal=None)
        if req["action"] != "autonomous":
            return super().bridge(req)
        self.calls.append(req)
        assert PRIVATE not in json.dumps(req)
        assert req["files"] == [{"name":"selected.json","content":"[3,7]"}]
        assert req["provider"] == "claude" and req["maxAttempts"] == 2
        assert req["criteria"] == dict(key="count",operator="eq",value=2)
        if len(self.calls_for("autonomous")) == 1:
            raise RuntimeError("Cancelled. No calls made.")
        script = """from pathlib import Path
import json
data=json.loads(Path('selected.json').read_text())
Path('output/result.json').write_text(json.dumps(dict(count=len(data))))
"""
        snap = dict(entrypoint="experiment.py",timeout=20,runtime="monty",
                    files=[dict(name="experiment.py",content=script),*req["files"]])
        first = execute(snap)
        replay = execute(dict(snap,image_id=first["image_id"]))
        return dict(result=first,replay=replay,snapshot=snap,provider="claude",
                    trajectory=[dict(attempt=1,code=script,plan="Count",result=first,issue="")],
                    match=True,passed=True,objective=req["objective"],elapsed=0.1,summary="count = 2")


def exercise(browser,folder):
    local = folder / "offline"
    shutil.copytree(ROOT/"desktop/offline",local)
    for f in ["desktop/continuation.js", *("static/"+name+".js" for name in
              ["delegation","markdown-it.min","katex.min","research-text","session-import"])]:
        shutil.copy(ROOT/f,local)
    db = folder/"lab.db"
    client = LocalClient(browser,(local/"index.html").as_uri(),db,issue(db,"lab","Lead","lead"),professor=True)
    p=client.page
    script = """from pathlib import Path
Path('output/selected.json').write_text('[3,7]')
Path('output/other.txt').write_text('Private notebook marker')
"""
    snap=dict(entrypoint="experiment.py",files=[dict(name="experiment.py",content=script)],runtime="monty",timeout=5)
    client.vault["state"]["sessions"][0]["experiments"]=[dict(id=str(uuid4()),name="Test",at=STAMP,
                                                             snapshot=snap,result=execute(snap))]
    client.reload()
    p.locator(".experiment-strip").click()
    client.control("Follow-up experiment")
    expect(p.get_by_role("checkbox",checked=True)).to_have_count(0)
    p.get_by_label("What should the agent test?").fill("Count the records")
    p.get_by_role("combobox",name="Agent",exact=True).select_option("claude")
    runtime=p.get_by_role("combobox",name="Local runtime",exact=True)
    runtime.select_option("metal")
    expect(p.locator("#fields")).to_contain_text("No compatible Metal device")
    expect(p.get_by_role("button",name="Start experiment")).to_be_disabled()
    runtime.select_option("science")
    expect(p.locator("#fields")).to_contain_text("numpy 2.1")
    expect(p.get_by_role("button",name="Start experiment")).to_be_enabled()
    runtime.select_option("monty")
    p.get_by_label("selected.json").check()
    p.locator(".auto-files .actions").filter(has_text="selected.json").get_by_text("Rename").first.click()
    p.get_by_label("Input filename").fill("data.json")
    p.get_by_role("button",name="Apply",exact=True).click()
    expect(p.get_by_label("data.json")).to_be_checked()
    p.locator(".auto-files .actions").filter(has_text="data.json").get_by_text("Rename").first.click()
    p.get_by_label("Input filename").fill("selected.json")
    p.get_by_role("button",name="Apply",exact=True).click()
    p.get_by_text("Success check",exact=False).first.click()
    p.get_by_label("Numeric JSON field").fill("count")
    p.get_by_label("Expected value").fill("2")
    client.control("Start experiment")
    expect(p.locator("#problem")).to_contain_text("Cancelled")
    assert len(client.vault["state"]["sessions"][0]["experiments"])==1
    client.control("Start experiment")
    expect(p.locator("#fields")).to_contain_text("Execution checks passed")
    client.reload()
    p.locator(".experiment-strip").click()
    expect(p.locator("#fields")).to_contain_text("count = 2")
    assert not client.errors,client.errors


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d, sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome")
        exercise(browser,Path(d))
        browser.close()
    print("Selective inputs, cancelled approval, autonomous receipt and reopening passed.")
