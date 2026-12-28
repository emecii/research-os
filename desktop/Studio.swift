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
  private var awaitingLink: NSAlert?
  func receiveLink(_ url:URL) {
    guard let alert = awaitingLink, NSApp.modalWindow === alert.window,
      url.scheme == "researchos-studio", url.host == "signin", url.path.isEmpty,
      let code = URLComponents(url:url,resolvingAgainstBaseURL:false)?.queryItems?.first(where:{$0.name=="code"})?.value,
      UUID(uuidString:code) != nil, let field = alert.accessoryView as? NSSecureTextField else { return }
    field.stringValue = code
    NSApp.stopModal(withCode:.alertFirstButtonReturn)
  }
  private let turn = LocalTurn()
  private var recoveringWorkspace = false
  private var backgroundActivity: NSObjectProtocol?
  private var approved: ApprovedPlan? {
    didSet {
      if approved?.persistent == true, backgroundActivity == nil {
        // Prevent App Nap and WebKit suspension while the queue is hidden.
        // A user closing the lid can still put the Mac to sleep.
        backgroundActivity = ProcessInfo.processInfo.beginActivity(
          options:.userInitiatedAllowingIdleSystemSleep,reason:"Run approved local research tasks")
      } else if approved?.persistent != true, let activity = backgroundActivity {
        ProcessInfo.processInfo.endActivity(activity)
        backgroundActivity = nil
      }
    }
  }
  // Never accept serialized authority from JavaScript. Only this native
  // envelope, authenticated together with the notebook, can resume a run.
  private var savedGrant: ApprovedPlan?
  // Chat permission is deliberately independent of task and experiment grants.
  // It binds an exact read-only conversation to a local directory identity.
  private enum ChatPermission: Codable, Equatable {
    case allowed(thread:String, folder:String)
    case imported(thread:String, source:String)
    case blocked
  }
  private typealias ChatPermissions = [String:[String:ChatPermission]]
  private var chatPermissions = ChatPermissions()
  private static let chatProviders = ["codex","claude","copilot"]
  private var sleeping = false
  private var sleepCount = 0
  @objc private func willSleep(_ notification:Notification) {
    sleeping = true
    sleepCount += 1
    // A stalled network connection may survive sleep but never return a
    // result. Only interrupt an opted-in, retryable read-only local task.
    if approved?.retryableTurn == true && turn.running { turn.cancel() }
  }
  @objc private func didWake(_ notification:Notification) { sleeping = false }
  private func waitForWake(_ token:String) async throws {
    while sleeping && approved?.token == token {
      try await Task.sleep(for:.milliseconds(250))
    }
    guard approved?.token == token else { throw StudioFailure("Plan stopped.") }
  }
  private func persist(_ grant: ApprovedPlan?) throws {
    let old = savedGrant
    savedGrant = grant
    do { try write(state,revision,owner) }
    catch { savedGrant = old; throw error }
  }
  private func revoke() throws {
    approved = nil
    if savedGrant != nil { try persist(nil) }
  }
  private func planReply(_ grant:ApprovedPlan) -> [String:Any] {
    var result:[String:Any] = ["token":grant.token]
    if grant.persistent, let deadline = grant.deadline {
      result["deadline"] = Int(deadline * 1000)
      result["answers"] = grant.answers
      result["completionReviews"] = grant.completionReviews
      result["digests"] = grant.answers.mapValues { text in
        SHA256.hash(data:Data(text.utf8)).map{String(format:"%02x",$0)}.joined()
      }
    }
    return result
  }
  // Keep the exact approved inputs on the native side. Subsequent requests
  // carry only the random capability, never replacement code or permissions.
  private struct LocalWorkflow {
    let token: String
    var request: [String:Any]
    let repair: String?
    let deadline: TimeInterval
    var image: String?
    var remaining = 2
  }
  private var workflow: LocalWorkflow?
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
    approved = nil
    savedGrant = nil
    chatPermissions = [:]
    revision = -1
    state = NSNull()
    owner = nil
    view.reload()
  }
  func reloadIfIdle() {
    guard !syncing && !turn.running && approved == nil else { NSSound.beep(); return }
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
    // Configure before WebKit copies preferences. The offline coordinator must
    // drain replies and save its final state even after the window is hidden.
    if #available(macOS 14.0, *) { config.preferences.inactiveSchedulingPolicy = .none }
    view = WKWebView(frame:.zero,configuration:config)
    window = NSWindow(contentRect:NSRect(x:0,y:0,width:1160,height:800),
      styleMask:[.titled,.closable,.miniaturizable,.resizable],backing:.buffered,defer:false)
    super.init()
    let center = NSWorkspace.shared.notificationCenter
    center.addObserver(self,selector:#selector(willSleep(_:)),name:NSWorkspace.willSleepNotification,object:nil)
    center.addObserver(self,selector:#selector(didWake(_:)),name:NSWorkspace.didWakeNotification,object:nil)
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
  func stop(revoking:Bool = false) {
    workflow = nil
    approved = nil
    picker?.close(nil)
    turn.cancel()
    sync.unlink()
    if revoking {
      do { try revoke() }
      catch { NSAlert(error:error).runModal() }
    }
  }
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
    // Closing an Autopilot window should not end the approved run. The Dock
    // restores it. Explicit Quit still ends the process and leaves a checkpoint.
    if approved?.persistent == true || NSApp.windows.contains(where:{ $0 !== sender && $0.isVisible && $0.canBecomeMain }) {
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
    approved = nil
    workflow = nil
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
        if let stored = box["autopilot"] {
          savedGrant = try JSONDecoder().decode(ApprovedPlan.self,from:JSONSerialization.data(withJSONObject:stored))
        }
        if let stored = box["chatPermissions"] {
          chatPermissions = try JSONDecoder().decode(ChatPermissions.self,from:JSONSerialization.data(withJSONObject:stored))
        } else {
          // Only authenticated, pre-upgrade bytes qualify for migration. Never
          // infer a grant from a save message or a newly imported transcript.
          chatPermissions = legacyChats(saved)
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
    box["chatPermissions"] = try JSONSerialization.jsonObject(with:JSONEncoder().encode(chatPermissions))
    if let account { box["owner"] = try JSONSerialization.jsonObject(with:JSONEncoder().encode(account)) }
    if let savedGrant { box["autopilot"] = try JSONSerialization.jsonObject(with:JSONEncoder().encode(savedGrant)) }
    try vault.save(JSONSerialization.data(withJSONObject:box))
    state = value
    revision = rev
    owner = account
  }

  private var login: StudioLogin {
    StudioLogin(account:origin + "/" + (fixture?.lastPathComponent ?? "main"))
  }
  private func prompt(_ title:String, _ detail:String, _ label:String, _ action:String,
                      secret:Bool = true, alternate:Bool = false, receive:Bool = false) throws -> String? {
    let alert = NSAlert()
    alert.messageText = title
    alert.informativeText = detail
    let frame = NSRect(x:0,y:0,width:330,height:26)
    let input:NSTextField = secret ? NSSecureTextField(frame:frame) : NSTextField(frame:frame)
    input.placeholderString = label
    alert.accessoryView = input
    alert.window.initialFirstResponder = input
    alert.addButton(withTitle:action)
    alert.addButton(withTitle:"Cancel")
    if alternate { alert.addButton(withTitle:"Use lab code") }
    if receive { awaitingLink = alert }
    defer { awaitingLink = nil }
    let choice = alert.runModal()
    defer { input.stringValue = "" }
    if alternate && choice == .alertThirdButtonReturn { return nil }
    guard choice == .alertFirstButtonReturn else { throw StudioFailure("Sign-in cancelled. Your draft stays here.") }
    let value = input.stringValue.trimmingCharacters(in:.whitespacesAndNewlines)
    guard !value.isEmpty else { throw StudioFailure("Enter your " + label.lowercased() + ".") }
    return value
  }
  private func link() async throws -> [String:Bool] {
    if let token = try login.read() {
      do {
        let who = try await sync.link(token:token,expected:owner)
        guard owner != nil else { sync.unlink(); throw LoginExpired() }
        return ["linked":sync.identity == who,"remembered":true]
      } catch is LoginExpired { try login.clear() }
    }
    let token:String
    if let service = try await sync.service(),
       let email = try prompt("Sign in to your lab","We’ll send a sign-in email through Supabase. Your research stays on this Mac until you choose to share it.","Invited email","Send email",secret:false,alternate:true) {
      let access:String
      if sync.magicLink {
        let verifier = try await sync.sendLink(service,email)
        guard let code = try prompt("Check your email","Open the link sent to \(email) and choose Open Research Studio. You can also paste the sign-in code from that page here.","Sign-in code","Sign in",receive:true)
          else { throw StudioFailure("Sign-in cancelled.") }
        access = try await sync.redeem(service,code,verifier)
      } else {
        try await sync.sendCode(service,email)
        guard let code = try prompt("Check your email","Enter the code sent to \(email).","Email code","Sign in")
          else { throw StudioFailure("Sign-in cancelled.") }
        access = try await sync.exchange(service,email,code)
      }
      do { token = try await sync.issue(access:access) }
      catch is ActivationNeeded {
        guard let key = try prompt("Activate your lab invitation","Enter the personal lab token for this email. Only the lab server receives the token. Repeat this step if your token changes.","Personal lab token","Activate"),
          key.range(of:#"\Aros_[A-Za-z0-9_-]{43}\z"#,options:.regularExpression) != nil
        else { throw StudioFailure("Enter your personal lab token.") }
        token = try await sync.issue(access:access,personal:key)
      }
    } else {
      guard let key = try prompt("Connect to your lab","Use your personal access code for \(origin). Studio only saves an expiring session in Keychain.","Personal lab code","Sign in"),
        key.range(of:#"\Aros_[A-Za-z0-9_-]{43}\z"#,options:.regularExpression) != nil
        else { throw StudioFailure("Enter your personal lab code.") }
      token = try await sync.issue(personal:key)
    }
    do {
      let who = try await sync.link(token:token,expected:owner)
      guard confirm("Connect as \(who.name) in \(who.project)?","This notebook will use this membership. Save the session in Keychain on this Mac until it expires or you disconnect. Sharing requires a separate confirmation.","Connect")
        else { throw StudioFailure("Sign-in cancelled.") }
      try write(state,revision,who)
      try login.store(token)
      return ["linked":true,"remembered":true]
    } catch {
      sync.unlink()
      try? await sync.revoke(token)
      throw error
    }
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
      // Wake the hidden WebKit event loop after a long native call, including
      // errors. Otherwise a completed turn can wait until the window reopens.
      defer {
        if !window.isVisible && ["localTask","planExpert","completionReview"].contains(action) {
          view.callAsyncJavaScript("return true",arguments:[:],in:nil,in:.page,completionHandler:nil)
        }
      }
      do {
        switch action {
        case "conferenceCalendar":
          let catalog = try await VenueSource.refresh()
          reply(["catalog":catalog],nil)
        case "conferenceSource":
          guard let key=body["key"] as? String, let url=VenueSource.url(key),
                NSWorkspace.shared.open(url) else { throw StudioFailure("Could not open the publication source.") }
          reply(["opened":true],nil)
        case "load": reply(try load(),nil)
        case "save":
          guard let next = body["state"] as? [String:Any], let rev = body["revision"] as? Int,
                rev == revision, rev >= 0, next["version"] as? Int == 1, next["sessions"] is [Any]
          else { throw StudioFailure("Stale or invalid notebook. Reopen Studio before saving.") }
          try write(next,rev+1,owner)
          reply(["revision":revision],nil)
        case "sessionPermissions", "revokeSessionPermission":
          guard let notebook = body["notebook"] as? String, UUID(uuidString:notebook) != nil,
            let library = state as? [String:Any], let rows = library["sessions"] as? [[String:Any]],
            rows.contains(where:{$0["id"] as? String == notebook})
          else { throw StudioFailure("Save this notebook before managing permissions.") }
          if action == "sessionPermissions" { reply(chatStatus(notebook),nil) }
          else {
            guard let provider = body["provider"] as? String, Self.chatProviders.contains(provider)
            else { throw StudioFailure("Choose a supported chat provider.") }
            try revokeChat(notebook,provider)
            reply(true,nil)
          }
        case "status":
          reply(["python":Tools.python != nil,"codex":!Tools.paths("codex").isEmpty,
            "claude":!Tools.paths("claude").isEmpty,"apple":turn.appleAvailable,
            "appleReason":"Requires macOS 26 and Apple Intelligence enabled with its model ready.",
            "linked":sync.linked,"remembered":login.remembered],nil)
        case "cancel":
          if let token = body["token"] as? String, approved?.token != token {
            reply(false,nil)
            return
          }
          workflow = nil
          turn.cancel()
          try revoke()
          reply(true,nil)
        case "recoverTask", "showWorkspace", "resumeWorkspace":
          reply(try await workspaceTask(action,body),nil)
        case "exportExperiment":
          guard let notebook = body["notebook"] as? String,
            let id = body["id"] as? String, UUID(uuidString:id) != nil,
            let data = state as? [String:Any], let sessions = data["sessions"] as? [[String:Any]],
            let session = sessions.first(where:{ $0["id"] as? String == notebook }),
            let runs = session["experiments"] as? [[String:Any]],
            let run = runs.first(where:{ $0["id"] as? String == id }),
            var package = run["snapshot"] as? [String:Any]
          else { throw StudioFailure("Save this experiment before exporting.") }
          let brief = body["brief"] as? String
          if let brief {
            guard (1...1600).contains(brief.count) else { throw StudioFailure("Enter a short review request.") }
            package["handoff"] = ["format":"research-os/review-v1","brief":brief,"source":id]
          }
          package["name"] = run["name"]
          package["record"] = run.filter { $0.key != "snapshot" }
          let bytes = try JSONSerialization.data(withJSONObject:package, options:[.prettyPrinted,.sortedKeys])
          let save = NSSavePanel()
          save.nameFieldStringValue = (brief == nil ? "experiment-" : "review-")+String(id.prefix(8))+".json"
          save.message = "Export an unencrypted copy of the script, inputs, logs and outputs."
          guard save.runModal() == .OK, let url = save.url else { reply(false,nil); return }
          try bytes.write(to:url,options:.atomic)
          reply(true,nil)
        case "computeProfiles":
          reply(try await turn.adapter("compute_profiles",[:]),nil)
        case "autonomous":
          guard approved == nil, workflow == nil, !turn.running,
            let id = body["id"] as? String, UUID(uuidString:id) != nil,
            let provider = body["provider"] as? String, ["codex","claude"].contains(provider),
            let executable = Tools.paths(provider).first,
            let runtime = body["runtime"] as? String, ["monty","docker","metal","science"].contains(runtime),
            let objective = body["objective"] as? String, (1...4000).contains(objective.count),
            let files = body["files"] as? [[String:String]], files.count <= 19,
            files.allSatisfy({Set($0.keys)==["name","content"]}),
            let attempts = body["maxAttempts"] as? Int, (1...3).contains(attempts),
            let seconds = body["maxSeconds"] as? Int, (30...600).contains(seconds),
            let timeout = body["timeout"] as? Int, (1...60).contains(timeout),
            let output = body["requiredOutput"] as? String, output.hasSuffix(".json")
          else { throw StudioFailure("Check your local CLI installation, active runs and experiment limits.") }
          let agent = provider == "codex" ? "Codex" : "Claude Code"
          let count = files.reduce(0) { $0 + ($1["content"]?.utf8.count ?? 0) }
          let scope = "Each \(agent) attempt starts a fresh session with the objective, selected inputs (\(count) bytes) and feedback from prior attempts. Provider usage and logging apply. Scientific Python shares package names and versions. No other notebook history is attached.\n\nModel call limit · \(attempts)\nUp to \(attempts+1) local \(runtime) runs including replay, \(timeout) seconds each and \(seconds) seconds total. Execution is offline. Metal supports fixed numeric operations only. Nothing is posted to the lab."
          guard confirm("Run an autonomous experiment?",scope,"Approve experiment") else { throw StudioFailure("Cancelled. No calls made.") }
          var request:[String:Any] = ["provider":provider,"executable":executable,"runtime":runtime,
            "objective":objective,"files":files,"maxAttempts":attempts,"maxSeconds":seconds,"timeout":timeout,"requiredOutput":output]
          if let criteria = body["criteria"] as? [String:Any] { request["criteria"] = criteria }
          let progress: LocalTurn.Progress = { [weak self] stage in
            guard let self, self.view.url == self.page else { return }
            self.view.callAsyncJavaScript("window.studioExperimentActivity?.(id,stage)",arguments:["id":id,"stage":stage],in:nil,in:.page,completionHandler:nil)
          }
          let receipt = try await turn.adapter("autonomous",request,progress:progress)
          guard let result = receipt["result"] as? [String:Any] else { throw StudioFailure("Missing experiment receipt.") }
          reply(result,nil)
        case "experiment", "approveWorkflow":
          guard approved == nil, !turn.running, let seconds = body["timeout"] as? Int,
            (1...60).contains(seconds), let files = body["files"] as? [[String:String]],
            (1...20).contains(files.count), let script = body["entrypoint"] as? String,
            (body["runtime"] as? String == "metal" ? script == "operation.json" : script.hasSuffix(".py")), files.contains(where:{ $0["name"] == script }),
            script.rangeOfCharacter(from:.controlCharacters) == nil
          else { throw StudioFailure("Finish any active run and check the script and time limit.") }
          let runtime = body["runtime"] as? String ?? "docker"
          guard ["docker","monty","metal","science"].contains(runtime) else { throw StudioFailure("Unsupported runtime.") }
          let multi = action == "approveWorkflow"
          let engine = ["monty":"Monty · 64 MB heap","science":"Scientific Python · local Docker profile · 1 GiB",
                        "metal":"Apple GPU · fixed Float32 operations","docker":"Docker · 1 CPU · 256 MiB"][runtime]!
          let repair = multi && runtime != "metal" ? body["repair"] as? String : nil
          if let module = repair {
            guard ["math","statistics","json","csv","hashlib"].contains(module),
              !files.contains(where:{ $0["name"] == module+".py" })
            else { throw StudioFailure("Unsupported import repair.") }
          }
          let limit = seconds*(repair == nil ? 2 : 3)+10
          let scope = repair.map { "Up to three executions. Only if the first fails because \($0) is undefined, add import \($0) and replay the corrected code. Limit \(seconds) s each, \(limit) s total." } ?? (multi ? "Two executions of the same script, up to \(seconds) seconds each. Workflow limit \(limit) seconds." : "One execution, up to \(seconds) seconds.")
          let summary = "\(engine)\n\(script) · \(files.count-1) input file(s)\n\n\(scope) No network or notebook access. Code, inputs, logs and results stay in this local notebook."
          guard confirm(multi ? "Approve local verification?" : "Run experiment locally?",summary,multi ? (repair == nil ? "Approve two runs" : "Approve up to three runs") : "Run experiment")
            else { throw StudioFailure("Cancelled. No code ran.") }
          var request:[String:Any] = ["entrypoint":script,"files":files,"timeout":seconds,"runtime":runtime]
          if multi {
            let token = UUID().uuidString
            workflow = LocalWorkflow(token:token,request:request,repair:repair,deadline:ProcessInfo.processInfo.systemUptime+Double(limit),remaining:repair == nil ? 2 : 3)
            reply(token,nil)
          } else {
            if let image = body["image_id"] as? String { request["image_id"] = image }
            let receipt = try await turn.adapter("experiment_turn",request)
            guard let result = receipt["result"] as? [String:Any] else { throw StudioFailure("Invalid sandbox receipt.") }
            reply(result,nil)
          }
        case "endWorkflow":
          if let token = body["token"] as? String, workflow?.token == token { workflow = nil }
          reply(true,nil)
        case "workflowRun":
          guard let token = body["token"] as? String, var grant = workflow, grant.token == token,
                grant.remaining > 0, !turn.running, approved == nil,
                grant.deadline > ProcessInfo.processInfo.systemUptime else { throw StudioFailure("Local approval expired. Review the plan again.") }
          var request = grant.request
          if let image = grant.image { request["image_id"] = image }
          grant.remaining -= 1
          workflow = grant
          let delay = max(0,grant.deadline - ProcessInfo.processInfo.systemUptime)
          let watchdog = Task { @MainActor [weak self] in
            try? await Task.sleep(nanoseconds:UInt64(delay*1_000_000_000))
            if !Task.isCancelled, self?.workflow?.token == token {
              self?.workflow = nil
              self?.turn.cancel()
            }
          }
          defer { watchdog.cancel() }
          do {
            let receipt = try await turn.adapter("experiment_turn",request)
            guard workflow?.token == token, grant.deadline > ProcessInfo.processInfo.systemUptime,
                  let result = receipt["result"] as? [String:Any], let image = result["image_id"] as? String,
                  grant.image == nil || grant.image == image else { throw StudioFailure("Run stopped or runtime changed.") }
            if grant.image == nil, let module = grant.repair {
              if result["exit_code"] as? Int == 1,
                 let log = result["stderr"] as? String,
                 log.trimmingCharacters(in:.whitespacesAndNewlines).hasSuffix("NameError: name '\(module)' is not defined"),
                 let entry = request["entrypoint"] as? String, var files = request["files"] as? [[String:String]],
                 let i = files.firstIndex(where:{$0["name"] == entry}), let code = files[i]["content"] {
                files[i]["content"] = "import \(module)\n"+code
                grant.request["files"] = files
              } else { grant.remaining = 1 }
            }
            grant.image = image
            workflow = grant.remaining > 0 ? grant : nil
            reply(result,nil)
          } catch {
            if workflow?.token == token { workflow = nil }
            throw error
          }
        case "approvePlan":
          // WebKit may reopen before a cancelled helper has finished tearing
          // down its process group. Do not overlap it or charge a retry yet.
          if body["recover"] as? Bool == true, approved == nil, savedGrant != nil {
            for _ in 0..<40 {
              if !turn.running || approved != nil || savedGrant == nil { break }
              try await Task.sleep(for:.milliseconds(100))
            }
          }
          guard approved == nil, !turn.running,
                let notebook = body["notebook"] as? String,
                let remaining = body["remaining"] as? [String], let first = remaining.first ?? (body["anchor"] as? String),
                let minutes = body["minutes"] as? Int,
                let library = state as? [String:Any], let rows = library["sessions"] as? [[String:Any]],
                let row = rows.first(where:{ $0["id"] as? String == notebook }),
                let batches = row["localRuns"] as? [[String:Any]],
                let batch = batches.first(where:{ batch in
                  (batch["tasks"] as? [[String:Any]])?.contains(where:{ $0["id"] as? String == first }) == true
                }) else { throw StudioFailure("Reopen the saved queue and try again.") }
          let autopilot = body["autopilot"] as? Bool == true
          if body["recover"] as? Bool == true {
            guard autopilot, var grant = savedGrant else { throw StudioFailure("No active Autopilot approval. Review the remaining tasks.") }
            guard grant.isSupervised == (body["supervisor"] as? Bool == true) else { throw StudioFailure("Review permissions changed.") }
            try grant.recover(snapshot:batch,notebook:notebook,remaining:remaining,now:Date().timeIntervalSince1970)
            try persist(grant)
            approved = grant
            reply(planReply(grant),nil)
            return
          }
          var grant = try ApprovedPlan(snapshot:batch,remaining:remaining,minutes:minutes)
          let outline = grant.jobs.map { job in
            let title = job.title.components(separatedBy:.newlines).joined(separator:" ")
            return "• "+String(title.prefix(72))+" · "+job.provider+" · "+String(job.budget)+" min"
          }.joined(separator:"\n")
          let count = grant.jobs.count
          let council = autopilot && body["council"] as? Bool == true
          let supervisor = autopilot && body["supervisor"] as? Bool == true
          if autopilot { grant.enableAutopilot(notebook:notebook,council:council) }
          if supervisor { try grant.enableSupervisor(snapshot:batch) }
          let oversight = supervisor ? " Up to two separate completion reviews with the same provider can guide the next approved task." : ""
          let reviews = council ? " Up to three independent reviews per answer using that same provider." : ""
          let scope = autopilot
            ? "Up to \(count) read-only tasks with one retry each.\(reviews)\(oversight) All calls share \(minutes) minutes total, including sleep. If interrupted, Studio can retry incomplete work when reopened before expiry. Closing the window keeps work running while awake. Pause to revoke."
            : "Up to \(count) read-only turns in sequence, \(minutes) min total. No automatic retries. Stopping or quitting ends approval."
          guard !remaining.isEmpty || grant.isTimed else { throw StudioFailure("No pending work.") }
          var summary = scope+"\n\n"+outline+"\n\nEach provider receives its brief, shared context and required earlier answers. Account usage applies. No lab posts."
          if let reviewer=grant.reviewer {
            guard Tools.paths(reviewer).first != nil,
                  let worker=(batch["tasks"] as? [[String:Any]])?.first?["provider"] as? String,
                  ["codex","claude"].contains(worker), Tools.paths(worker).first != nil
            else { throw StudioFailure("Install the selected worker and reviewer before starting.") }
            let agent=worker=="claude" ? "Claude Code" : "Codex"
            let judge=reviewer=="claude" ? "Claude Code" : "Codex"
            summary="""
            \(agent) will work for up to \(minutes) minutes total, including reviews and sleep. Each supervisor review can use up to 10 minutes of that time. \(judge) will independently check progress and may direct additional read-only turns until the objective is met or progress stalls.\(reviews)

            Both receive the objective, shared context and relevant answers. Provider usage applies with no fixed turn, token or cost cap. No new experiments or lab posts.

            Studio can retry interrupted work before the deadline when reopened. Pause to revoke.
            """
            if let goal=grant.paperGoal {
              summary += "\n\nPaper goal · "+goal+"\n"+judge+" may choose new research questions within this scope after each answer. The same deadline applies."
            }
          }
          if let north=grant.north { summary += "\n\nPinned plan shared with both providers · "+north }
          guard confirm(autopilot ? "Start Autopilot on this Mac?" : "Approve this local plan?",summary,"Approve and run")
            else { throw StudioFailure("Plan paused. Completed answers are saved.") }
          grant.approve(now:Date().timeIntervalSince1970)
          if autopilot || savedGrant != nil { try persist(autopilot ? grant : nil) }
          approved = grant
          reply(planReply(grant),nil)
        case "appendFollowUp":
          guard let token=body["token"] as? String, var grant=approved, grant.token==token,
                let id=body["id"] as? String, !turn.running else { throw StudioFailure("Follow-up unavailable.") }
          let task=try grant.appendFollowUp(after:id,now:Date().timeIntervalSince1970)
          try persist(grant)
          approved=grant
          reply(["task":task],nil)
        case "completionReview":
          guard let token=body["token"] as? String, var grant=approved, grant.token==token,
                let id=body["id"] as? String, !turn.running else { throw StudioFailure("Supervisor unavailable.") }
          let (provider,prompt,seconds)=try grant.completionReview(id:id,now:Date().timeIntervalSince1970)
          guard let executable=Tools.paths(provider).first else { throw StudioFailure("Check the local agent installation.") }
          try persist(grant)
          approved=grant
          let result=try await isolated(prompt,provider,executable,seconds,review:true)
          guard approved?.token==token,let raw=result["text"] as? String else {throw StudioFailure("Review stopped.")}
          var text=raw.trimmingCharacters(in:.whitespacesAndNewlines)
          let lines=text.components(separatedBy:"\n")
          if lines.count>=3, ["```json","```"].contains(lines[0].lowercased().trimmingCharacters(in:.whitespacesAndNewlines)),
             lines.last=="```" {
            text=lines.dropFirst().dropLast().joined(separator:"\n")
          }
          try grant.saveCompletion(id:id,text:text,now:Date().timeIntervalSince1970)
          try persist(grant)
          approved=grant
          reply(["text":text],nil)
        case "planExpert":
          guard let token = body["token"] as? String, var grant = approved, grant.token == token,
                let id = body["id"] as? String, let role = body["role"] as? String, !turn.running
          else { throw StudioFailure("Council review is unavailable.") }
          let (job,answer,seconds) = try grant.expert(id:id,role:role,now:Date().timeIntervalSince1970)
          let question = try Council.prompt(job:job,answer:answer,role:role)
          guard question.utf16.count <= 128000, let executable = Tools.paths(job.provider).first
          else { throw StudioFailure("Check agent availability and review length.") }
          try persist(grant)
          approved = grant
          let result = try await isolated(question,job.provider,executable,seconds)
          guard approved?.token == token else { throw StudioFailure("Plan stopped.") }
          reply(result,nil)
        case "endPlan":
          if let token = body["token"] as? String, approved?.token == token { try revoke() }
          reply(true,nil)
        case "run":
          guard let h = body["harness"] as? String, ["codex","claude","apple"].contains(h),
            let messages = body["messages"] as? [[String:String]] else { throw StudioFailure("Invalid turn.") }
          if h != "apple" && !confirm("Ask \(h == "codex" ? "Codex" : "Claude Code")?",
              "This sends \(messages.count) messages from this notebook to your signed-in provider. Account usage applies. The lab receives nothing.","Run once") {
            throw StudioFailure("Turn cancelled.")
          }
          reply(["text":try await turn.run(h,messages)],nil)
        case "delegations":
          if body["op"] as? String == "refresh" {
            guard !syncing, sync.linked, let member = sync.identity else { reply(nil,nil); return }
            let board = try await sync.tasks("list",nil,nil)
            guard sync.linked, member == sync.identity, !syncing else { reply(nil,nil); return }
            reply(board,nil)
            return
          }
          guard !syncing else { throw StudioFailure("Wait for the current sync to finish.") }
          syncing = true
          defer { syncing = false }
          if !sync.linked { _ = try await link() }
          let op = body["op"] as? String ?? "list"
          let payload = body["payload"] as? [String:Any]
          if ["post","submit"].contains(op) {
            let posts = payload?["tasks"] as? [[String:Any]] ?? []
            let title = op == "post" ? "Post \(posts.count) lab task\(posts.count == 1 ? "" : "s")?" : "Return the reviewed findings and evidence?"
            let material = op == "post" ? "This sends only the lab tasks and included shared context to " : "This sends the material in this review to "
            guard confirm(title,material+(sync.identity?.project ?? "your lab")+". Open calls and agent queues are visible to project members. Direct tasks are limited to participants and the lab server.","Send") else { throw StudioFailure("Cancelled. Nothing was posted.") }
          }
          reply(try await sync.tasks(op,body["id"] as? String,payload),nil)
        case "localTask", "planTasks":
          guard let id = body["id"] as? String, UUID(uuidString:id) != nil,
                let provider = body["provider"] as? String, ["codex","claude","copilot"].contains(provider),
                let question = body["prompt"] as? String, question.utf16.count <= 128000,
                !question.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty,
                let executable = Tools.paths(provider).first else {
            throw StudioFailure("Check the agent installation and provide a brief of up to 128,000 characters.")
          }
          if action == "planTasks" {
            // A fresh planning turn must never resume the research thread or dispatch tasks.
            let name = provider == "codex" ? "Codex" : provider == "claude" ? "Claude Code" : "GitHub Copilot"
            guard confirm("Review the plan with \(name)?",
              "Send the selected drafts and planning instructions (\(question.count) characters) for one read-only turn of up to three minutes. Your checkpoint and notebook history stay on this Mac. Provider usage and session logging apply. No tasks run or go to the lab.",
              "Plan once") else { throw StudioFailure("Planning cancelled. Your drafts are unchanged.") }
            reply(try await isolated(question,provider,executable,180),nil)
            return
          }
          guard let token = body["token"] as? String, var grant = approved, grant.token == token else {
            throw StudioFailure("Approve the remaining plan before running.")
          }
          if grant.persistent && sleeping {
            try await waitForWake(token)
            guard let resumed = approved, !turn.running else { throw StudioFailure("Runner busy.") }
            grant = resumed
          }
          let cycle = sleepCount
          let (job,prepared,seconds) = try grant.start(id:id,now:Date().timeIntervalSince1970)
          guard job.provider == provider, prepared == question else {
            try revoke()
            throw StudioFailure("The approved brief changed. Review the remaining plan.")
          }
          if grant.persistent { try persist(grant) }
          approved = grant
          let progress: LocalTurn.Progress = { [weak self] stage in
            guard let self, self.view.url == self.page else { return }
            self.view.callAsyncJavaScript("window.studioTaskActivity?.(id,stage)",
              arguments:["id":id,"stage":stage],in:nil,in:.page,completionHandler:nil)
          }
          progress("approved")
          do {
            let request = (grant.persistent ? Council.statusInstruction : "") + prepared + grant.anchorPrompt + (try grant.guidance(for:id))
            let out = try await isolated(request,provider,executable,seconds,progress:progress)
            guard approved?.token == token, let text = out["text"] as? String else { throw StudioFailure("Plan stopped.") }
            var finished = grant
            try finished.finish(id:id,text:text)
            if finished.persistent { try persist(finished) }
            approved = finished
            reply(out,nil)
          } catch {
            if approved?.token == token {
              if grant.persistent {
                try grant.interrupted(id:id)
                try persist(grant)
                approved = grant
                if cycle != sleepCount {
                  try await waitForWake(token)
                  throw StudioFailure("Turn interrupted while this Mac slept.")
                }
              } else { approved = nil }
            }
            throw error
          }
        case "contribute":
          reply(try await contribution(body),nil)
        case "checkpoint", "native":
          reply(try await research(action,body),nil)
        case "recent": recent(reply)
        case "lab": openLab(); reply(true,nil)
        case "reviews","review-create","review-revoke":
          guard !syncing else { throw StudioFailure("Wait for the current sync to finish.") }
          syncing = true
          defer { syncing = false }
          if !sync.linked { _ = try await link() }
          let id = body["id"] as? String
          if action == "review-create" {
            guard let title = body["title"] as? String,
              confirm("Copy a guest link for “"+String(title.prefix(180))+"”?",
              "Anyone with the link can read this snapshot and add comments for up to 7 days. It replaces any earlier link. Share privately.", "Create and copy")
              else { throw StudioFailure("No link created.") }
          }
          let response = try await sync.reviewAccess(action,id:id)
          if action == "review-create" {
            guard let key = response["token"] as? String,
              key.range(of:#"\Aros_review_[A-Za-z0-9_-]{43}\z"#,options:.regularExpression) != nil
              else { throw StudioFailure("Link not confirmed. Check access before retrying.") }
            let board = NSPasteboard.general
            board.prepareForNewContents(with:.currentHostOnly)
            board.setString("",forType:NSPasteboard.PasteboardType("org.nspasteboard.ConcealedType"))
            guard board.setString(origin+"/review.html#"+key,forType:.string)
              else { throw StudioFailure("Link created but copy failed. Replace it or revoke access.") }
            let version = board.changeCount
            DispatchQueue.main.asyncAfter(deadline:.now()+120) {
              if NSPasteboard.general.changeCount == version { NSPasteboard.general.clearContents() }
            }
            reply(["copied":true],nil)
          } else { reply(response,nil) }
        case "link","publish","remove","unlink":
          guard !syncing else { throw StudioFailure("Finish the current sync first.") }
          syncing = true
          defer { syncing = false }
          if action == "link" { reply(try await link(),nil) }
          else if action == "unlink" { try await sync.disconnect(login); reply(["linked":false,"remembered":false],nil) }
          else { try await publish(body,remove:action == "remove"); reply(["ok":true],nil) }
        default: throw StudioFailure("Unsupported Studio action.")
        }
      } catch { reply(nil,error.localizedDescription) }
    }
  }
}

extension Studio {
  private func studioDirectory(_ notebook:String) throws -> URL {
    let base:URL
    if let fixture { base = fixture }
    else {
      base = try FileManager.default.url(for:.applicationSupportDirectory,in:.userDomainMask,
        appropriateFor:nil,create:true).appendingPathComponent("Research OS")
    }
    return base.appendingPathComponent("Workspaces").appendingPathComponent(notebook)
  }

  private func chatFolder(_ directory:URL) -> String? {
    let resolved = directory.resolvingSymlinksInPath().standardizedFileURL
    guard let attrs = try? FileManager.default.attributesOfItem(atPath:resolved.path),
      attrs[.type] as? FileAttributeType == .typeDirectory,
      let device = attrs[.systemNumber] as? NSNumber, let inode = attrs[.systemFileNumber] as? NSNumber
    else { return nil }
    return "\(device):\(inode):\(resolved.path)"
  }

  private func legacyChats(_ saved:Any) -> ChatPermissions {
    guard let library = saved as? [String:Any], let rows = library["sessions"] as? [[String:Any]] else { return [:] }
    var result = ChatPermissions()
    for row in rows {
      guard let notebook = row["id"] as? String, UUID(uuidString:notebook) != nil,
        let provider = row["provider"] as? String, Self.chatProviders.contains(provider),
        let thread = (row["threads"] as? [String:String])?[provider], UUID(uuidString:thread) != nil,
        let history = row["messages"] as? [[String:Any]],
        history.indices.contains(where:{ i in
          i > 0 && history[i-1]["role"] as? String == "user" &&
          history[i]["role"] as? String == "assistant" && history[i]["provider"] as? String == provider
        }) else { continue }
      let ancestor = (row["branches"] as? [String:String])?[provider] ?? thread
      if let source = (row["continuation"] as? [String:Any])?["source"] as? String,
         source == provider + ":" + ancestor {
        // No background history scans. On first use, require the same source
        // and provider record in the native picker’s authorized history root.
        result[notebook] = [provider:.imported(thread:thread,source:source)]
      } else if let dir = try? studioDirectory(notebook), let folder = chatFolder(dir) {
        result[notebook] = [provider:.allowed(thread:thread,folder:folder)]
      }
    }
    return result
  }

  private func chatStatus(_ notebook:String) -> [String:[String]] {
    let records = chatPermissions[notebook] ?? [:]
    return ["providers":records.keys.filter{records[$0] != .blocked}.sorted(),
            "blocked":records.keys.filter{records[$0] == .blocked}.sorted()]
  }

  private func permitsChat(_ notebook:String,_ provider:String,_ thread:String?,_ directory:URL) -> Bool {
    guard let thread, let folder = chatFolder(directory) else { return false }
    return chatPermissions[notebook]?[provider] == .allowed(thread:thread,folder:folder)
  }

  private func setChat(_ notebook:String,_ provider:String,_ permission:ChatPermission) throws {
    let previous = chatPermissions
    chatPermissions[notebook,default:[:]][provider] = permission
    do { try write(state,revision,owner) }
    catch { chatPermissions = previous; throw error }
  }

  private func rememberChat(_ notebook:String,_ provider:String,_ thread:String,_ directory:URL) throws {
    guard UUID(uuidString:notebook) != nil, UUID(uuidString:thread) != nil, Self.chatProviders.contains(provider),
          let folder = chatFolder(directory) else { throw StudioFailure("Cannot remember this chat location.") }
    try setChat(notebook,provider,.allowed(thread:thread,folder:folder))
  }

  private func revokeChat(_ notebook:String,_ provider:String) throws {
    try setChat(notebook,provider,.blocked)
  }

  // Resolve the provider record from a UUID. Never accept a working directory,
  // executable, log path or arbitrary command supplied by web content.
  private func research(_ action:String,_ body:[String:Any]) async throws -> [String:Any] {
    guard let notebook = body["notebook"] as? String, UUID(uuidString:notebook) != nil,
          let library = state as? [String:Any], let rows = library["sessions"] as? [[String:Any]],
          let row = rows.first(where: {$0["id"] as? String == notebook}),
          let provider = body["provider"] as? String, ["codex","claude","copilot"].contains(provider),
          let question = body["question"] as? String, question.utf16.count <= 128000
    else { throw StudioFailure("Save the research notebook before continuing.") }
    let ids = row["threads"] as? [String:String] ?? [:]
    let id = ids[provider]
    let original = (row["continuation"] as? [String:Any])?["source"] as? String
    let branched = (row["branches"] as? [String:String])?[provider]
    let isOriginal = id != nil && (original == provider + ":" + (id ?? "") ||
      (branched != nil && original == provider + ":" + (branched ?? "")))
    let fm = FileManager.default
    var request:[String:Any] = ["provider":provider,"question":question]
    var directory:URL
    if let id {
      guard UUID(uuidString:id) != nil else { throw StudioFailure("Invalid session identifier.") }
      request["sessionId"] = id
    }
    if isOriginal {
      guard UserDefaults.standard.bool(forKey:"AllowLocalResearchDiscovery") else {
        throw StudioFailure("Choose Import session and allow local discovery to reconnect.")
      }
      let history = LocalHistory(home:fm.homeDirectoryForCurrentUser)
      let matches = await Task.detached { history.sessions().filter { $0.provider == provider && $0.id == id } }.value
      guard matches.count == 1, let source = matches.first, source.bytes <= LocalHistory.maximum else {
        throw StudioFailure("Couldn’t uniquely locate this session within the 64 MiB limit. Reopen it from Import session.")
      }
      request["path"] = source.url.path
      if let branched { request["ancestorId"] = branched }
      if action == "checkpoint" { return try await turn.adapter("research_memory",request) }
      guard let cwd = source.workspace, cwd.hasPrefix("/"), !cwd.isEmpty else {
        throw StudioFailure("The original project folder is missing from this session.")
      }
      directory = URL(fileURLWithPath:cwd,isDirectory:true)
      guard (try? directory.resourceValues(forKeys:[.isDirectoryKey]).isDirectory) == true else {
        throw StudioFailure("Reconnect the original project folder before resuming.")
      }
    } else {
      directory = try studioDirectory(notebook)
      if action == "checkpoint" {
        guard id != nil else { throw StudioFailure("Send a first question to start this conversation.") }
        if provider == "copilot" {
          var approved = [[String:String]]()
          let history = row["messages"] as? [[String:Any]] ?? []
          for i in history.indices where i > 0 {
            guard history[i]["role"] as? String == "assistant", history[i]["provider"] as? String == provider,
              history[i-1]["role"] as? String == "user", let q = history[i-1]["text"] as? String,
              let a = history[i]["text"] as? String else { continue }
            approved += [["role":"user","text":q],["role":"assistant","text":a]]
          }
          request["messages"] = approved
        }
        request["cwd"] = directory.path
        return try await turn.adapter("research_memory",request)
      }
      try fm.createDirectory(at:directory,withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
    }
    guard let executable = Tools.paths(provider).first, !question.isEmpty else {
      throw StudioFailure("Install and sign in to the selected agent first.")
    }
    let name = provider == "codex" ? "Codex" : provider == "copilot" ? "GitHub Copilot" : "Claude Code"
    let cross = body["handoff"] as? Bool == true
    // A submission review can intentionally go back to its original thread
    // while another agent is active. It has its own reviewed input, not a
    // cross-provider conversation handoff. Confirm that destination change.
    let changedProvider = (row["provider"] as? String).map { $0 != provider } ?? false
    let prior = chatPermissions[notebook]?[provider]
    guard let folder = chatFolder(directory) else { throw StudioFailure("Reconnect the project folder.") }
    let migrated = isOriginal && id != nil && original != nil &&
      prior == .imported(thread:id ?? "",source:original ?? "")
    let familiar = permitsChat(notebook,provider,id,directory)
    if (!familiar && !migrated) || (changedProvider && !cross) {
      let operation = cross ? "Send the reviewed handoff" : "Send your question"
      let location = isOriginal ? directory.path : "Studio’s separate project folder"
      guard confirm("Allow chat with \(name) in this notebook?",
        "\(operation) using your account in \(location). Future messages in this same conversation go directly to \(name). Provider usage and logging apply. Chat is read-only. Change this in Research settings.",
        cross ? "Allow and send handoff" : "Allow and send") else {
        throw StudioFailure("Cancelled. Your draft is still here.")
      }
    }
    guard chatPermissions[notebook]?[provider] == prior, chatFolder(directory) == folder else {
      throw StudioFailure("The chat permission or project folder changed. Review and send again.")
    }
    var run:[String:Any] = ["provider":provider,"prompt":question,"cwd":directory.path,"executable":executable]
    if let id { run["sessionId"] = id }
    var response:[String:Any]
    var fork = false
    let activityID = body["activityId"] as? String
    let progress: LocalTurn.Progress = { [weak self] stage in
      guard let self, let activityID, UUID(uuidString:activityID) != nil, self.view.url == self.page else { return }
      self.view.callAsyncJavaScript("window.studioChatActivity?.(id,stage)",
        arguments:["id":activityID,"stage":stage],in:nil,in:.page,completionHandler:nil)
    }
    do { response = try await turn.adapter("native_turn",run,progress:progress) }
    catch {
      guard provider == "codex", id != nil, error.localizedDescription.lowercased().contains("active writer") else { throw error }
      guard confirm("Codex has this conversation open",
        "Continue in a new Codex branch with the original history and project folder? Future questions in this notebook will use the branch. The original stays unchanged. Cancel to retry after closing the other session.",
        "Continue in a branch") else { throw StudioFailure("The original is still open. Your draft is saved.") }
      guard chatPermissions[notebook]?[provider] == prior, chatFolder(directory) == folder else {
        throw StudioFailure("The chat permission or project folder changed. Review and send again.")
      }
      run["forkIfBusy"] = true
      response = try await turn.adapter("native_turn",run,progress:progress)
      fork = response["forkedFrom"] as? String == id && response["sessionId"] as? String != id
    }
    guard let next = response["sessionId"] as? String, UUID(uuidString:next) != nil,
          fork || id == nil || next.lowercased() == id?.lowercased(), let answer = response["text"] as? String,
          !answer.isEmpty else { throw StudioFailure("The provider didn’t confirm the conversation ID. Check the original session.") }
    // A revoke during an in-flight turn always wins. Keep the successful
    // answer even if persistence fails. A later send then needs consent again.
    if (!familiar || fork), chatPermissions[notebook]?[provider] == prior, chatFolder(directory) == folder {
      try? rememberChat(notebook,provider,next.lowercased(),directory)
    }
    return ["text":answer,"sessionId":next.lowercased(),"forked":fork]
  }
}

extension Studio {
  private func contribution(_ body:[String:Any]) async throws -> [String:Any] {
    guard let id = body["id"] as? String, let question = body["prompt"] as? String,
      !question.isEmpty, question.utf16.count <= 128000 else { throw StudioFailure("Invalid task input.") }
    let task = try await sync.tasks("show",id,nil)
    guard task["owner"] as? Int == sync.identity?.member, task["status"] as? String == "running",
      let provider = task["runProvider"] as? String, ["codex","claude","copilot"].contains(provider),
      let executable = Tools.paths(provider).first, let revision = task["revision"] as? Int,
      revision == body["revision"] as? Int
      else { throw StudioFailure("Check your agent installation, task ownership and budget. Refresh the inbox before retrying.") }
    guard confirm("Run this task with "+provider+"?", "Sends the reviewed brief to your provider using your account in a separate folder. No original notebook or shell access. Up to five minutes, within the task budget. Review the result before returning it.", "Run once")
      else { throw StudioFailure("Run cancelled.") }
    let latest = try await sync.tasks("show",id,nil)
    guard latest["status"] as? String == "running", latest["revision"] as? Int == revision,
      let seconds = latest["remainingSeconds"] as? NSNumber, seconds.intValue > 1 else { throw StudioFailure("The task changed or its time ran out.") }
    return try await isolated(question,provider,executable,min(300,seconds.intValue-1))
  }

  private func isolated(_ question:String,_ provider:String,_ executable:String,_ limit:Int,review:Bool=false,progress:LocalTurn.Progress? = nil) async throws -> [String:Any] {
    let fm = FileManager.default
    let dir = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try fm.createDirectory(at:dir,withIntermediateDirectories:false,attributes:[.posixPermissions:0o700])
    defer { try? fm.removeItem(at:dir) }
    let stop = Task { @MainActor in
      try await Task.sleep(for:.seconds(limit),clock:.continuous)
      if !Task.isCancelled { turn.cancel() }
    }
    defer { stop.cancel() }
    var request:[String:Any]=["prompt":question,"provider":provider,"executable":executable,"cwd":dir.path]
    if review { request["reviewSeconds"]=limit }
    let answer = try await turn.adapter("native_turn",request,progress:progress)
    guard let text = answer["text"] as? String else { throw StudioFailure("No provider response.") }
    let digest = SHA256.hash(data:Data(text.utf8)).map{String(format:"%02x",$0)}.joined()
    return ["text":text,"digest":digest,"provider":provider]
  }
}

extension Studio {
  // Web content identifies the saved task only. File selection, provider,
  // time limit and output location are determined by the native process.
  private func workspaceTask(_ action:String,_ body:[String:Any]) async throws -> Any {
    guard let notebook = body["notebook"] as? String, UUID(uuidString:notebook) != nil,
      let id = body["id"] as? String, UUID(uuidString:id) != nil,
      let library = state as? [String:Any], let sessions = library["sessions"] as? [[String:Any]],
      let row = sessions.first(where:{ $0["id"] as? String == notebook }),
      let runs = row["localRuns"] as? [[String:Any]],
      let task = runs.flatMap({$0["tasks"] as? [[String:Any]] ?? []}).first(where:{$0["id"] as? String == id}),
      task["provider"] as? String == "codex" else { throw StudioFailure("Reopen the saved Codex task.") }
    let fm = FileManager.default
    let base = try fm.url(for:.applicationSupportDirectory,in:.userDomainMask,appropriateFor:nil,create:true)
      .appendingPathComponent("Research OS/Recovery").appendingPathComponent(notebook).appendingPathComponent(id)
    if action == "showWorkspace" || action == "resumeWorkspace" {
      guard let receipt = task["workspace"] as? [String:Any], let path = receipt["workspace"] as? String,
        path.hasPrefix(base.path + "/proposal-"), !path.hasSuffix(".app"),
        URL(fileURLWithPath:path).resolvingSymlinksInPath().deletingLastPathComponent().path == base.path,
        fm.fileExists(atPath:path + "/manifest.json") else { throw StudioFailure("The saved draft folder is unavailable.") }
      if action == "resumeWorkspace" {
        guard !turn.running, !recoveringWorkspace, approved == nil, workflow == nil,
          let digest = receipt["manifestDigest"] as? String,
          URL(fileURLWithPath:path).resolvingSymlinksInPath().path == path,
          URL(fileURLWithPath:path).deletingLastPathComponent().path == base.path
        else { throw StudioFailure("Wait for active work to finish and check the original workspace receipt.") }
        recoveringWorkspace = true
        defer { recoveringWorkspace = false }
        let result = try await turn.adapter("workspace_turn",["verify":true,"workspace":path,"manifestDigest":digest])
        guard result["valid"] as? Bool == true, let files = result["changed"] as? [String],
          files == receipt["changed"] as? [String] else { throw StudioFailure("The workspace no longer matches this task.") }
        return result
      }
      NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath:path + "/manifest.json")])
      return true
    }
    guard !recoveringWorkspace, !turn.running, approved == nil, workflow == nil,
      task["workspace"] == nil, let answer = task["answer"] as? String, !answer.isEmpty,
      let title = task["title"] as? String, let brief = task["description"] as? String,
      let minutes = task["budget"] as? Int, (1...600).contains(minutes),
      let executable = Tools.paths("codex").first, let scope = body["scope"] as? String,
      scope.count <= 160, !scope.contains(where:{$0.isNewline}) else {
        throw StudioFailure("Finish the current run and reopen a blocked task with Codex installed.")
    }
    recoveringWorkspace = true
    defer { recoveringWorkspace = false }
    let revisionAtStart = revision
    let picker = NSOpenPanel()
    picker.canChooseDirectories = false
    picker.allowsMultipleSelection = true
    picker.message = "Choose only the source and specifications needed for this task. Up to 12 text files, 100 KB total."
    picker.prompt = "Review sources"
    if UserDefaults.standard.bool(forKey:"AllowLocalResearchDiscovery"),
       let source = (row["continuation"] as? [String:Any])?["source"] as? String, source.hasPrefix("codex:") {
      let history = LocalHistory(home:fm.homeDirectoryForCurrentUser)
      let matches = await Task.detached { history.sessions().filter { "codex:" + ($0.id ?? "") == source && $0.provider == "codex" } }.value
      if matches.count == 1, let cwd = matches.first?.workspace, cwd.hasPrefix("/") {
        picker.directoryURL = URL(fileURLWithPath:cwd,isDirectory:true)
      }
    }
    guard picker.runModal() == .OK else { return ["cancelled":true] }
    let files = picker.urls.map(\.path)
    let preview = try await turn.adapter("workspace_turn",["preview":true,"files":files])
    guard let fingerprint = preview["fingerprint"] as? String, let sources = preview["sources"] as? [[String:Any]],
      let bytes = preview["bytes"] as? Int else { throw StudioFailure("Could not preview the selected files.") }
    let names = sources.compactMap{$0["name"] as? String}.joined(separator:", ")
    let criteria = (task["criteria"] as? [String] ?? []).joined(separator:"\n")
    let seconds = min(minutes,5)*60
    let prompt = """
    Recover the blocked task using the selected source. Propose a minimal working implementation and focused synthetic tests.
    For Python include a top-level test_*.py using standard-library unittest with flat imports. Preserve existing implementations where possible. If they already exist, harden the relevant boundary and test it.
    No experiment runs, new dependencies, real data or expansion of scope. Follow the selected specification within these limits.
    Task: \(title)
    Brief: \(brief)
    Criteria: \(criteria)
    Comparison limit: \(scope.isEmpty ? "Stay within the task as written" : scope)
    """
    guard prompt.count <= 16000 else { throw StudioFailure("Shorten the task brief before recovery.") }
    let detail = """
    \(title) · \(scope.isEmpty ? "Saved task scope" : scope)
    \(names) (\(bytes) bytes)

    Send these files, the saved task brief and criteria to one fresh Codex turn for up to \(seconds/60) min. Provider usage and logging apply. No notebook history or lab sync.

    Studio saves source and proposed changes as plain files in a private folder on this Mac. Originals stay unchanged. Optional checks run proposed Python tests once in offline Docker for up to 10 seconds within this budget.
    """
    let alert = NSAlert()
    alert.messageText = "Prepare an isolated draft?"
    alert.informativeText = detail
    alert.addButton(withTitle:"Prepare draft")
    alert.addButton(withTitle:"Cancel").keyEquivalent = "\u{1b}"
    alert.showsSuppressionButton = true
    alert.suppressionButton?.title = "Run generated Python tests in offline Docker"
    alert.suppressionButton?.state = .off
    guard alert.runModal() == .alertFirstButtonReturn else { return ["cancelled":true] }
    let checkTests = alert.suppressionButton?.state == .on
    guard revision == revisionAtStart, !turn.running, approved == nil, workflow == nil else {
      throw StudioFailure("The notebook changed. Review the task again.")
    }
    let stop = Task { @MainActor in
      try await Task.sleep(for:.seconds(seconds),clock:.continuous)
      if !Task.isCancelled { turn.cancel() }
    }
    defer { stop.cancel() }
    let progress: LocalTurn.Progress = { [weak self] stage in
      guard let self, self.view.url == self.page else { return }
      self.view.callAsyncJavaScript("window.studioWorkspaceActivity?.(id,stage)",
        arguments:["id":id,"stage":stage],in:nil,in:.page,completionHandler:nil)
    }
    progress("started")
    return try await turn.adapter("workspace_turn",["files":files,"fingerprint":fingerprint,
      "executable":executable,"provider":"codex","seconds":seconds,"prompt":prompt,"outputRoot":base.path,"checkTests":checkTests],progress:progress)
  }
}

// Public resources only. The bridge accepts no destination URL, search text or notebook data.
enum VenueSource {
  static func url(_ key:String) -> URL? {
    let links=[
      "icml":"https://icml.cc/Conferences/2027/Dates",
      "acl":"https://2027.aclweb.org/calls/main/",
      "colt":"https://www.learningtheory.org/colt2027/cfp.html",
      "ijcai":"https://2027.ijcai.org/ijcai-2027-call-for-papers-main-track/",
      "icml-stats":"https://media.icml.cc/Conferences/ICML2026/ICML2026_Fact_Sheet.pdf",
      "acl-stats":"https://aclanthology.org/2026.acl-long.0.pdf",
      "calendar":"https://ccfddl.com/"
    ]
    if let link=links[key] { return URL(string:link) }
    guard key.range(of:#"\A(?:(?:icml|colt)/[a-z0-9-]{1,60}|(?:acl|ijcai)/[0-9]{1,5})\z"#,options:.regularExpression) != nil else {return nil}
    let id=key.split(separator:"/")[1]
    if key.hasPrefix("acl/") {return URL(string:"https://aclanthology.org/2026.acl-long.\(id)/")}
    if key.hasPrefix("ijcai/") {return URL(string:"https://ijcai.org/proceedings/2026/\(id)")}
    let volume=key.hasPrefix("icml/") ? "306":"336"
    return URL(string:"https://proceedings.mlr.press/v\(volume)/\(id).html")
  }
  private final class NoRedirect:NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
      completionHandler(nil)
    }
  }
  static func refresh() async throws -> String {
    let cfg=URLSessionConfiguration.ephemeral
    cfg.httpShouldSetCookies=false
    cfg.urlCredentialStorage=nil
    cfg.timeoutIntervalForResource=20
    let session=URLSession(configuration:cfg,delegate:NoRedirect(),delegateQueue:nil)
    defer { session.invalidateAndCancel() }
    let target=URL(string:"https://ccfddl.com/conference/allconf.json")!
    let (bytes,response)=try await session.bytes(from:target)
    guard (response as? HTTPURLResponse)?.statusCode==200, response.expectedContentLength<=4000000 else {
      throw URLError(.badServerResponse)
    }
    var data=Data()
    for try await byte in bytes {
      guard data.count<4000000 else {throw URLError(.dataLengthExceedsMaximum)}
      data.append(byte)
    }
    guard let json=String(data:data,encoding:.utf8) else {throw URLError(.cannotDecodeContentData)}
    return json
  }
}
