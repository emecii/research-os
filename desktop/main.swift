import AppKit
import WebKit

let origin = "https://107.170.16.15"
let landing = URL(string: origin + "/?view=sessions")!

func trusted(_ url: URL?, path: String = "/") -> Bool {
  guard let url else { return false }
  return url.scheme == "https" && url.host == "107.170.16.15" && (url.port ?? 443) == 443
    && url.user == nil && url.password == nil
    && (url.path == path || (url.path.isEmpty && path == "/"))
}

struct Tools {
  static let dirs = [
    NSHomeDirectory() + "/.local/bin", "/opt/homebrew/bin", "/usr/local/bin",
    "/Applications/Docker.app/Contents/Resources/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin",
  ]
  static func paths(_ tool: String) -> [String] {
    dirs.map { $0 + "/" + tool }.filter { FileManager.default.isExecutableFile(atPath: $0) }
  }
  static let python = paths("python3").first { path in
    let check = Process()
    check.executableURL = URL(fileURLWithPath: path)
    check.arguments = ["-I", "-B", "-c", "import sys; sys.exit(sys.version_info < (3, 11))"]
    check.standardOutput = FileHandle.nullDevice
    check.standardError = FileHandle.nullDevice
    do {
      try check.run()
      check.waitUntilExit()
      return check.terminationStatus == 0
    } catch { return false }
  }
}

struct Launch: Decodable {
  let session: Int
  let harness: String
  let model: String
  let token: String
  let experiments: Bool?
  let autonomy: Bool?

