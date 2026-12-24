"""Run one private, multi-account problem from posting through acceptance in Chrome."""
import tempfile
import threading
from fractions import Fraction
from playwright.sync_api import expect, sync_playwright
from lab_access import issue
from server import make_server

MEMBERS = [('Professor', 'lead'), ('Student', 'researcher'), ('Collaborator', 'researcher'),
           ('Reviewer A', 'researcher'), ('Reviewer B', 'researcher')]


def exercise(browser, origin, tokens, assisted=None, capture=None):
    errors = []
    pages = []
    for i, token in enumerate(tokens):
        p = browser.new_page(viewport={'width': 375 if i == 1 else 1280, 'height': 840})
        pages.append(p)
        p.on('pageerror', lambda exc: errors.append(str(exc)))
        p.set_default_timeout(10000)
        p.goto(origin + '/dashboard.html')
        p.locator('.problem-link').click()
        p.fill('#token', token)
        p.click('#login')
        expect(p.locator('#workspace')).to_be_visible()
        expect(p.locator('#welcome')).not_to_be_visible()
        assert token not in p.evaluate('JSON.stringify([localStorage,sessionStorage,location.href])')
    lead, student, colleague, first, second = pages

    def save(p, kind, **fields):
        form = p.locator('#' + kind + '-form')
        for name, value in fields.items():
            field = form.locator('[name="' + name + '"]')
            if isinstance(value, bool):
                field.set_checked(value)
            elif field.evaluate('el=>el.tagName') == 'SELECT':
                field.select_option(value)
            else:
                field.fill(value)
        with p.expect_response(lambda r: '/api/problems' in r.url and r.request.method == 'POST') as result:
            form.locator('button[type=submit]').click()
        response = result.value
        assert response.ok, (kind, response.status, response.text()[:160])
        expect(form).not_to_be_visible()
        return response.json()

    lead.click('#new-problem')
    problem = save(lead, 'problem', title='Did the handoff reduce step errors?',
                   description='H0 has 9 errors in 12 steps. K has 7 in 12. Estimate K minus H0.',
                   criteria='Show the signed change in percentage points.\nExplain one limitation.',
                   reviewers='2', requireReproduction=True)
    pid = problem['id']
    assert lead.url.endswith('#' + pid)

    def refresh(p):
        with p.expect_response(lambda r: r.url == origin + '/api/problems'):
            p.click('#refresh')
        p.locator('#list').get_by_text(problem['title'], exact=True).first.click()
        expect(p.locator('#detail')).to_contain_text('H0 has 9')

    def action(p, name):
        p.get_by_role('button', name=name, exact=True).first.click()

    refresh(student)
    student.click('#submit-solution')
    human = save(student, 'solution', approach='Subtract the counts, then divide by twelve.',
                 findings='K had 16.67 percentage points fewer errors. Steps may be dependent.',
                 evidence='100 × (7 − 9) / 12 = −16.67 percentage points.')
    solution = human['solutions'][0]
    assert solution['method'] == 'human'
    target = origin + '/api/problems/' + pid + '/' + solution['id']
    refresh(colleague)
    colleague.click('#submit-solution')
    colleague.select_option('[name=method]', 'assisted')
    both = save(colleague, 'solution', aiTool='Claude Code' if assisted else 'Test assistant',
                approach='Compute the rates separately.', findings=assisted or 'The difference is -16.67 pp.',
                evidence='7/12 = 58.33%, 9/12 = 75%. This proves a general effect.')
    assert len(both['solutions']) == 2

    def denied(i, path, **fields):
        r = pages[i].request.post(target + '/' + path, data=dict(revision=1, **fields),
                                  headers={'Authorization': 'Bearer ' + tokens[i]})
        assert r.status == (403 if path == 'review' else 409), (path, r.status, r.text()[:150])

    for i in (0, 1, 2):
        denied(i, 'review', checks=[True, True], comment='Conflict', reproduction='none', conflictFree=True)
    denied(0, 'accept', comment='Premature')
    diff = 100 * (Fraction(7, 12) - Fraction(9, 12))
    assert round(float(diff), 2) == -16.67
    for i, p in enumerate((first, second)):
        refresh(p)
        action(p, 'Review solution')
        for box in p.locator('#review-form input[type=checkbox]').all():
            box.check()
        fields = {} if i else dict(reproduction='passed', reproductionEvidence=f'Exact fractions give {diff} pp.')
        reviewed = save(p, 'review', comment='Checked the arithmetic and dependence caveat.', **fields)
        state = next(s for s in reviewed['solutions'] if s['id'] == solution['id'])
        assert state['status'] == ('ready' if i else 'review'), state['status']
        if not i:
            denied(0, 'accept', comment='One review missing')
    action(second, 'Challenge')
    save(second, 'challenge', comment='Does rounding change the conclusion?')
    denied(0, 'accept', comment='Unresolved challenge')
    refresh(lead)
    action(lead, 'Resolve')
    save(lead, 'resolve', uphold='no', comment='The exact difference is minus 50/3 pp. The sign is unchanged.')
    action(lead, 'Accept solution')
    result = save(lead, 'accept', comment='Accepted as a descriptive result only.')
    accepted = next(s for s in result['solutions'] if s['id'] == solution['id'])
    assert accepted['status'] == 'accepted' and len(accepted['reviews']) == 2
    # A planted overclaim on the competing answer requires a fresh revision.
    refresh(first)
    alternative = both['solutions'][1]['id']
    other = first.locator(f'article[data-solution="{alternative}"]')
    other.get_by_role('button', name='Review solution').click()
    first.locator('[name=checks]').first.check()
    failed = save(first, 'review', conflictFree=True,
                  comment='The sample cannot prove a general effect. Remove that claim.')
    assert failed['solutions'][1]['status'] == 'changes'
    refresh(colleague)
    action(colleague, 'Revise')
    revised = save(colleague, 'solution', evidence='7/12 = 58.33%, 9/12 = 75%. Small sample only.',
                   findings='K minus H0 is −16.67 pp. These steps may be dependent.')
    new = revised['solutions'][1]
    assert new['revision'] == 2 and new['status'] == 'review' and not new['reviews']
    assert new['history'][0]['reviews'][0]['checks'] == [True, False]
    assert revised['solutions'][0]['status'] == 'accepted'
    refresh(student)
    expect(student.locator('#detail')).to_contain_text('Accepted')
    for p in (student, lead):
        assert p.evaluate('document.documentElement.scrollWidth <= innerWidth')
        if capture:
            p.screenshot(path=capture + str(p.viewport_size['width']) + '.png', full_page=True)
    student.click('#logout')
    expect(student.locator('#workspace')).not_to_be_visible()
    assert not errors, errors
    for p in pages:
        p.context.close()
    print('Passed: two submissions, conflict checks, quorum, replay evidence, challenge and acceptance.')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        db = folder + '/test.db'
        with make_server(0, db, True) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            browser = pw.chromium.launch(channel='chrome')
            try:
                exercise(browser, f'http://127.0.0.1:{srv.server_port}',
                         [issue(db, 'pilot', n, r) for n, r in MEMBERS])
            finally:
                browser.close()
                srv.shutdown()
