import AppKit
import WebKit

struct LocalHistory {
  struct Entry {
    let url: URL
    let provider: String
    let date: Date
    let title: String
    let project: String
    let id: String?
    let bytes: Int
    let workspace: String?
    var display: [String: Any] {
      ["provider": provider, "title": title, "project": project,
       "timestamp": date.timeIntervalSince1970 * 1000, "bytes": bytes, "canResume": id != nil, "sessionId":id ?? ""]
    }
  }
  let home: URL
  init(home: URL) {
    if let canonical = realpath(home.path, nil) {
      self.home = URL(fileURLWithPath: String(cString: canonical), isDirectory:true)
      free(canonical)
    } else { self.home = home }
  }
  static let maximum = 64 * 1024 * 1024
  // Read only ordinary files below the two fixed roots. Never follow a link
  // supplied by a project, or accept a filename from either web view.
  private func read(_ url: URL, limit: Int) -> Data? {
    let fd = open(url.path, O_NOFOLLOW_ANY | O_RDONLY | O_NONBLOCK | O_CLOEXEC)
    guard fd >= 0 else { return nil }
    let handle = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
    defer { try? handle.close() }
    var info = stat()
    guard fstat(fd, &info) == 0, (info.st_mode & S_IFMT) == S_IFREG,
          info.st_nlink == 1 else { return nil }
    return try? handle.read(upToCount: limit)
  }
  func transcript(_ entry: Entry) -> String? {
    guard entry.bytes <= Self.maximum, let data = read(entry.url, limit: Self.maximum + 1),
          data.count <= Self.maximum else { return nil }
    return String(data: data, encoding: .utf8)
  }
  private func records(_ file: URL, _ limit: Int) -> [[String: Any]] {
    guard let data = read(file, limit: limit) else { return [] }
    return data.split(separator: 10).compactMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
  }
  func sessions() -> [Entry] {
    let manager = FileManager.default
    var names = [String: String]()
    for line in records(home.appendingPathComponent(".codex/session_index.jsonl"), 4 * 1024 * 1024) {
      if let id = line["id"] as? String, let title = line["thread_name"] as? String {
        names[id.lowercased()] = title
      }
    }
    var result = [Entry]()
    for (provider, path) in [("codex", ".codex/sessions"), ("claude", ".claude/projects")] {
      let root = home.appendingPathComponent(path)
      let fd = open(root.path, O_NOFOLLOW_ANY | O_DIRECTORY | O_RDONLY | O_CLOEXEC)
      guard fd >= 0 else { continue }
      close(fd)
      guard let files = manager.enumerator(at: root, includingPropertiesForKeys:
            [.contentModificationDateKey, .fileSizeKey, .isRegularFileKey, .isSymbolicLinkKey],
            options: [.skipsHiddenFiles, .skipsPackageDescendants]) else { continue }
      for case let url as URL in files {
        if url.lastPathComponent == "subagents" { files.skipDescendants(); continue }
        guard url.pathExtension == "jsonl", !url.lastPathComponent.hasPrefix("agent-"),
              provider != "codex" || url.lastPathComponent.hasPrefix("rollout-"),
              let values = try? url.resourceValues(forKeys: [
                .isRegularFileKey, .isSymbolicLinkKey, .fileSizeKey, .contentModificationDateKey]),
              values.isRegularFile == true, values.isSymbolicLink != true,
              let bytes = values.fileSize, bytes > 0, let date = values.contentModificationDate
        else { continue }
        let stem = url.deletingPathExtension().lastPathComponent
        let id = UUID(uuidString: String(stem.suffix(36)))?.uuidString.lowercased()
        var title = provider == "codex" ? names[id ?? ""] ?? "" : ""
        var project = "", first = "", nested = false, workspace: String? = nil
        for row in records(url, 65536) {
          let payload = row["payload"] as? [String: Any] ?? [:]
          if row["isSidechain"] as? Bool == true ||
              (payload["source"] as? [String: Any])?["subagent"] != nil {
            nested = true
            break
          }
          if project.isEmpty, let cwd = (payload["cwd"] ?? row["cwd"]) as? String {
            workspace = cwd
            project = (cwd as NSString).lastPathComponent
          }
          if provider == "codex", title.isEmpty, let name = payload["title"] as? String { title = name }
          if provider == "claude", let name = row["customTitle"] as? String { title = name }
          if first.isEmpty {
            let message = row["message"] as? [String: Any] ?? payload
            let content = message["content"]
            let text = (payload["type"] as? String == "user_message" ? payload["message"] as? String : nil)
              ?? (message["role"] as? String == "user" ? (content as? String ??
                (content as? [[String:Any]])?.first?["text"] as? String) : nil)
            if let t = text?.trimmingCharacters(in:.whitespacesAndNewlines),
               !t.hasPrefix("<"), !t.hasPrefix("# AGENTS"), !t.hasPrefix("# Files") {
              first = String(t.prefix(96))
            }
          }
        }
        if nested { continue }
        if title.isEmpty { title = first.isEmpty ? "Untitled conversation" : first }
        let clean = title.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
        result.append(Entry(url:url, provider:provider, date:date, title:String(clean.prefix(150)),
                            project:project, id:id, bytes:bytes, workspace:workspace))
      }
    }
    return result.sorted { $0.date > $1.date }
  }
}