  init?(_ body: [String: Any]) {
    guard
      Set(body.keys).isSubset(of: [
        "action", "session", "harness", "model", "token", "experiments", "autonomy",
      ]),
      let raw = try? JSONSerialization.data(withJSONObject: body),
      let input = try? JSONDecoder().decode(Self.self, from: raw),
      (1...9_007_199_254_740_991).contains(input.session),
      ["codex", "claude"].contains(input.harness),
      input.model.range(of: #"\A[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}\z"#, options: .regularExpression)
        != nil,
      input.token.range(of: #"\Aros_agent_[A-Za-z0-9_-]{43}\z"#, options: .regularExpression)
        != nil,
      input.autonomy != true || input.experiments == true
    else { return nil }
    self = input
  }
  var payload: [String: Any] {
    [
      "session": session, "url": origin, "harness": harness, "model": model, "token": token,
      "experiments": experiments ?? false, "autonomy": autonomy ?? false,
    ]
  }
}

@MainActor final class Job {
  let task = Process()
  let output = Pipe()
  var state = "starting"
  var pending = Data()

  func update(_ bytes: Data) {
    pending.append(bytes)
    while let end = pending.firstIndex(of: 10) {
      let line = pending.prefix(upTo: end)
      pending.removeSubrange(...end)
      if let event = try? JSONSerialization.jsonObject(with: line) as? [String: Any],
        let value = event["state"] as? String,
        ["starting", "connected", "reconnecting", "stopped", "denied", "error"].contains(value)
      {
        state = value
      }
    }
    if pending.count > 8192 { pending.removeAll() }
  }
  func stop() {
    output.fileHandleForReading.readabilityHandler = nil
    if task.isRunning { task.terminate() }
  }
}

@MainActor
final class Desktop: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate,
  WKUIDelegate, WKScriptMessageHandlerWithReply, WKDownloadDelegate
{
  private var studio: Studio?
  private var window: NSWindow!
  private var web: WKWebView!
  private var jobs: [Int: Job] = [:]
  private var approved = false
  private var refreshing = false
  private var picker: RecentPicker?
  private let discoveryKey = "AllowLocalResearchDiscovery"
  @objc func forgetDiscovery() {
    UserDefaults.standard.removeObject(forKey: discoveryKey)
    picker?.close(nil)
    studio?.forget()
  }
  private func openHistory(_ reply: @escaping (Any?, String?) -> Void) {
    guard !smoke, picker == nil, window.attachedSheet == nil else { return reply(nil,nil) }
    if !UserDefaults.standard.bool(forKey:discoveryKey) {
      let alert = NSAlert()
      alert.messageText = "Show recent research on this Mac?"
      alert.informativeText = "Research OS reads session titles and excerpts in the local Codex and Claude Code folders. Only messages and a title you explicitly choose enter the lab page. Revoke access under Research → Forget history permission."
      alert.addButton(withTitle:"Show recent sessions")
      alert.addButton(withTitle:"Browse a file instead")
      alert.addButton(withTitle:"Cancel").keyEquivalent = "\u{1b}"
      switch alert.runModal() {
      case .alertFirstButtonReturn: UserDefaults.standard.set(true,forKey:discoveryKey)
      case .alertSecondButtonReturn: return reply(["browse":true],nil)
      default: return reply(nil,nil)
      }
    }
    guard trusted(web.url), let panel = RecentPicker(history: LocalHistory(
      home:FileManager.default.homeDirectoryForCurrentUser.resolvingSymlinksInPath()))
    else { return reply(["browse":true],nil) }
    picker = panel
    panel.present(window) { [weak self] selection in
      self?.picker = nil
      reply(selection,nil)
    }
  }
  private let smoke = CommandLine.arguments.contains("--smoke-test")

  func applicationDidFinishLaunching(_ notification: Notification) {
    if CommandLine.arguments.contains("--check-continue") { verifyRecentPicker(quick:true); return }
    if CommandLine.arguments.contains("--check-recent") { verifyRecentPicker(); return }
    if CommandLine.arguments.contains("--check-offline") { checkOfflineStudio(); return }
    let menu = NSMenu()
    let app = NSMenu()
    app.addItem(
      withTitle: "About Research OS",
      action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
    app.addItem(.separator())
    app.addItem(
      withTitle: "Quit Research OS", action: #selector(NSApplication.terminate(_:)),
      keyEquivalent: "q")
    menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = app
    let edit = NSMenu(title: "Edit")
    for (name, action, key) in [
      ("Undo", "undo:", "z"), ("Redo", "redo:", "Z"), ("Cut", "cut:", "x"),
      ("Copy", "copy:", "c"), ("Paste", "paste:", "v"), ("Select All", "selectAll:", "a"),
    ] {
      edit.addItem(withTitle: name, action: NSSelectorFromString(action), keyEquivalent: key)
    }
    menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = edit
    let agents = NSMenu(title: "Research")
    agents.addItem(withTitle:"On this Mac",action:#selector(localWindow),keyEquivalent:"1").target = self
    agents.addItem(withTitle:"Shared lab…",action:#selector(sharedWindow),keyEquivalent:"2").target = self
    agents.addItem(withTitle: "Forget history permission", action: #selector(forgetDiscovery), keyEquivalent: "").target = self
    agents.addItem(withTitle: "Reload", action: #selector(reload), keyEquivalent: "r").target = self
    agents.addItem(withTitle: "Local agents…", action: #selector(showStatus), keyEquivalent: ",")
      .target = self
    agents.addItem(
      withTitle: "Stop all local runners", action: #selector(stopEveryRunner), keyEquivalent: ""
    ).target = self
    menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = agents
    NSApp.mainMenu = menu
    if smoke { sharedWindow() }
    else { localWindow() }
  }

  @objc func localWindow() {
    if studio == nil { studio = Studio { [weak self] in self?.sharedWindow() } }
    studio?.show()
  }
  @objc func sharedWindow() {
    if let window { window.makeKeyAndOrderFront(nil); return }
    let config = WKWebViewConfiguration()
    config.userContentController.addScriptMessageHandler(
      self, contentWorld: .page, name: "researchOS")
    if let url = Bundle.main.url(forResource:"recent-bridge",withExtension:"js"),
       let source = try? String(contentsOf:url, encoding:.utf8) {
      config.userContentController.addUserScript(WKUserScript(source:source, injectionTime:.atDocumentEnd,forMainFrameOnly:true))
    }
    web = WKWebView(frame: .zero, configuration: config)
    web.navigationDelegate = self
    web.uiDelegate = self
    window = NSWindow(
      contentRect: NSRect(x: 0, y: 0, width: 1200, height: 800),
      styleMask: [.titled, .closable, .resizable, .miniaturizable], backing: .buffered, defer: false
    )
    window.title = "Research OS · Shared lab · Saved on server"
    window.isReleasedWhenClosed = false
    window.minSize = NSSize(width: 560, height: 480)
    window.contentView = web
    window.delegate = self
    window.center()
    window.setFrameAutosaveName("ResearchWorkspace")
    if !smoke {
      window.makeKeyAndOrderFront(nil)
      NSApp.activate(ignoringOtherApps: true)
    } else {
      DispatchQueue.main.asyncAfter(deadline: .now() + 30) { exit(2) }
    }
    web.load(URLRequest(url:landing))
  }

  @objc func reload() {
    if let studio, studio.window.isKeyWindow {
      studio.reloadIfIdle()
    } else if let web { web.load(URLRequest(url: trusted(web.url) ? web.url! : landing)) }
  }
  func application(_ application:NSApplication, open urls:[URL]) {
    if urls.count == 1, let url = urls.first { studio?.receiveLink(url) }
  }
  func applicationShouldHandleReopen(_ sender:NSApplication, hasVisibleWindows visible:Bool) -> Bool {
    if !visible { localWindow() }
    return true
  }
  func applicationShouldTerminate(_ sender:NSApplication) -> NSApplication.TerminateReply {
    guard let studio else { return .terminateNow }
    DispatchQueue.main.async { studio.flush { ok in sender.reply(toApplicationShouldTerminate:ok) } }
    return .terminateLater
  }
  func windowWillClose(_ notification: Notification) {
    if let closing = notification.object as? NSWindow, closing === window {
      stopAll()
      if let studio { studio.show() }
    }
  }
  // Studio decides whether to quit or hide in windowShouldClose. AppKit
  // must not terminate a hidden, still-running local plan.
  func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
  func applicationWillTerminate(_ notification: Notification) { studio?.stop(); stopAll() }
  @objc func stopEveryRunner() { studio?.stop(revoking:true); stopAll() }
  @objc func stopAll() {
    picker?.close(nil)
    for job in jobs.values { job.stop() }
    jobs.removeAll()
    approved = false
  }
  func status() -> [String: Any] {
    [
      "codex": !Tools.paths("codex").isEmpty, "claude": !Tools.paths("claude").isEmpty,
      "docker": !Tools.paths("docker").isEmpty, "python": Tools.python != nil,
      "approved": approved, "sessions": jobs.filter { $0.value.task.isRunning }.keys.sorted(),
      "states": Dictionary(uniqueKeysWithValues: jobs.map { (String($0.key), $0.value.state) }),
    ]
  }
  @objc func showStatus() {
    let info = status()
    let dialog = NSAlert()
    dialog.messageText = "Local agents"
    dialog.informativeText =
      ["codex", "claude", "python", "docker"].map {
        $0.capitalized + (info[$0] as? Bool == true ? "    Detected" : "    Missing")
      }.joined(separator: "\n") + "\n\n"
      + jobs.keys.sorted().map {
        "Session #\($0)    \(jobs[$0]!.state)"
      }.joined(separator: "\n")
      + "\n\nClosing Research OS stops desktop runners. Login companions run separately."
    dialog.runModal()
  }
  func authorize(_ input: Launch) -> Bool {
    guard !smoke else { return false }
    if approved && input.experiments != true { return true }
    let dialog = NSAlert()
    dialog.messageText =
      input.experiments == true
      ? "Allow experiments in session #\(input.session)?" : "Use this Mac for Research OS?"
    var message =
      "The Research OS pilot at \(origin) can run Codex or Claude Code for your sessions while this window is open. Session content goes to the selected provider and uses your signed-in account."
    if input.experiments == true {
      message += "\n\nSession #\(input.session) may also run Python scripts in Docker."
      if input.autonomy == true {
        message += " This includes agent-generated scripts within budgets you approve on the board."
      }
    }
    dialog.informativeText =
      message
      + "\n\nStarting \(input.harness) · \(input.model). Use Research → Stop all local runners to withdraw permission."
    dialog.addButton(withTitle: "Allow")
    dialog.addButton(withTitle: "Cancel").keyEquivalent = "\u{1b}"
    let ok = dialog.runModal() == .alertFirstButtonReturn
    if ok { approved = true }
    return ok
  }
  func start(_ input: Launch) -> String? {
    guard Tools.python != nil else { return "Install Python 3.11 or later before connecting." }
    guard !Tools.paths(input.harness).isEmpty else {
      return "Install and sign in to the selected CLI."
    }
    if input.experiments == true && Tools.paths("docker").isEmpty {
      return "Install Docker to run experiments."
    }
    guard !refreshing else { return "A desktop request is pending." }
    refreshing = true
    defer { refreshing = false }
    jobs = jobs.filter { $0.value.task.isRunning }
    guard jobs.count < 8 || jobs[input.session] != nil else {
      return "Stop an existing desktop session first."
    }
    guard authorize(input), trusted(web.url) else { return "Local access was not approved." }
    return spawn(input)
  }

  private func spawn(_ input: Launch) -> String? {
    guard let python = Tools.python,
      let script = Bundle.main.url(
        forResource: "desktop_runner", withExtension: "py", subdirectory: "runner"),
      var body = try? JSONSerialization.data(withJSONObject: input.payload)
    else { return "Rebuild the desktop application." }
    body.append(10)
    let job = Job()
    let pipe = Pipe()
    job.task.arguments = ["-I", "-B", "-u", script.path]
    job.task.executableURL = URL(fileURLWithPath: python)
    job.task.environment = [
      "PATH": Tools.dirs.joined(separator: ":"), "HOME": NSHomeDirectory(),
      "LANG": "en_US.UTF-8", "TMPDIR": NSTemporaryDirectory(), "USER": NSUserName(),
    ]
    job.task.currentDirectoryURL = FileManager.default.temporaryDirectory
    job.task.standardInput = pipe
    job.task.standardOutput = job.output
    job.task.standardError = FileHandle.nullDevice
    job.output.fileHandleForReading.readabilityHandler = { [weak job] handle in
      let bytes = handle.availableData
      if bytes.isEmpty {
        handle.readabilityHandler = nil
        return
      }
      DispatchQueue.main.async { [weak job] in job?.update(bytes) }
    }
    job.task.terminationHandler = { [weak job] task in
      DispatchQueue.main.async { [weak job] in
        if let job, !["denied", "error"].contains(job.state) {
          job.state = task.terminationStatus == 0 ? "stopped" : "error"
        }
      }
    }
    do {
      try job.task.run()
      try pipe.fileHandleForWriting.write(contentsOf: body)
      try pipe.fileHandleForWriting.close()
    } catch {
      job.stop()
      return "Unable to launch the local agent."
    }
    jobs[input.session]?.stop()
    jobs[input.session] = job
    return nil
  }

  func userContentController(
    _ userContentController: WKUserContentController, didReceive message: WKScriptMessage,
    replyHandler: @escaping (Any?, String?) -> Void
  ) {
    let source = message.frameInfo.securityOrigin
    guard message.webView === web, message.frameInfo.isMainFrame, trusted(web.url),
      source.protocol == "https", source.host == "107.170.16.15", [0, 443].contains(source.port),
      let body = message.body as? [String: Any], let action = body["action"] as? String
    else {
      return replyHandler(nil, "Untrusted request")
    }
    switch action {
    case "recent": return openHistory(replyHandler)
    case "status": break
    case "stopAll": stopAll()
    case "stop":
      guard let id = body["session"] as? Int else { return replyHandler(nil, "Invalid session") }
      jobs.removeValue(forKey: id)?.stop()
    case "start":
      guard let input = Launch(body) else { return replyHandler(nil, "Invalid agent request") }
      if let error = start(input) { return replyHandler(nil, error) }
    default: return replyHandler(nil, "Unknown action")
    }
    replyHandler(status(), nil)
  }
  func webView(
    _ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
    decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
  ) {
    guard let url = action.request.url else { return decisionHandler(.cancel) }
    if action.shouldPerformDownload && action.sourceFrame.isMainFrame && trusted(webView.url)
      && (url.absoluteString.hasPrefix("blob:" + origin + "/") || trusted(url, path: "/agent.pyz"))
    {
      return decisionHandler(.download)
    }
    decisionHandler(action.targetFrame?.isMainFrame == true && trusted(url) ? .allow : .cancel)
  }
  func webView(
    _ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
    decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void
  ) {
    decisionHandler(response.isForMainFrame && trusted(response.response.url) ? .allow : .cancel)
  }
  func webView(
    _ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload
  ) {
    download.delegate = self
  }
  func download(
    _ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String,
    completionHandler: @escaping (URL?) -> Void
  ) {
    guard trusted(web.url), let url = response.url,
      trusted(url, path: "/agent.pyz") || url.absoluteString.hasPrefix("blob:" + origin + "/")
    else { return completionHandler(nil) }
    let panel = NSSavePanel()
    panel.nameFieldStringValue = (suggestedFilename as NSString).lastPathComponent
    panel.beginSheetModal(for: window) { answer in
      completionHandler(answer == .OK ? panel.url : nil)
    }
  }
  func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
               initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
    guard trusted(webView.url), frame.isMainFrame else { return completionHandler(nil) }
    let panel = NSOpenPanel()
    panel.canChooseDirectories = false
    panel.allowsMultipleSelection = parameters.allowsMultipleSelection
    panel.beginSheetModal(for:window) { result in completionHandler(result == .OK ? panel.urls : nil) }
  }
  func webView(
    _ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
    initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void
  ) {
    guard trusted(webView.url), frame.isMainFrame else { return completionHandler(false) }
    let dialog = NSAlert()
    dialog.messageText = "Research OS pilot"
    dialog.informativeText = message
    dialog.addButton(withTitle: "OK")
    dialog.addButton(withTitle: "Cancel")
    completionHandler(dialog.runModal() == .alertFirstButtonReturn)
  }
  func webView(
    _ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
    withError error: Error
  ) {
    if smoke { exit(3) }
    let alert = NSAlert()
    alert.messageText = "Couldn’t connect to Research OS"
    alert.informativeText = "Check your network and use Research → Reload to reconnect."
    alert.runModal()
  }
  private func waitForDenial(_ id: Int) {
    if jobs[id]?.state == "denied" {
      stopAll()
      print("Scoped credential rejection verified")
      exit(0)
    }
    DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) { self.waitForDenial(id) }
  }
  func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
    guard smoke else { return }
    webView.callAsyncJavaScript(
      """
          const bridge = window.webkit.messageHandlers.researchOS;
          const status = await bridge.postMessage({action:'status'});
          if (!document.getElementById('token') || status.sessions.length || status.approved) throw Error('Unexpected initial state');
          for (let invalid of [{action:'exec'}, {action:'start',session:1,harness:'custom'}, {action:'start',session:1,harness:'codex',model:'-h',token:'ros_agent_'+'a'.repeat(43)}]) {
              let blocked = false;
              try { await bridge.postMessage(invalid) } catch(e) { blocked = true }
              if (!blocked) throw Error('Invalid launch accepted');
          }
          return JSON.stringify(status);
      """, arguments: [:], in: nil, in: .page
    ) { result in
      switch result {
      case .success(let value):
        print(value)
        // Fixed invalid credentials exercise the child and its stdin pipe.
        // No real user data or CLI prompt can be provided through this mode.
        let probe = Launch([
          "session": 9_007_199_254_740_991, "harness": "codex", "model": "test",
          "token": "ros_agent_" + String(repeating: "X", count: 43),
        ])!
        guard !trusted(URL(string: origin + ".example.com/")),
          !trusted(URL(string: origin + "/api/sessions")),
          !trusted(URL(string: "http://107.170.16.15/")),
          self.spawn(probe) == nil
        else { exit(5) }
        self.waitForDenial(probe.session)
      case .failure(let error):
        print(error)
        exit(4)
      }
    }
  }
}

signal(SIGPIPE, SIG_IGN)
MainActor.assumeIsolated {
  let app = NSApplication.shared
  let desktop = Desktop()
  app.delegate = desktop
  app.setActivationPolicy(CommandLine.arguments.contains("--smoke-test") ? .accessory : .regular)
  withExtendedLifetime(desktop) { app.run() }
}
