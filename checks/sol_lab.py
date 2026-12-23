"""Run with PYTHONPATH=. python checks/sol_lab.py from the repo root.

Requires Chrome, Playwright, Docker and the already cached sandbox image.
Two synthetic lab members use real UI flows and a real local Docker runner.
"""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from experiments import sha
from lab_access import issue
from sandbox_run import IMAGE
from server import make_server

DESIGN = {"seed": 20261223, "trials": 2000, "n": 51, "outlier": 15}
SCRIPT = '''import json
import random
from pathlib import Path
from statistics import mean, median

design = json.loads(Path("design.json").read_text())
trials = design["trials"]
size = design["n"]
rng = random.Random(design["seed"])
samples = [[rng.gauss(0, 1) for _ in range(size)] for _ in range(trials)]
rows = ["replaced,fraction,mean_mae,median_mae"]
for replaced in (0, 1, 5, 10):
    data = [([design["outlier"]] * replaced) + row[replaced:] for row in samples]
    errors = [mean(abs(estimator(row)) for row in data) for estimator in (mean, median)]
    rows.append(f"{replaced},{replaced / size:.6f},{errors[0]:.6f},{errors[1]:.6f}")
csv = "\\n".join(rows) + "\\n"
Path("output/robustness.csv").write_text(csv)
print(csv, end="")
'''
QUESTION = "When does the median beat the mean at estimating the clean N(0,1) center?"
CRITERIA = "Use paired seeded trials, report mean absolute error, and reproduce the experiment."


def press(page, label):
    page.get_by_role("button", name=label, exact=True).click()


def fill(page, field, value):
    page.locator(f"dialog[open] [name={field}]").fill(value)


def check_file(page, name):
    page.locator(f'dialog[open] [name=files][value="{name}"]').check()


def add_file(page, name, content):
    press(page, "Add file")
    fill(page, "name", name)
    fill(page, "content", content)
    press(page, "Save file")
    expect(page.locator(".rs-side")).to_contain_text(name)


def login(browser, origin, token, width, errors):
    page = browser.new_page(viewport={"width": width, "height": 900})
    page.set_default_timeout(10000)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(origin + "/?view=sessions")
    page.fill("#token", token)
    page.click("#login button")
    return page


def run_local(origin, root, session, key):
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(root / "agent.pyz"),
            "--url",
            origin,
            "--session",
            session,
            "--harness",
            "custom",
            "--model",
            "local-cpu",
            "--executable",
            "/usr/bin/false",
            "--allow-external",
            "--allow-experiments",
            "--limit",
            "1",
        ],
        cwd=root,
        check=True,
        timeout=60,
        env={**os.environ, "RESEARCH_OS_TOKEN": key},
    )


