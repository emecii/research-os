"""Exercise the private Studio handoff with three isolated accounts, a real
temporary lab and real Monty. Provider calls and native storage are fixtures.
"""
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from uuid import uuid4
from playwright.sync_api import expect, sync_playwright
from roundtrip_ui import Client, ROOT, PRIVATE, SENT, STAMP, FINDING
from lab_access import issue


def execute(payload):
    proc = subprocess.run([sys.executable, "-IB", ROOT/"desktop/experiment_turn.py"],
                          input=json.dumps(payload), text=True, capture_output=True, check=True, timeout=15)
    return json.loads(proc.stdout)["result"]


class Reviewer(Client):
    def bridge(self, req):
        if req["action"]=="delegations" and req["op"]=="refresh":
            return self.api()
        if req["action"] == "approveWorkflow":
            self.payload = {k: v for k, v in req.items() if k != "action"}
            assert set(self.payload)=={"files","entrypoint","timeout","runtime"}
            self.runs = 0
            return "grant"
        if req["action"] == "workflowRun":
            self.runs += 1
            assert self.runs<=2 and req["token"]=="grant"
            result=execute(self.payload)
            self.payload["image_id"]=result["image_id"]
            return result
        if req["action"] == "endWorkflow":
            assert self.runs==2
            return True
        return super().bridge(req)


def exercise(browser, folder):
    local = folder / "offline"
    shutil.copytree(ROOT / "desktop/offline", local)
    for f in ["desktop/continuation.js", *("static/"+name+".js" for name in
              ["delegation","markdown-it.min","katex.min","research-text","session-import"])]:
        shutil.copy(ROOT/f, local)
    url = (local / "index.html").as_uri()
    db = folder / "board.db"
    prof = Reviewer(browser, url, db, issue(db, "lab", "Professor", "lead"), professor=True)
    student = Reviewer(browser, url, db, issue(db, "lab", "Student", "researcher"))
    observer = Client(browser, url, db, issue(db, "lab", "Other lead", "lead"))
    p,s=prof.page,student.page
    script = "from pathlib import Path\nPath('output/report.txt').write_text('21')"
    snapshot = dict(files=[dict(name="experiment.py",content=script)],runtime="monty",entrypoint="experiment.py",timeout=10)
    rec = dict(id=str(uuid4()),name=PRIVATE,objective=PRIVATE,snapshot=snapshot,result=execute(snapshot),at=STAMP,
               privateContext=PRIVATE,summary=PRIVATE,steps=[])
    prof.vault["state"]["sessions"][0]["experiments"]=[rec]
    p.add_init_script("""const initialInterval=window.setInterval;
        window.setInterval=(fn,ms,...rest)=>{
          if (ms===10000 && fn.name==="refreshInbox") window.checkLiveInbox=fn;
          return initialInterval(fn,ms,...rest);
        }""")
    prof.reload()
    p.locator(".experiment-strip").click()
    prof.control("Request review")
    p.get_by_label("What should the recipient check?").fill(SENT)
    prof.control("Send to lab member")
    prof.control("Send private task")
    expect(p.locator("#problem")).to_contain_text("Choose a reviewer")
    assert not prof.api()["tasks"]
    p.get_by_label("Reviewer",exact=True).select_option(str(student.me))
    p.get_by_label("Preferred agent").select_option("claude")
    prof.control("Send private task")
    expect(p.locator(".task-status.open")).to_have_count(1)
    item,=student.api()["tasks"]
    assert not observer.api()["tasks"]
    context=json.loads(item["context"])
    assert set(context)=={"name","format","files","timeout","entrypoint","expected"}
    assert all(x not in json.dumps(item) for x in (prof.notebook,prof.thread,PRIVATE))
    title=item["title"]
    s.click("#inbox")
    student.task("open",title)
    student.control("Claim task")
    student.task("running",title)
    student.control("Verify locally")
    expect(s.locator("#fields")).to_contain_text(script)
    student.control("Review verification plan")
    student.control("Run & verify")
    expect(s.get_by_label("Evidence and limitations")).to_have_value(re.compile("Pass · Saved result"))
    assert not prof.api()["tasks"][0]["findings"]
    student.control("Review with Claude Code")
    student.control("Run once")
    expect(s.get_by_label("Findings")).to_have_value(FINDING)
    assert "Local replay" in student.calls_for("contribute")[0]["prompt"]
    assert "SHA-256" in s.get_by_label("Evidence and limitations").input_value()
    student.control("Submit for review")
    expect(s.locator(".task-status.review")).to_have_count(1)
    p.bring_to_front()
    p.evaluate("window.checkLiveInbox()")
    prof.task("review",title)
    p.get_by_label("Revision request").fill("Draft still in progress")
    p.evaluate("window.checkLiveInbox()")
    expect(p.get_by_label("Revision request")).to_have_value("Draft still in progress")
    p.get_by_label("Revision request").fill("")
    prof.control("Accept result")
    expect(p.locator(".task-status.accepted")).to_have_count(1)
    assert not observer.api()["tasks"]
    prof.reload()
    expect(p.locator("#messages")).to_contain_text("Accepted · ready for Codex")
    assert not prof.errors and not student.errors, (prof.errors,student.errors)
    for c in [student,prof,observer]:
        c.ctx.close()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d,sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome")
        try:
            exercise(browser,Path(d))
        finally:
            browser.close()
    print("Private dispatch, reviewer isolation, local Monty replay, agent review and return passed.")
