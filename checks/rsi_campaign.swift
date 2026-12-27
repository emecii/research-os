// Test-only encrypted fixture. No access to the user's Studio vault.
extension Studio {
  @MainActor static func testCampaign() {
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let studio = Studio(fixture:root,openLab:{exit(42)})
    let supervised = CommandLine.arguments.contains("--supervised")
    let boundary = CommandLine.arguments.contains("--simulate-boundary")
    let notebook = UUID().uuidString
    let now = Date().timeIntervalSince1970
    do {
      let data = try Data(contentsOf:Bundle.main.url(forResource:"fixture",withExtension:"json")!)
      let batch = try JSONSerialization.jsonObject(with:data) as! [String:Any]
      let tasks = batch["tasks"] as! [[String:Any]]
      let ids = tasks.map { $0["id"] as! String }
      _ = try studio.load()
      var grant = try ApprovedPlan(snapshot:batch,remaining:ids,minutes:(supervised || boundary) ? 5 : 3)
      grant.enableAutopilot(notebook:notebook,council:false)
      if supervised { try grant.enableSupervisor(snapshot:batch) }
      grant.approve(now:now)
      let session:[String:Any] = ["id":notebook,"title":"RSI fixture","messages":[],"draft":"","updated":"2026-12-26T00:00:00Z","localRuns":[batch]]
      studio.savedGrant = grant
      try studio.write(["version":1,"sessions":[session],"current":notebook,"publications":[]] as [String:Any],1,nil)
      studio.vault = nil
      studio.savedGrant = nil
      studio.state = NSNull()
      studio.revision = -1
    } catch { print(error); exit(43) }
    Task { @MainActor in
      for _ in 0..<390 {
        try? await Task.sleep(for:.milliseconds(500))
        guard let library = studio.state as? [String:Any], let sessions = library["sessions"] as? [[String:Any]],
              let batches = sessions.first?["localRuns"] as? [[String:Any]], let b=batches.first,
              let pilot=b["pilot"] as? [String:Any], let phase=pilot["state"] as? String, phase != "running" else { continue }
        let jobs = b["tasks"] as! [[String:Any]]
        let events = (b["activity"] as? [[String:Any]] ?? []).compactMap{$0["code"] as? String}
        let answers = jobs.compactMap{$0["answer"] as? String}
        print("Phase",phase,"answers",answers.count,"events",events,"grant cleared",studio.savedGrant == nil)
        if phase != "complete" && !boundary { print("Run events",pilot["events"] ?? [], "job state",jobs.map { ($0["dependsOn"] ?? [],$0["interruption"] ?? "",$0["startedAt"] ?? 0) }) }
        for answer in answers { print(answer.prefix(850)) }
        print("Last update", (pilot["events"] as? [[String:Any]])?.last?["message"] as? String ?? "")
        try? FileManager.default.removeItem(at:root)
        if supervised {
          guard phase=="complete",answers.count==3,answers[2].contains("counterexample"),
                events.filter({$0=="supervising"}).count==1, events.contains("supervised"),
                let review=jobs[1]["completion"] as? [String:Any],review["verdict"] as? String=="continue",
                studio.savedGrant==nil else {exit(47)}
          print("Reopened approved campaign, overruled premature completion and delivered supervisor guidance.")
          exit(0)
        }
        if boundary {
          let decisions = pilot["decisions"] as? [[String:Any]] ?? []
          guard phase=="review",jobs.count==3,answers.count==2,jobs[2]["answer"]==nil,
            decisions.compactMap({$0["action"] as? String}) == ["continue","human"],
            events.filter({$0=="started"}).count==2,studio.savedGrant==nil else {exit(46)}
          print("Continued routine work, stopped at new authority, left dependent synthesis untouched.")
          exit(0)
        }
        guard phase=="complete", answers.count==2, events.filter({$0=="started"}).count>=2,
              studio.savedGrant == nil else {exit(44)}
        exit(0)
      }
      print("Timeout");exit(45)
    }
  }
}
