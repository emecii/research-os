
// Compiled only by checks/consent_live.sh alongside the native implementation.
extension Studio {
  @MainActor static func checkChatConsent() async throws {
    let temp = URL(fileURLWithPath:CommandLine.arguments[1],isDirectory:true)
    let fm = FileManager.default
    let notebook = UUID().uuidString.lowercased(), other = UUID().uuidString.lowercased()
    let thread = UUID().uuidString.lowercased(), replacement = UUID().uuidString.lowercased()
    let messages = [
      ["role":"user","text":"Synthetic request"],
      ["role":"assistant","provider":"codex","text":"Synthetic reply"]]
    let row:[String:Any] = ["id":notebook,"provider":"codex","threads":["codex":thread],"messages":messages]
    let second:[String:Any] = ["id":other,"provider":"codex","threads":["codex":thread],"messages":[]]
    let state:[String:Any] = ["version":1,"sessions":[row,second],"current":notebook,"publications":[]]
    func folder(_ root:URL,_ id:String) throws -> URL {
      let dir = root.appendingPathComponent("Workspaces").appendingPathComponent(id)
      try fm.createDirectory(at:dir,withIntermediateDirectories:true)
      return dir
    }
    // Each fresh Studio owns an injected, ephemeral key. Transfer only the
    // authenticated native envelope, never any in-memory permission objects.
    func openFixture(_ root:URL,_ bytes:Data? = nil) throws -> Studio {
      let instance = Studio(fixture:root,openLab:{ exit(42) })
      if let bytes {
        let store = try StudioVault(directory:root,key:instance.fixtureKey!)
        _ = try store.load()
        try store.save(bytes)
      }
      _ = try instance.load()
      return instance
    }
    let root = temp.appendingPathComponent("current")
    let dir = try folder(root,notebook), otherDir = try folder(root,other)
    let studio = try openFixture(root)
    try studio.write(state,1,nil)
    // A WebView-supplied thread, even with a plausible transcript, is not a grant.
    precondition(!studio.permitsChat(notebook,"codex",thread,dir))
    try studio.rememberChat(notebook,"codex",thread,dir)
    precondition(studio.permitsChat(notebook,"codex",thread,dir))
    precondition(!studio.permitsChat(other,"codex",thread,dir))
    precondition(!studio.permitsChat(notebook,"claude",thread,dir))
    precondition(!studio.permitsChat(notebook,"codex",replacement,dir))
    precondition(!studio.permitsChat(notebook,"codex",nil,dir))
    precondition(!studio.permitsChat(notebook,"codex",thread,otherDir))
    precondition(studio.chatStatus(notebook)["providers"] == ["codex"])
    // Exercise the real dispatch path. The test app only bundles an echo
    // adapter. A redundant modal would block here and fail the watchdog.
    for _ in 0..<2 {
      let reply = try await studio.research("native",["notebook":notebook,"provider":"codex",
        "question":"Synthetic follow-up","handoff":false])
      precondition(reply["text"] as? String == "Synthetic answer")
      precondition(reply["sessionId"] as? String == thread)
    }
    let saved = try studio.vault!.load()!
    let sealed = try Data(contentsOf:root.appendingPathComponent("studio.vault"))
    precondition(sealed.range(of:Data(thread.utf8)) == nil)
    let restored = try openFixture(temp.appendingPathComponent("reopened"),saved)
    precondition(restored.permitsChat(notebook,"codex",thread,dir))
    try restored.revokeChat(notebook,"codex")
    precondition(!restored.permitsChat(notebook,"codex",thread,dir))
    precondition(restored.chatStatus(notebook)["blocked"] == ["codex"])
    try restored.write(state,2,nil)
    let revoked = try openFixture(temp.appendingPathComponent("revoked"),restored.vault!.load()!)
    precondition(!revoked.permitsChat(notebook,"codex",thread,dir))
    precondition(revoked.chatStatus(notebook)["blocked"] == ["codex"])
    try revoked.rememberChat(notebook,"codex",thread,dir)
    precondition(revoked.permitsChat(notebook,"codex",thread,dir))
    precondition(revoked.chatStatus(notebook)["blocked"]?.isEmpty == true)
    // Replacing a directory underneath the same path changes what the
    // provider would see, so matching the string alone is insufficient.
    try fm.moveItem(at:dir,to:temp.appendingPathComponent("previous-folder"))
    precondition(!revoked.permitsChat(notebook,"codex",thread,dir))
    try fm.createDirectory(at:dir,withIntermediateDirectories:true)
    precondition(!revoked.permitsChat(notebook,"codex",thread,dir))
    // Migrating a pre-permission vault recognizes an actual conversation but
    // cannot infer approval from a thread ID alone, even one shared by two rows.
    let old = temp.appendingPathComponent("legacy")
    let oldDir = try folder(old,notebook), emptyDir = try folder(old,other)
    let legacy = try openFixture(old,JSONSerialization.data(withJSONObject:["state":state,"revision":1]))
    precondition(legacy.permitsChat(notebook,"codex",thread,oldDir))
    precondition(!legacy.permitsChat(other,"codex",thread,emptyDir))
    precondition(!legacy.permitsChat(notebook,"codex",thread,otherDir))
    // Imported history still requires native resolution of its original
    // folder. No fixture is permitted to search the user's CLI history.
    var importedRow = row
    importedRow["continuation"] = ["source":"codex:" + thread]
    var importedState = state
    importedState["sessions"] = [importedRow]
    let imported = try openFixture(temp.appendingPathComponent("imported"),
      JSONSerialization.data(withJSONObject:["state":importedState,"revision":1]))
    precondition(imported.chatStatus(notebook)["providers"] == ["codex"])
    precondition(!imported.permitsChat(notebook,"codex",thread,dir))
    try imported.revokeChat(notebook,"codex")
    precondition(imported.chatStatus(notebook)["blocked"] == ["codex"])
    print("Chat consent passed: encrypted reopen, revocation, migration and notebook/provider/thread/folder boundaries.")
  }
}
