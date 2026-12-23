"""Delegate excerpts from two turns without sharing the original private conversation."""

import tempfile
import threading
from playwright.sync_api import expect, sync_playwright
from lab_access import issue
from server import make_server, tasks


def check(db, origin, browser):
    keys = [issue(db, "example", name, role) for name, role in
            [("Professor", "lead"), ("Alex", "researcher"), ("Jo", "researcher")]]

    def call(path="sessions", data=None, key=keys[0]):
        return tasks(db, "/api/" + path, data, "Bearer " + key, True)

    session = call("sessions", dict(title="Study", harness="codex", model="demo",
                                prompt="Check the control. Private budget note."))
    path = "sessions/" + str(session["id"]) + "/"
    runner = call(path + "key", {})["token"]
    job = call(path + "poll", {}, runner)["job"]
    plan = """## Next steps
1. **Survey papers** — find three papers.
   - Deliverable: Annotated bibliography
2. Compare methods and report sources.
3. Private budget note."""
    call(path + "finish", dict(lease=job["lease"], text=plan, done=True), runner)
    page = browser.new_page(viewport={"width": 375, "height": 860})
    page.set_default_timeout(5000)
    page.goto(origin + "/?view=sessions")
    page.fill("#token", keys[0])
    page.click("#login button")
    page.locator(".rs-user .research-text p").evaluate("""p => {
        const r = document.createRange();
        r.setStart(p.firstChild, 0);
        r.setEnd(p.firstChild, 18);
        const s = window.getSelection();
        s.removeAllRanges();
        s.addRange(r);
    }""")
    page.locator(".rs-user .rs-delegate").click()
    dialog = page.locator(".rs-delegation[open]")
    expect(dialog.locator(".rs-candidates input:checked")).to_have_count(1)
    dialog.locator("[name=source]").select_option("2")
    dialog.locator(".rs-candidates label").first.click()
    dialog.get_by_text("Review tasks", exact=True).click()
    cards = dialog.locator(".rs-task-card")
    expect(cards).to_have_count(2)
    expect(cards.first.locator("[name=brief]")).to_have_value("Check the control.")
    expect(cards.last.locator("[name=title]")).to_have_value("Survey papers")
    expect(cards.last.locator("[name=criteria]")).to_have_value("Annotated bibliography")
    members = {m["name"]: str(m["id"]) for m in call()["members"]}
    for card, name in ((cards.first, "Alex"), (cards.last, "Jo")):
        card.locator("[name=assignee_id]").select_option(members[name])
    cards.first.locator("[name=criteria]").fill("Confirm settings")
    dialog.get_by_text("Back", exact=True).click()
    dialog.get_by_text("Review tasks", exact=True).click()
    cards.last.get_by_text("Add context from another message").click()
    cards.last.locator("[name=context]").select_option("1")
    expect(cards.last.locator("[name=excerpt]")).to_have_value("Check the control. Private budget note.")
    cards.last.locator("[name=excerpt]").fill("Check the control.")
    cards.last.get_by_text("Append to brief").click()
    cards.first.get_by_text("Preview research.md").click()
    preview = cards.first.locator("pre").text_content()
    assert "Confirm settings" in preview
    assert dialog.evaluate("d => d.scrollWidth <= d.clientWidth")
    dialog.get_by_text("Publish 2 tasks", exact=True).click()
    expect(page.locator(".rs-side")).to_contain_text("Delegated · 2")
    expect(page.locator(".rs-progress")).to_have_count(2)
    expect(page.locator(".rs-progress").first).to_contain_text("Not taken")
    for i in (1, 2):
        share, = call(key=keys[i])["handoffs"]
        branch = call(f"handoffs/{share['id']}/continue",
                      dict(harness="claude", model="sonnet"), keys[i])
        brief, = branch["files"]
        assert "Private" not in brief["content"] and "Compare methods" not in brief["content"]
        if i == 1:
            assert brief["content"] == preview
        else:
            assert "Survey papers" in brief["content"] and "Check the control." in brief["content"]
    page.get_by_role("button", name="Sent by you").click()
    expect(page.locator(".rs-person")).to_have_count(2)
    share = call(key=keys[1])["handoffs"][0]
    call(f"handoffs/{share['id']}/progress", {"note": "Two sources left"}, keys[1])
    expect(page.locator(".rs-progress").filter(has_text="Alex")).to_contain_text("Two sources left")
    page.get_by_role("button", name="Original session").first.click()
    expect(page.locator(".rs-side")).to_contain_text("Two sources left")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.get_by_role("button", name="New research").click()
    form = page.locator(".rs-dialog[open]")
    form.locator("[name=title]").fill("Plan")
    form.locator("[name=prompt]").fill("Draft research plan")
    form.get_by_role("button", name="Start research").click()
    expect(page.locator(".rs-thread")).to_contain_text("Draft research plan")
    path = f"sessions/{call()['sessions'][0]['id']}/"
    runner = call(path + "key", {})["token"]
    job = call(path + "poll", {}, runner)["job"]
    plan = """# RSI research plan
**Objective:** Evaluate recursive improvement.
**Proposed timeframe:** January–December 2026.

## Task 1 — Latest arXiv papers
Search for preprints.

### Search keywords
- Autonomous AI research agents
- Meta-learning

**Deliverable:** 20–30 ranked preprints.

## Task 2 — Top-tier AI conference papers
| Venue | Focus |
| --- | --- |
| NeurIPS | Learning |

**Deliverable:** 15–20 reviewed papers.

## Task 3 — Industry engineering blogs
- OpenAI
- Anthropic

## Task 4 — Research taxonomy and evaluation
Classify results by level.

## Task 5 — Cross-source synthesis
- Significant breakthroughs
- Failure modes

**Central research question:** Can a system improve its capacity to improve?

## Progress and outstanding issues
- Research scope clarified
- Paper discovery and verification
"""
    call(path + "finish", dict(lease=job["lease"], text=plan, done=True), runner)
    page.locator(".rs-agent .rs-delegate").last.click()
    items = dialog.locator(".rs-candidates label")
    expect(items).to_have_count(5)
    for i in range(5):
        expect(items.nth(i)).to_contain_text(f"Task {i+1} —")
        items.nth(i).click()
    dialog.get_by_text("Review tasks", exact=True).click()
    expect(cards).to_have_count(5)
    briefs = [cards.nth(i).locator("[name=brief]").input_value() for i in range(5)]
    assert all("January–December" in b and "Paper discovery" not in b for b in briefs)
    assert "Autonomous AI research agents" in briefs[0] and "NeurIPS" not in briefs[0]
    assert "| NeurIPS |" in briefs[1] and "Anthropic" in briefs[2]
    assert "Failure modes" in briefs[4] and "Central research question" in briefs[4]
    expect(cards.first.locator("[name=criteria]")).to_have_value("20–30 ranked preprints.")
    # All three searches must be accepted before the taxonomy can start.
    # The final report waits on the taxonomy. Check both presets and cycle prevention.
    order = dialog.locator(".rs-order")
    option = dialog.locator(".rs-synthesis-option input")
    expect(option).not_to_be_checked()
    option.check()
    expect(order).to_contain_text("5 ready now")
    order.get_by_text("One at a time").click()
    expect(order).to_contain_text("1 ready now · 4 waiting")
    order.get_by_text("All in parallel").click()
    stages = order.locator("details")
    for task_no, prerequisite in ((4, 1), (4, 2), (4, 3), (5, 4)):
        stage = stages.nth(task_no - 1)
        stage.locator("summary").click()
        stage.locator(f'input[value="{prerequisite}"]').check()
        stage.locator("summary").click()
    stages.first.locator("summary").click()
    expect(stages.first.locator('input[value="5"]')).to_be_disabled()
    expect(order).to_contain_text("3 ready now · 2 waiting")
    assert dialog.evaluate("d => d.scrollWidth <= d.clientWidth")
    for i in range(5):
        cards.nth(i).locator("[name=assignee_id]").select_option(members["Jo" if i == 3 else "Alex"])
    dialog.get_by_text("Back", exact=True).click()
    dialog.get_by_text("Review tasks", exact=True).click()
    expect(order).to_contain_text("3 ready now · 2 waiting")
    expect(option).to_be_checked()
    dialog.get_by_text("Publish 5 tasks").click()
    expect(page.locator(".rs-execution .rs-task-node")).to_have_count(5)
    expect(page.locator(".rs-side")).to_contain_text("Delegated · 5")
    expect(page.locator(".rs-side .rs-wait")).to_have_count(2)

    def inbox(user):
        peer = browser.new_page(viewport={"width": 390, "height": 844})
        peer.set_default_timeout(10000)
        peer.goto(origin + "/?view=sessions")
        peer.fill("#token", user)
        peer.click("#login button")
        peer.get_by_role("button", name="Shared with me").click()
        return peer

    def press(view, label):
        view.get_by_role("button", name=label, exact=True).click()

    alex = inbox(keys[1])
    jo = inbox(keys[2])
    taxonomy = jo.locator(".rs-card").filter(has_text="Research taxonomy and evaluation")
    expect(taxonomy.get_by_text("Waiting for prerequisites")).to_be_disabled()
    assert "Latest arXiv papers" not in taxonomy.inner_text()
    press(taxonomy, "View checkpoint")
    opened = jo.locator(".rs-dialog[open]")
    expect(opened.get_by_text("Waiting for prerequisites")).to_be_disabled()
    expect(opened).to_contain_text("3 of 3 pending")

    def submit_and_accept(peer, number, audience, summary):
        press(peer, "Submit contribution")
        peer.locator('.rs-dialog[open] [name="summary"]').fill(
            f"Private submission for task {number} with internal notes"
        )
        press(peer, "Submit for review")
        expect(peer.locator(".rs-side")).to_contain_text("In review")
        page.evaluate("refresh(true)")
        press(page, "Review contribution")
        expect(form).to_contain_text(f"Private submission for task {number}")
        release = form.locator("[name=shared_summary]")
        if audience:
            expect(form.locator(".rs-gate")).to_contain_text(audience)
            expect(release).to_have_value("")
            if summary:
                release.fill(summary)
        else:
            expect(release).to_have_count(0)
        press(form, "Accept contribution")
        expect(form).to_have_count(0)

    def open_evidence(peer):
        expect(peer.locator(".rs-side")).to_contain_text("prerequisites.md")
        press(peer, "prerequisites.md")
        editor = peer.locator('.rs-dialog[open]')
        contents = editor.locator('[name="content"]').input_value()
        assert "Private submission" not in contents
        assert peer.evaluate("document.documentElement.scrollWidth <= innerWidth")
        press(editor, "Cancel")
        return contents

    summaries = [
        "Three studies met the inclusion criteria.",
        "",  # Share acceptance status without a summary.
        "The industry report describes one replication.",
    ]
    for number, summary in enumerate(summaries, 1):
        if number > 1:
            press(alex, "Shared with me")
        card = alex.locator(".rs-card").filter(has_text=f"Task {number} —")
        press(card, "Continue research")
        press(alex, "Start branch")
        expect(alex.locator(".rs-side")).to_contain_text(f"Task {number} —")
        submit_and_accept(alex, number, "Jo", summary)
        jo.evaluate("refresh(true)")
        if number < 3:
            expect(page.locator(".rs-side .rs-wait")).to_have_count(2)
            expect(opened).to_contain_text(f"{3-number} of 3 pending")
            expect(opened.get_by_text("Waiting for prerequisites")).to_be_disabled()
            expect(opened.get_by_text("Continue research", exact=True)).to_have_count(0)
            assert "Private submission" not in opened.text_content()

    expect(page.locator(".rs-side .rs-wait")).to_have_count(1)
    expect(opened).to_contain_text("Ready to start")
    assert "Private submission" not in opened.text_content()
    press(opened, "Continue research")
    press(jo, "Start branch")
    frozen = open_evidence(jo)
    assert summaries[0] in frozen and summaries[2] in frozen
    assert frozen.count("Accepted without a shared summary.") == 1

    press(alex, "Shared with me")
    synthesis = alex.locator(".rs-card").filter(has_text="Cross-source synthesis")
    expect(synthesis.get_by_text("Waiting for prerequisites")).to_be_disabled()
    final_summary = "The studies fall into two evaluation categories."
    submit_and_accept(jo, 4, "Alex", final_summary)
    expect(page.locator(".rs-side .rs-wait")).to_have_count(0)
    alex.evaluate("refresh(true)")
    expect(synthesis).to_contain_text("Ready to start")
    press(synthesis, "Continue research")
    press(alex, "Start branch")
    final = open_evidence(alex)
    assert final_summary in final and summaries[0] not in final and summaries[2] not in final
    print("Three approvals unlock task 4, then task 4 unlocks task 5. Only direct releases travel.")
    assert not call(path + "poll", {}, runner).get("job")
    submit_and_accept(alex, 5, None, None)
    job = call(path + "poll", {}, runner)["job"]
    for number in range(1, 6):
        assert f"Private submission for task {number} with internal notes" in job["prompt"]
    assert "Private budget note" not in job["prompt"]
    report = "## Evidence review\n\nFive tasks complete. Independent replication remains open."
    call(path + "finish", dict(lease=job["lease"], text=report, done=True), runner)
    page.evaluate("refresh(true)")
    press(page, "View report")
    report_dialog = page.get_by_role("dialog", name="Final synthesis")
    expect(report_dialog).to_contain_text("Independent replication remains open.")
    expect(report_dialog).to_contain_text("Accepted sources")
    with page.expect_download() as download:
        press(report_dialog, "Download Markdown")
    assert download.value.path().read_text() == report
    assert not call(path + "poll", {}, runner).get("job")
    print("Five approvals triggered one synthesis turn and the owner opened the report.")
    jo.close()
    alex.close()
    print("Dependency selection, acceptance, live unlock and selective evidence release passed.")
    print("Five task sections preserved. Sender tracking and contributor updates passed.")
    print("Selected passage, two sources, recipient previews and two isolated branches passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        db = tmp + "/test.db"
        with make_server(0, db, True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel="chrome")
            try:
                check(db, f"http://127.0.0.1:{srv.server_port}", browser)
            finally:
                browser.close()
                srv.shutdown()
