// A local-only test of the packaged WebKit sheet, with no lab or provider connection.
import AppKit
import WebKit

@MainActor
func verifyRecentPicker(quick:Bool = false) {
  do {
    let fm = FileManager.default
    let home = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString).resolvingSymlinksInPath()
    try fm.createDirectory(at: home,withIntermediateDirectories:true)
    let sid = "01937c20-0123-7000-8123-0123456789ab"
    func fixture(_ path:String, _ text:String) throws -> URL {
      let url = home.appendingPathComponent(path)
      try fm.createDirectory(at:url.deletingLastPathComponent(),withIntermediateDirectories:true)
      try text.write(to:url,atomically:true,encoding:.utf8)
      return url
    }
    _ = try fixture(".codex/session_index.jsonl", """
      {"id":"\(sid)","thread_name":"RSI research"}
      """)
    let codex = try fixture(".codex/sessions/2026/12/01/rollout-test-\(sid).jsonl", """
      {"type":"session_meta","payload":{"id":"\(sid)","cwd":"/test/my-research"}}
      {"type":"event_msg","payload":{"type":"user_message","message":"private marker"}}
      {"type":"event_msg","payload":{"type":"agent_message","message":"Check /Users/example/secret.txt"}}
      {"type":"event_msg","payload":{"type":"agent_message","phase":"commentary","message":"hidden"}}
      """)
    let claude = try fixture(".claude/projects/demo/\(UUID().uuidString).jsonl", """
      {"type":"user","cwd":"/test/physics","message":{"role":"user","content":"Compare estimates"}}
      {"type":"assistant","message":{"role":"assistant","content":[{"type":"thinking","thinking":"hidden"},{"type":"text","text":"Compare the median"}]}}
      """)
    try fm.setAttributes([.modificationDate:Date(timeIntervalSince1970:10)], ofItemAtPath:claude.path)
    _ = try fixture(".claude/projects/demo/subagents/agent-test.jsonl","private")
    try fm.createSymbolicLink(at:claude.deletingLastPathComponent().appendingPathComponent("link.jsonl"),withDestinationURL:codex)
    let history = LocalHistory(home:home)
    let rows = history.sessions()
    guard rows.count == 2, rows[0].title == "RSI research", rows[0].project == "my-research",
          rows[1].title == "Compare estimates", let picker = RecentPicker(history:history,localOnly:quick) else { exit(21) }
    let window = NSWindow(contentRect:NSRect(x:0,y:0,width:900,height:760),styleMask:[.titled],backing:.buffered,defer:false)
    window.orderBack(nil)
    picker.present(window) { result in
      defer { withExtendedLifetime((picker,window)) {} }
      try? fm.removeItem(at:home)
      if quick {
        guard let value = result as? [String:Any], let brief = value["brief"] as? [String:Any],
              brief["count"] as? Int == 2, (brief["text"] as? String)?.contains("Check [local path]") == true,
              value["sessionId"] as? String == sid, value["messages"] == nil else { exit(27) }
        print("Single-click local continuation by ID passed")
        exit(0)
      }
      guard let value = result as? [String:Any],
            let messages = value["messages"] as? [[String:String]], messages.count == 1,
            messages[0]["text"] == "Check [local path]", value["provider"] as? String == "codex",
            (value["question"] as? String)?.contains("Task 1") == true
      else { exit(22) }
      print("Recent sessions: search, provider filter, redaction and explicit selection passed")
      exit(0)
    }
    guard let web = window.attachedSheet?.contentView as? WKWebView else { exit(23) }
    DispatchQueue.main.asyncAfter(deadline:.now()+1) {
      web.callAsyncJavaScript("""
        const wait = async f => {
          for (let i=0; i<100; i++) { if(f()) return; await new Promise(r=>setTimeout(r,50)); }
          throw Error(document.body.innerText.slice(-200));
        };
        const el=id=>document.getElementById(id);
        const rows=()=>document.querySelectorAll('.session');
        await wait(()=>rows().length===2);
        if(quick){
          el('search').value=sid; el('search').oninput();
          if(rows().length!==1 || !document.querySelector('.manual')) throw Error('Missing local actions');
          rows()[0].click(); return true;
        }
        el('source').value='claude'; el('source').onchange();
        if(rows().length!==1) throw Error('Filter failed');
        rows()[0].click();
        await wait(()=>document.querySelectorAll('textarea').length===2);
        if(document.querySelectorAll('textarea')[1].value!=='Compare the median') throw Error('Claude text');
        el('back').click(); el('source').value=''; el('source').onchange();
        el('search').value='my-research'; el('search').oninput();
        if(rows().length!==1) throw Error('Search failed');
        rows()[0].click();
        await wait(()=>document.querySelectorAll('textarea').length===2);
        if(!el('continue').disabled) throw Error('Default selection');
        document.querySelectorAll('input[type=checkbox]')[1].click();
        el('mask').click(); el('goal').value='tasks';
        el('continue').click();
        """,arguments:["quick":quick,"sid":sid],in:nil,in:.page) { result in
          if case .failure(let error) = result { print(error); exit(24) }
        }
    }
    DispatchQueue.main.asyncAfter(deadline:.now()+18) { try? fm.removeItem(at:home); exit(25) }
  } catch { print(error); exit(26) }
}
