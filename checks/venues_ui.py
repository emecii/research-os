"""Run in the built offline view. No credentials, network, account or external app."""
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from datetime import datetime, timezone
import json
root=Path(__file__).resolve().parents[1]
with sync_playwright() as pw:
    b=pw.chromium.launch(channel="chrome")
    p=b.new_page(viewport={"width":1100,"height":860})
    errors=[]
    p.on("pageerror",lambda err:errors.append(str(err)))
    p.on("request",lambda req:errors.append(req.url) if not req.url.startswith("file:") else None)
    p.clock.set_fixed_time(datetime(2026,12,27,tzinfo=timezone.utc))
    p.add_init_script("""window.calls=[];window.webkit={messageHandlers:{studio:{postMessage:async r=>{
        calls.push(r);
        if(r.action==='load')return {state:null,revision:0};
        if(r.action==='save')return {revision:r.revision+1};
        if(r.action==='conferenceCalendar')return {catalog:'[]'};
        return {};
    }}}};""")
    p.goto((root/'.runs/Research OS.app/Contents/Resources/offline/index.html').as_uri())
    p.set_default_timeout(4500)
    p.locator('#draft').fill('Private unfinished draft')
    p.locator('#venues').click()
    expect(p.locator('.venue-card').first).to_contain_text('ICML 2027')
    assert p.evaluate('Venues.instant("2027-01-14 23:59:59","AoE")===Date.parse("2027-01-15T11:59:59Z")')
    assert p.evaluate('Object.keys(VenueIndex.papers).length')>9800
    p.locator('.venue-tools select').select_option('Related to this notebook')
    expect(p.locator('.venue-browser [role=status]')).to_contain_text('No title matches')
    hits=p.evaluate("""Venues.related({title:'Research',messages:[{role:'note',text:'AgentSuite benchmark auditing'}, {role:'assistant',text:'do not include secret'}]})""")
    assert hits[0]['key']=='icml/suh26a' and 'agentsuite' in hits[0]['match']
    hints=p.evaluate("""Venues.related({title:'RSI research',messages:[{role:'note',text:'Two votes for each retry. Voting and retry order.'}]})""")
    assert hints[0]['key']=='icml/denisov-blanch26a' and 'votes' in hints[0]['hints']
    p.locator('.venue-tools select').select_option('Upcoming deadlines')
    p.locator('.venue-card summary').first.click()
    p.locator('.venue-paper input').first.check()
    p.locator('.venue-paper button').first.click()
    p.get_by_role('button',name='Refresh calendar').click()
    expect(p.locator('.venue-browser [role=status]')).to_contain_text('unavailable')
    p.locator('.venue-tools select').select_option('2026 papers')
    p.locator('.venue-tools input').fill('AgentSuite')
    p.locator('.venue-paper input').first.check()
    p.set_viewport_size({'width':390,'height':740})
    assert p.locator('#sheet').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
    p.get_by_role('button',name='Save study note').click()
    expect(p.locator('#messages')).to_contain_text('AgentSuite')
    expect(p.locator('#draft')).to_have_value('Private unfinished draft')
    calls=p.evaluate("calls.filter(r=>r.action.startsWith('conference'))")
    assert calls==[dict(action='conferenceSource',key='icml/keller26a'),dict(action='conferenceCalendar')],calls
    assert not errors,errors
    b.close()
    print('Conference search, offline privacy, AoE, refresh failure, narrow layout and two-example study note passed')
