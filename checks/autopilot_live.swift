
// Compiled only into the disposable test bundle by autopilot_live.sh.
extension Studio {
  @MainActor static func liveCheck() {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let studio = Studio(fixture:root,openLab:{exit(42)})
    let wake = CommandLine.arguments.contains("--simulate-wake")
    let notebook = UUID().uuidString, a = UUID().uuidString, b = UUID().uuidString
    let now = Date().timeIntervalSince1970
    let answer = "Seasonal sMAPE was 10.0 percent. Candidate sMAPE was 9.0 percent."
    let jobs:[[String:Any]] = [
      ["id":a,"title":"Record development errors","description":"Record summary","provider":"codex","criteria":["Use supplied data"],"budget":2,"dependsOn":[String]()],
      ["id":b,"title":"Compare errors","description":"Report the relative reduction from the prerequisite in one sentence using percent notation. No other data needed.","provider":"claude","criteria":["Use supplied development errors only"],"budget":2,"dependsOn":[a]]]
    let original:[String:Any] = ["context":"Illustrative forecasting example","tasks":jobs]
    do {
      _ = try studio.load()
      var grant = try ApprovedPlan(snapshot:original,remaining:[a,b],minutes:4)
      grant.enableAutopilot(notebook:notebook,council:false)
      grant.approve(now:now)
      _ = try grant.start(id:a,now:now)
      try grant.finish(id:a,text:answer)
      // The live test resumes an interrupted dispatch. The offline test
      // interrupts the first dispatch after vault recovery instead.
      if !wake { _ = try grant.start(id:b,now:now) }
      var snapshot = jobs
      snapshot[0]["answer"] = answer
      let batch:[String:Any] = ["context":original["context"]!,"tasks":snapshot,
        "pilot":["state":"running","minutes":4,"council":false,"deadline":Int((now+240)*1000)] as [String:Any]]
      let session:[String:Any] = ["id":notebook,"title":"Recovery fixture","messages":[],"draft":"","updated":"2026-12-25T00:00:00Z","localRuns":[batch]]
      studio.savedGrant = grant
      try studio.write(["version":1,"sessions":[session],"current":notebook,"publications":[]] as [String:Any],1,nil)
      studio.vault = nil
      studio.savedGrant = nil
      studio.state = NSNull()
      studio.revision = -1
    } catch { print(error); exit(43) }
    studio.window.orderBack(nil)
    Task { @MainActor in
      defer { try? FileManager.default.removeItem(at:root) }
      var hidden = false
      for step in 0..<270 {
        if step % 10 == 0 {
          let status = "Step \(step) • visible \(studio.window.isVisible), running \(studio.turn.running), native answers \(studio.savedGrant?.answers.count ?? -1), revision \(studio.revision)\n"
          FileHandle.standardError.write(Data(status.utf8))
        }
        try? await Task.sleep(for:.milliseconds(500))
        if studio.turn.running && !hidden {
          studio.window.performClose(nil)
          if wake {
            let center = NSWorkspace.shared.notificationCenter
            center.post(name:NSWorkspace.willSleepNotification,object:nil)
            try? await Task.sleep(for:.milliseconds(800))
            guard studio.sleeping, !studio.turn.running else { print("Sleep interruption failed"); exit(47) }
            center.post(name:NSWorkspace.didWakeNotification,object:nil)
          }
          hidden = true
        }
        guard let library = studio.state as? [String:Any], let sessions = library["sessions"] as? [[String:Any]],
              let batches = sessions.first?["localRuns"] as? [[String:Any]], let pilot = batches.first?["pilot"] as? [String:Any],
              let phase = pilot["state"] as? String, phase != "running" else { continue }
        guard phase == "complete", let tasks = batches.first?["tasks"] as? [[String:Any]],
              tasks[0]["answer"] as? String == answer, let result = tasks[1]["answer"] as? String,
              result.contains("10%") || result.contains("10.0%"), studio.savedGrant == nil,
              hidden, !studio.window.isVisible else { print("Recovery failure",phase,pilot); exit(44) }
        if wake {
          let events = pilot["events"] as? [[String:Any]] ?? []
          guard events.filter({ ($0["message"] as? String)?.contains("Retrying once") == true }).count == 1
          else { print("Expected one retry after simulated wake"); exit(48) }
          print("Simulated sleep interrupted the fixture process. One retry completed after wake with the window closed, grant cleared.")
        } else {
          print("Encrypted checkpoint restored, original answer kept, Claude finished task two with the window closed, grant cleared.")
        }
        try? FileManager.default.removeItem(at:root)
        exit(0)
      }
      print("Recovery timeout")
      exit(45)
    }
  }
}