@MainActor
final class RecentPicker: NSObject, WKScriptMessageHandlerWithReply, WKNavigationDelegate {
  private let localOnly: Bool
  private let history: LocalHistory
  private var entries = [LocalHistory.Entry]()
  private let panel: NSPanel
  private let view: WKWebView
  private let page: URL
  private var finish: ((Any?) -> Void)?
  private var reading = false

  init?(history: LocalHistory, localOnly: Bool = false) {
    self.localOnly = localOnly
    guard let file = Bundle.main.url(forResource: "index", withExtension: "html", subdirectory: "recent") else {return nil}
    page = file
    self.history = history
    let config = WKWebViewConfiguration()
    config.websiteDataStore = .nonPersistent()
    view = WKWebView(frame:.zero, configuration:config)
    panel = NSPanel(contentRect:NSRect(x:0,y:0,width:760,height:640),
                    styleMask:[.titled,.resizable], backing:.buffered, defer:false)
    super.init()
    panel.title = "Continue existing research"
    panel.minSize = NSSize(width:480,height:390)
    panel.contentView = view
    view.navigationDelegate = self
    view.configuration.userContentController.addScriptMessageHandler(self, contentWorld:.page, name:"localHistory")
  }

  func present(_ window: NSWindow, completion: @escaping (Any?) -> Void) {
    finish = completion
    panel.setContentSize(NSSize(width:min(760,window.frame.width-24),height:min(640,window.frame.height-70)))
    window.beginSheet(panel) { [weak self] _ in self?.close(nil) }
    view.loadFileURL(page, allowingReadAccessTo:page.deletingLastPathComponent())
  }
  func close(_ value: Any?) {
    guard let done = finish else { return }
    finish = nil
    view.configuration.userContentController.removeScriptMessageHandler(forName:"localHistory",contentWorld:.page)
    panel.sheetParent?.endSheet(panel)
    done(value)
  }
  func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
               decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
    decisionHandler(action.request.url == page && action.targetFrame?.isMainFrame == true ? .allow : .cancel)
  }
  func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error:Error) { close(nil) }
  func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { close(nil) }

  func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                             replyHandler: @escaping (Any?, String?) -> Void) {
    guard message.webView === view, message.frameInfo.isMainFrame, view.url == page, finish != nil,
          let body = message.body as? [String:Any], let action = body["action"] as? String
    else {return replyHandler(nil,"Invalid request")}
    switch action {
    case "cancel", "browse":
      replyHandler(true,nil)
      close(action == "browse" ? ["browse":true] : nil)
    case "quick":
      guard localOnly, let index = body["index"] as? Int, entries.indices.contains(index),
            let brief = body["brief"] as? [String:Any],
            let text = brief["text"] as? String, (1...8000).contains(text.utf16.count),
            let kind = brief["kind"] as? String, ["summary","excerpts"].contains(kind),
            let count = brief["count"] as? Int, count > 0
      else { return replyHandler(nil,"Invalid local context") }
      let entry = entries[index]
      replyHandler(true,nil)
      close(["provider":entry.provider, "title":entry.title,"sessionId":entry.id ?? "", "native":entry.id != nil,
             "brief":["text":text,"kind":kind,"count":count]] as [String:Any])
    case "continue":
      guard let result = body["selection"] as? [String:Any],
            let items = result["messages"] as? [[String:String]], (1...79).contains(items.count),
            items.allSatisfy({ ["user","assistant"].contains($0["role"] ?? "") && $0["text"] != nil })
      else { return replyHandler(nil,"Invalid selection") }
      replyHandler(true,nil)
      close(result)
    case "copy":
      guard let index = body["index"] as? Int, entries.indices.contains(index),
            let id = entries[index].id else { return replyHandler(nil,"Session ID unavailable") }
      let cmd = entries[index].provider == "codex" ? "codex resume " : "claude --resume "
      NSPasteboard.general.clearContents()
      NSPasteboard.general.setString(cmd+id, forType:.string)
      replyHandler(true,nil)
    case "list", "read":
      guard !reading else { return replyHandler(nil,"A session is already loading") }
      let history = history
      if action == "list" {
        reading = true
        DispatchQueue.global(qos:.userInitiated).async {
          let found = history.sessions()
          DispatchQueue.main.async {
            self.reading = false
            self.entries = found
            replyHandler(["local":self.localOnly,"entries":found.map(\.display)] as [String:Any],nil)
          }
        }
      } else {
        guard let index = body["index"] as? Int, entries.indices.contains(index) else {return replyHandler(nil,"Invalid session")}
        let entry = entries[index]
        reading = true
        DispatchQueue.global(qos:.userInitiated).async {
          let raw = history.transcript(entry)
          DispatchQueue.main.async {
            self.reading = false
            if let text = raw { replyHandler(text,nil) }
            else { replyHandler(nil,"Cannot read this session. Check access and the 64 MiB file limit.") }
          }
        }
      }
    default: replyHandler(nil,"Unknown request")
    }
  }
}
