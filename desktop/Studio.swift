import AppKit
import WebKit
import CryptoKit

// Only the bundled file view has this handler. The shared lab has a separate
// WKWebView, message controller, navigation policy and website data store.
@MainActor
final class Studio: NSObject, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandlerWithReply, NSWindowDelegate {
  typealias Reply = (Any?,String?) -> Void
  let window: NSWindow
  let view: WKWebView
  private let page: URL
  private let sync = StudioSync()
  private var syncing = false
  private let turn = LocalTurn()
  private var vault: StudioVault?
  private var revision = -1
  private var state: Any = NSNull()
  private var owner: LabMember?
  private var picker: RecentPicker?
  private let openLab: () -> Void
  private let fixture: URL?
  private let fixtureKey: SymmetricKey?
  func reopenTestFixture() {
    precondition(fixture != nil)
    vault = nil
    revision = -1
    state = NSNull()
    owner = nil
    view.reload()
  }
  func reloadIfIdle() {
    guard !syncing && !turn.running else { NSSound.beep(); return }
    flush { [weak self] ok in if ok { self?.view.reload() } }
  }
  private var flushing = false

  init(fixture: URL? = nil, openLab: @escaping () -> Void) {
    self.fixture = fixture
    fixtureKey = fixture == nil ? nil : SymmetricKey(size:.bits256)
    self.openLab = openLab
    page = Bundle.main.url(forResource:"index",withExtension:"html",subdirectory:"offline")!
    let config = WKWebViewConfiguration()
    config.websiteDataStore = .nonPersistent()
    config.preferences.javaScriptCanOpenWindowsAutomatically = false
    view = WKWebView(frame:.zero,configuration:config)
    window = NSWindow(contentRect:NSRect(x:0,y:0,width:1160,height:800),
      styleMask:[.titled,.closable,.miniaturizable,.resizable],backing:.buffered,defer:false)
    super.init()
    view.configuration.userContentController.addScriptMessageHandler(self,contentWorld:.page,name:"studio")
    view.navigationDelegate = self
    view.uiDelegate = self
    window.title = "Research Studio · On this Mac"
    window.minSize = NSSize(width:560,height:480)
    window.isReleasedWhenClosed = false
    window.contentView = view
    window.delegate = self
    window.center()
    if fixture == nil { window.setFrameAutosaveName("LocalResearchStudio") }
    view.loadFileURL(page,allowingReadAccessTo:page.deletingLastPathComponent())
  }

