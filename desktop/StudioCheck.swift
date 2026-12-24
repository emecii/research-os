import AppKit
import WebKit

// A disposable vault and the real bundled WebKit UI. Never use the user's vault.
@MainActor func checkOfflineStudio() {
  let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
  let studio = Studio(fixture:dir,openLab:{exit(42)})
  studio.window.orderBack(nil)
  func check(_ reopen: Bool) {
    DispatchQueue.main.asyncAfter(deadline:.now()+1) {
      studio.view.callAsyncJavaScript("""
        const wait = async fn => {
          for(let i=0;i<120;i++) { if(fn()) return; await new Promise(resolve=>setTimeout(resolve,50)); }
          throw Error('Studio not ready ' + document.getElementById('opening')?.innerText);
        };
        await wait(()=> window.studioReady);
        const el = id => document.getElementById(id);
        if(window.webkit.messageHandlers.researchOS || !location.protocol.startsWith('file')) throw Error('Wrong surface');
        if (!reopen) {
          if(el('draft').disabled || el('writing').hidden) el('create').click();
          const draft = el('draft');
          draft.value = 'Confidential paired observation 725';
          draft.dispatchEvent(new Event('input',{bubbles:true}));
          el('note').click();
          if(!await window.flushStudio()) throw Error('Save failed');
          const click = name => Array.from(document.querySelectorAll('button')).find(b => b.textContent === name).click();
          click('Share result…');
          document.querySelector('#fields input').value = 'Approved result';
          document.querySelector('#fields textarea').value = 'Two gains';
          click('Save for later');
          await wait(()=>el('fields').innerText.includes('Waiting to send'));
          if(!await window.flushStudio()) throw Error('Queue not saved');
        }
        await wait(()=>el('messages').textContent.includes('Confidential paired observation 725'));
        const bridge = window.webkit.messageHandlers.studio;
        const data = await bridge.postMessage({action:'load'});
        const copy = data.state.publications[0];
        if (copy.text !== 'Two gains' || copy.status !== 'pending') throw Error('Queue not restored');
        try { await bridge.postMessage({action:'save',state:data.state,revision:data.revision-1}); return false; } catch {}
        if(reopen){
          const files = new DataTransfer();
          const records = [
            {type:'session_meta',payload:{id:'fixture',summary:'A readable summary of the earlier work in this session.'}},
            {type:'event_msg',payload:{type:'user_message',message:'What next?'}},
            {type:'event_msg',payload:{type:'agent_message',message:'Review the evidence.'}}
          ];
          files.items.add(new File([records.map(x=>JSON.stringify(x)).join(String.fromCharCode(10))],'sample.jsonl'));
          el('file').files=files.files;
          el('file').dispatchEvent(new Event('change'));
          await wait(()=>el('messages').textContent.includes('Where you left off'));
          if(!await window.flushStudio()) throw Error('Recap save failed');
        }
        return true;
        """,arguments:["reopen":reopen],in:nil,in:.page) { result in
        guard case .success(let value) = result, value as? Bool == true else {
          print("Offline UI failure",result); exit(43)
        }
        guard let data = try? Data(contentsOf:dir.appendingPathComponent("studio.vault")),
              data.range(of:Data("Confidential paired observation".utf8)) == nil,
              data.range(of:Data("Approved result".utf8)) == nil else { exit(44) }
        if !reopen { studio.reopenTestFixture(); check(true); return }
        try? FileManager.default.removeItem(at:dir)
        print("Bundled Studio saved a note, rejected stale writes and restored encrypted state offline.")
        exit(0)
      }
    }
  }
  check(false)
  DispatchQueue.main.asyncAfter(deadline:.now()+24) { exit(45) }
}
