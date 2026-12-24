"""Two local notebook contexts with isolated storage and real Monty calls.
Pass an optional Studio export to check an existing receipt instead of the sample.
"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def run(bundle, source, runtime="monty"):
    with tempfile.TemporaryDirectory() as d, sync_playwright() as pw:
        local = Path(d) / "offline"
        shutil.copytree(ROOT / "desktop/offline", local)
        for f in ["desktop/continuation.js", *("static/"+name+".js" for name in
                  ["delegation","markdown-it.min","katex.min","research-text","session-import"])]:
            shutil.copy(ROOT/f, local)
        browser = pw.chromium.launch(channel="chrome")
        errors = []
        for person in range(2):
            ctx = browser.new_context(viewport={"width":1024,"height":745})
            page = ctx.new_page()
            page.set_default_timeout(7000)
            vault = dict(revision=0,state=None)
            grant = {}
            sent = []

            def bridge(req):
                op = req.pop("action")
                if op == "load":
                    return vault
                if op == "save":
                    assert req["revision"] == vault["revision"]
                    vault.update(revision=req["revision"]+1,state=req["state"])
                    return dict(revision=vault["revision"])
                if op == "computeProfiles":
                    return json.loads(subprocess.check_output(
                        [sys.executable,"-IB",bundle/"compute_profiles.py"],timeout=15))
                if op == "approveWorkflow":
                    assert not grant and req["runtime"]==runtime
                    assert set(req)=={"entrypoint","timeout","runtime","files"}
                    grant.update(request=req,count=0)
                    return "test-grant"
                if op == "workflowRun":
                    assert req=={"token":"test-grant"} and grant["count"]<2
                    grant["count"]+=1
                    out = subprocess.run([sys.executable,"-I","-B",bundle/"experiment_turn.py"],
                        input=json.dumps(grant["request"]),capture_output=True,text=True,check=True,timeout=25)
                    r = json.loads(out.stdout)
                    assert "result" in r, r
                    grant["request"]["image_id"]=r["result"]["image_id"]
                    return r["result"]
                if op == "endWorkflow":
                    assert grant["count"]==2
                    return True
                if op == "exportExperiment":
                    session=next(s for s in vault["state"]["sessions"] if s["id"]==req["notebook"])
                    rec=next(e for e in session["experiments"] if e["id"]==req["id"])
                    sent.append(dict(**rec["snapshot"],name=rec["name"],handoff=dict(brief=req["brief"]),
                                     record={k:v for k,v in rec.items() if k!="snapshot"}))
                    return True
                raise AssertionError(op)

            page.on("pageerror",lambda e:errors.append(str(e)))
            page.on("request",lambda req: errors.append(req.url) if not req.url.startswith("file:") else None)
            page.expose_function("studioBridge",bridge)
            page.add_init_script("window.webkit={messageHandlers:{studio:{postMessage:r=>window.studioBridge(r)}}}")
            page.goto((local/"index.html").as_uri())
            page.fill("#draft","PRIVATE_NOTE_DO_NOT_EXPORT")
            page.click("#note")
            page.click("#experiments")
            if source:
                page.locator("#experiment-file").set_input_files(dict(name="review.json",
                    mimeType="application/json",buffer=json.dumps(source).encode()))
                expect(page.get_by_label("Experiment name")).to_have_value(source["name"])
            if person:
                expect(page.locator("#handoff-notice")).to_be_visible()
            btn=lambda n: page.get_by_role("button",name=n,exact=True)
            btn("Plan & verify").click()
            expect(page.locator(".flow-steps li")).to_have_count(5)
            assert not grant
            btn("Run & verify").click()
            try:
                expect(page.locator("#sheet-title")).to_have_text("Research synthesis")
            except AssertionError:
                print(errors,page.locator("#problem").inner_text()[:200])
                raise
            rec=vault["state"]["sessions"][0]["experiments"][0]
            assert rec["verdict"]["ok"],rec["verdict"]["checks"]
            assert all(s["status"]=="complete" for s in rec["steps"])
            assert rec["result"]["runtime"]==runtime
            if runtime=="monty":
                assert rec["result"]["image_id"]=="monty:1.7.0"
            elif runtime=="metal":
                expect(page.locator(".experiment-report")).to_contain_text(rec["result"]["device"])
            elif runtime=="science":
                assert rec["result"]["packages"]
                expect(page.locator(".experiment-report")).to_contain_text("Scientific Python")
            if person:
                assert any(c["label"]=="Saved result" and c["ok"] for c in rec["verdict"]["checks"])
            btn("Add to notebook").click()
            expect(btn("Added to notebook")).to_be_disabled()
            page.reload()
            page.locator(".experiment-strip").click()
            btn("Request review").click()
            btn("Save handoff…").click()
            expect(page.locator("#sheet-title")).to_have_text("Research synthesis")
            source=sent[0]
            assert "PRIVATE_NOTE_DO_NOT_EXPORT" not in json.dumps(source)
            assert not errors,errors
            print("Notebook",person+1,rec["verdict"]["summary"])
            ctx.close()
        browser.close()


if __name__=="__main__":
    if sys.argv[1:]==["--metal"]:
        run(ROOT/"desktop",dict(name="Metal smoke",entrypoint="operation.json",files=[
            dict(name="operation.json",content=json.dumps(dict(operation="subtract",a=[5,7],b=[1,3])))]),"metal")
    elif sys.argv[1:]==["--science"]:
        run(ROOT/"desktop",dict(name="Scientific smoke",files=[
            dict(name="experiment.py",content="import numpy as np\nprint(float(np.mean([1, 5])))")]),"science")
    else:
        run(ROOT/"desktop",json.loads(Path(sys.argv[1]).read_text()) if len(sys.argv)>1 else None)