  func show() { window.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps:true) }
  func stop() { picker?.close(nil); turn.cancel(); sync.unlink() }
  func forget() { picker?.close(nil) }
  func flush(_ completion: @escaping (Bool) -> Void) {
    guard !flushing else { return completion(false) }
    guard revision >= 0 else { return completion(true) }
    flushing = true
    view.callAsyncJavaScript("return await window.flushStudio()",arguments:[:],in:nil,in:.page) { [weak self] result in
      guard let self else { return completion(false) }
      self.flushing = false
      if case .success(let ok) = result, ok as? Bool == true { return completion(true) }
      let alert = NSAlert()
      alert.messageText = "Studio couldn't confirm the last save."
      alert.informativeText = "Keep editing to retry, or discard unsaved changes."
      alert.addButton(withTitle:"Keep editing")
      alert.addButton(withTitle:"Discard unsaved changes")
      completion(alert.runModal() == .alertSecondButtonReturn)
    }
  }
  func windowShouldClose(_ sender:NSWindow) -> Bool {
    if NSApp.windows.contains(where:{ $0 !== sender && $0.isVisible && $0.canBecomeMain }) {
      flush { ok in if ok { sender.orderOut(nil) } }
    } else { NSApp.terminate(nil) }
    return false
  }

  func webView(_ webView:WKWebView, decidePolicyFor action:WKNavigationAction,
               decisionHandler:@escaping (WKNavigationActionPolicy)->Void) {
    decisionHandler(action.request.url == page && action.targetFrame?.isMainFrame == true ? .allow : .cancel)
  }
  func webView(_ webView: WKWebView,runOpenPanelWith parameters: WKOpenPanelParameters,
               initiatedByFrame frame:WKFrameInfo,completionHandler:@escaping ([URL]?)->Void) {
    guard frame.isMainFrame, webView.url == page else { return completionHandler(nil) }
    let open = NSOpenPanel()
    open.allowsMultipleSelection = false
    open.canChooseDirectories = false
    open.beginSheetModal(for:window) { result in completionHandler(result == .OK ? open.urls : nil) }
  }
  func webView(_ webView:WKWebView,runJavaScriptConfirmPanelWithMessage message:String,
               initiatedByFrame frame:WKFrameInfo,completionHandler:@escaping(Bool)->Void) {
    completionHandler(frame.isMainFrame && webView.url == page && confirm("Research Studio",message,"Continue"))
  }
  func webViewWebContentProcessDidTerminate(_ webView:WKWebView) {
    turn.cancel()
    view.loadFileURL(page,allowingReadAccessTo:page.deletingLastPathComponent())
  }

  private func confirm(_ title:String,_ body:String,_ action:String) -> Bool {
    let alert = NSAlert()
    alert.messageText = title
    alert.informativeText = body
    alert.addButton(withTitle:action)
    alert.addButton(withTitle:"Cancel").keyEquivalent = "\u{1b}"
    return alert.runModal() == .alertFirstButtonReturn
  }
  private func recent(_ reply:@escaping Reply) {
    guard picker == nil, window.attachedSheet == nil else { return reply(nil,nil) }
    let key = "AllowLocalResearchDiscovery"
    if !UserDefaults.standard.bool(forKey:key) {
      let a = NSAlert()
      a.messageText = "Choose recent research on this Mac?"
      a.informativeText = "Search local Codex and Claude Code folders. Continue saves a short recap in the encrypted notebook. You can also choose messages. Nothing is sent to a provider or lab when you open a conversation. Revoke under Research → Forget history permission."
      a.addButton(withTitle:"Show recent sessions")
      a.addButton(withTitle:"Browse a file")
      a.addButton(withTitle:"Cancel")
      switch a.runModal() {
      case .alertFirstButtonReturn: UserDefaults.standard.set(true,forKey:key)
      case .alertSecondButtonReturn: return reply(["browse":true],nil)
      default: return reply(nil,nil)
      }
    }
    guard let panel = RecentPicker(history:LocalHistory(home:FileManager.default.homeDirectoryForCurrentUser.resolvingSymlinksInPath()),localOnly:true)
      else { return reply(["browse":true],nil) }
    picker = panel
    panel.present(window) { [weak self] selected in self?.picker = nil; reply(selected,nil) }
  }

  private func load() throws -> [String:Any] {
    if vault == nil {
      let store:StudioVault
      if let fixture, let fixtureKey { store = try StudioVault(directory:fixture,key:fixtureKey) }
      else { store = try StudioVault() }
      if let bytes = try store.load() {
        guard let box = try JSONSerialization.jsonObject(with:bytes) as? [String:Any],
              let saved = box["state"], let rev = box["revision"] as? Int, rev >= 0
        else { throw StudioVault.Failure.integrity }
        if let account = box["owner"] {
          owner = try JSONDecoder().decode(LabMember.self,from:JSONSerialization.data(withJSONObject:account))
        }
        state = saved
        revision = rev
      } else { revision = 0 }
      vault = store
    }
    return ["revision":revision,"state":state]
  }

  private func write(_ value: Any, _ rev:Int, _ account:LabMember?) throws {
    guard let vault else { throw StudioVault.Failure.integrity }
    var box:[String:Any] = ["state":value,"revision":rev]
    if let account { box["owner"] = try JSONSerialization.jsonObject(with:JSONEncoder().encode(account)) }
    try vault.save(JSONSerialization.data(withJSONObject:box))
    state = value
    revision = rev
    owner = account
  }

  private func link() async throws -> [String:Bool] {
    let alert = NSAlert()
    alert.messageText = "Link your private dashboard"
    alert.informativeText = "Enter your personal lab token for \(origin). It stays in memory until disconnect or quit. This notebook will sync only with the same lab membership."
    let input = NSSecureTextField(frame:NSRect(x:0,y:0,width:320,height:26))
    input.placeholderString = "Personal lab token"
    alert.accessoryView = input
    alert.window.initialFirstResponder = input
    alert.addButton(withTitle:"Link dashboard")
    alert.addButton(withTitle:"Cancel")
    guard alert.runModal() == .alertFirstButtonReturn else { throw StudioFailure("Link cancelled.") }
    let token = input.stringValue.trimmingCharacters(in:.whitespacesAndNewlines)
    input.stringValue = ""
    let who = try await sync.link(token:token,expected:owner)
    guard confirm("Use \(who.name) in \(who.project)?","Only the results you approve will be sent to this dashboard. This choice binds the vault to this membership.","Confirm")
      else { sync.unlink(); throw StudioFailure("Link cancelled.") }
    do { try write(state,revision,who) } catch { sync.unlink(); throw error }
    return ["linked":true]
  }

  private func publish(_ payload:[String:Any], remove:Bool) async throws {
    guard let account = sync.identity, let id = payload["id"] as? String else {
      throw StudioFailure("Link your dashboard before syncing.")
    }
    let title = remove ? nil : payload["title"] as? String
    let text = remove ? nil : payload["text"] as? String
    guard remove || (title != nil && text != nil) else { throw StudioFailure("Missing publication text.") }
    let action = remove ? "Remove" : "Publish"
    let detail = remove ? "Remove this dashboard copy. Downloaded copies and backups may remain." :
      "Send only the reviewed title and text (\(text?.count ?? 0) characters) to the lab server. Lab administrators can access stored results."
    guard confirm("\(action) \(title ?? "result")?", "\(account.name) · \(account.project)\n\n\(detail)", action)
      else { throw StudioFailure("Request cancelled. No new data was sent.") }
    try await sync.send(id:id,title:title,text:text)
  }

  func userContentController(_ userContentController:WKUserContentController,didReceive message:WKScriptMessage,
                             replyHandler reply:@escaping Reply) {
    guard message.webView === view, message.frameInfo.isMainFrame, view.url == page,
      message.frameInfo.request.url == page, let body = message.body as? [String:Any], let action = body["action"] as? String
    else { return reply(nil,"Untrusted Studio request") }
    Task {
      do {
        switch action {
        case "load": reply(try load(),nil)
        case "save":
          guard let next = body["state"] as? [String:Any], let rev = body["revision"] as? Int,
                rev == revision, rev >= 0, next["version"] as? Int == 1, next["sessions"] is [Any]
          else { throw StudioFailure("Stale or invalid notebook. Reopen Studio before saving.") }
          try write(next,rev+1,owner)
          reply(["revision":revision],nil)
        case "status":
          reply(["python":Tools.python != nil,"codex":!Tools.paths("codex").isEmpty,
            "claude":!Tools.paths("claude").isEmpty,"apple":turn.appleAvailable,
            "appleReason":"Requires macOS 26 and Apple Intelligence enabled with its model ready.",
            "linked":sync.linked],nil)
        case "cancel": turn.cancel(); reply(true,nil)
        case "run":
          guard let h = body["harness"] as? String, ["codex","claude","apple"].contains(h),
            let messages = body["messages"] as? [[String:String]] else { throw StudioFailure("Invalid turn.") }
          if h != "apple" && !confirm("Ask \(h == "codex" ? "Codex" : "Claude Code")?",
              "This sends \(messages.count) messages from this notebook to your signed-in provider. Account usage applies. The lab receives nothing.","Run once") {
            throw StudioFailure("Turn cancelled.")
          }
          reply(["text":try await turn.run(h,messages)],nil)
        case "recent": recent(reply)
        case "lab": openLab(); reply(true,nil)
        case "link","publish","remove","unlink":
          guard !syncing else { throw StudioFailure("Finish the current sync first.") }
          syncing = true
          defer { syncing = false }
          if action == "link" { reply(try await link(),nil) }
          else if action == "unlink" { sync.unlink(); reply(["linked":false],nil) }
          else { try await publish(body,remove:action == "remove"); reply(["ok":true],nil) }
        default: throw StudioFailure("Unsupported Studio action.")
        }
      } catch { reply(nil,error.localizedDescription) }
    }
  }
}