def exercise(db, origin, browser, root):
    lead = issue(db, "robustness", "Professor Rivera", "lead")
    researcher = issue(db, "robustness", "Researcher Lin", "researcher")
    errors = []
    professor = login(browser, origin, lead, 1320, errors)
    press(professor, "New research")
    fill(professor, "title", QUESTION)
    press(professor, "Start research")
    add_file(professor, "design.json", json.dumps(DESIGN))
    add_file(professor, "private-note.txt", "Synthetic private annotation")
    press(professor, "Delegate")
    fill(professor, "title", "Compare location estimators under contamination")
    fill(professor, "criteria", CRITERIA)
    check_file(professor, "design.json")
    press(professor, "Generate brief")
    expect(professor.locator("dialog[open]")).not_to_contain_text("private-note.txt")
    assignee = professor.get_by_role("option", name="Researcher Lin", exact=False)
    professor.get_by_label("Assign to").select_option(assignee.get_attribute("value"))
    press(professor, "Publish task")
    expect(professor.locator(".rs-side")).to_contain_text("Delegated")

    lab = login(browser, origin, researcher, 390, errors)
    press(lab, "Shared with me")
    press(lab, "Continue research")
    expect(lab.locator("dialog[open] [name=harness]")).to_be_visible()
    lab.locator("dialog[open] [name=harness]").select_option("custom")
    fill(lab, "model", "local-cpu")
    press(lab, "Start branch")
    expect(lab.locator(".rs-side")).to_contain_text("design.json")
    expect(lab.locator(".rs-side")).not_to_contain_text("private-note.txt")

    press(lab, "Set up experiments")
    lab.locator(".session-pair input[placeholder]").fill("/usr/bin/false")
    command = lab.locator(".session-pair .stack > code").inner_text()
    assert "--allow-experiments" in command
    if "--allow-external" in command:
        print("Observed terminal setup couples Docker runs to external execution.", flush=True)
    args = shlex.split(command)
    session = args[args.index("--session") + 1]
    press(lab, "Generate session key")
    field = lab.get_by_label("Private runner key")
    expect(field).to_be_visible()
    key = field.input_value()
    assert key and key not in command
    with lab.expect_download() as download:
        lab.get_by_role("link", name="Download agent.pyz").click()
    download.value.save_as(root / "agent.pyz")
    press(lab, "Done")

    press(lab, "New run")
    lab.get_by_label("Python script").fill(SCRIPT)
    check_file(lab, "design.json")
    press(lab, "Queue experiment")
    expect(lab.locator(".exp-card")).to_contain_text("Queued")
    lab.get_by_text("Run #1 · Queued").click()
    details = lab.locator(".exp-dialog[open]")
    expect(details.get_by_text("Queued", exact=True)).to_be_visible()
    input_preview = details.locator("details").filter(has_text="Input · design.json")
    input_preview.locator("summary").click()
    run_local(origin, root, session, key)
    expect(lab.get_by_text("Run #1 · Completed")).to_be_attached(timeout=10000)
    expect(details.get_by_text("Completed", exact=True)).to_be_visible(timeout=10000)
    expect(input_preview).to_have_attribute("open", "")
    with lab.expect_download() as download:
        press(lab, "Download run record")
    receipt = json.loads(download.value.path().read_text())
    assert receipt["inputs"] == [{"name": "design.json", "content": json.dumps(DESIGN)}]
    results = receipt["result"]
    artifact = results["files"][0]
    assert results["exit_code"] == 0 and results["image_digest"] == IMAGE
    assert sha(artifact["content"]) == artifact["sha256"]
    clean, one, five, ten = [
        tuple(map(float, row.split(",")[2:]))
        for row in artifact["content"].splitlines()[1:]
    ]
    assert clean[0] < clean[1] and all(mean > median for mean, median in (one, five, ten))
    print(artifact["content"], flush=True)
    print(f'{results["platform"]} {artifact["sha256"]}', flush=True)
    frozen_inputs = lab.get_by_label("Include frozen inputs in the manifest")
    expect(frozen_inputs).not_to_be_checked()
    press(lab, "Add to workspace")
    press(lab, "run-1.json")
    manifest = json.loads(lab.locator("dialog[open] [name=content]").input_value())
    assert "inputs" not in manifest
    press(lab, "Cancel")
    press(lab, "design.json")
    fill(lab, "content", json.dumps({**DESIGN, "outlier": 30}))
    press(lab, "Save file")
    lab.get_by_text("Run #1 · Completed").click()
    press(lab, "Reproduce run")
    run_local(origin, root, session, key)
    lab.get_by_text("Run #2 · Completed").click()
    expect(lab.locator("dialog[open]")).to_contain_text("Results match the original run.")
    with lab.expect_download() as replay_download:
        press(lab, "Download run record")
    replay = json.loads(replay_download.value.path().read_text())
    assert replay["inputs"] == receipt["inputs"] and replay["script"] == SCRIPT
    expect(frozen_inputs).not_to_be_checked()
    frozen_inputs.check()
    press(lab, "Add to workspace")

    name = "run-2-robustness.csv"
    expect(lab.locator(".rs-side")).to_contain_text(name)
    manifest_name = "run-2.json"
    press(lab, manifest_name)
    manifest = json.loads(lab.locator("dialog[open] [name=content]").input_value())
    assert manifest["inputs"] == receipt["inputs"]
    press(lab, "Cancel")
    press(lab, "Submit contribution")
    fill(
        lab,
        "summary",
        f"Mean wins with no replacement ({clean[0]:.4f} vs {clean[1]:.4f} MAE). "
        f"Median wins with 1, 5, and 10 of 51 replacements. At 10, MAE is "
        f"{ten[1]:.4f} vs {ten[0]:.4f}. The same snapshot replay matched. "
        "This comparison assumes positive fixed outliers and Gaussian clean data.",
    )
    for evidence in (name, manifest_name, "run-2.py"):
        check_file(lab, evidence)
    press(lab, "Submit for review")
    expect(lab.locator(".rs-side")).to_contain_text("In review")

    professor.reload()
    press(professor, "Review contribution")
    expect(professor.locator("dialog[open]")).to_contain_text("Median wins")
    fill(professor, "note", "Accepted for the specified Gaussian contamination model.")
    press(professor, "Accept contribution")
    for evidence in (name, manifest_name, "run-2.py"):
        expect(professor.locator(".rs-side")).to_contain_text("contribution-1-" + evidence)
    lab.reload()
    expect(lab.locator(".rs-side")).to_contain_text("Accepted")
    assert lab.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors, errors
    print("Two-role experiment, replay, evidence handoff and acceptance passed.")


if __name__ == "__main__":
    subprocess.run(
        ["docker", "image", "inspect", IMAGE], check=True, stdout=subprocess.DEVNULL
    )
    with tempfile.TemporaryDirectory() as temp, sync_playwright() as playwright:
        root = Path(temp)
        db = root / "lab.db"
        with make_server(0, db, True) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            browser = playwright.chromium.launch(channel="chrome")
            try:
                exercise(db, f"http://127.0.0.1:{server.server_port}", browser, root)
            finally:
                browser.close()
                server.shutdown()
