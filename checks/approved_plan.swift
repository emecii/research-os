import Foundation

@main struct Check {
  static func reject<T>(_ f: () throws -> T) {
    do { _ = try f(); fatalError("Expected rejection") } catch {}
  }
  static func main() throws {
    let ids = (1...5).map { _ in UUID().uuidString }
    let deps = [[],[],[1],[0,1,2],[3]]
    var jobs = ids.enumerated().map { i,id -> [String:Any] in
      ["id":id,"provider":"codex","title":"Task \(i+1)","description":"Test","budget":5,
       "criteria":["Verify"],"dependsOn":deps[i].map{ids[$0]}]
    }
    jobs[0]["answer"] = "Original answer"
    let pending = Array(ids.dropFirst())
    func grant(_ minutes:Int, _ remaining:[String]) throws -> ApprovedPlan {
      try ApprovedPlan(snapshot:["tasks":jobs,"context":"Shared"],remaining:remaining,minutes:minutes)
    }
    reject { try grant(21,pending) }
    reject { try grant(20,ids) }
    var plan = try grant(20,pending)
    reject { try plan.start(id:ids[1],now:0) }
    plan.approve(now:0)
    reject { try plan.start(id:ids[0],now:1) }
    reject { try plan.start(id:ids[2],now:1) }
    for i in 1...4 {
      let (_,prompt,seconds) = try plan.start(id:ids[i],now:Double(i))
      precondition(seconds==300 && prompt.contains("Original answer")==((i==3)))
      reject { try plan.start(id:ids[i],now:5) }
      try plan.finish(id:ids[i],text:"result \(i)")
    }
    reject { try plan.start(id:ids[4],now:5) }
    var short = try grant(2,pending)
    short.approve(now:10)
    let (_,_,seconds) = try short.start(id:ids[1],now:20)
    precondition(seconds==110)
    try short.finish(id:ids[1],text:"OK")
    short.approve(now:150)
    reject { try short.start(id:ids[2],now:150) }
    let snapshot:[String:Any] = ["tasks":jobs,"context":"Shared"]
    var pilot = try grant(20,pending)
    pilot.enableAutopilot(notebook:"lab",council:true)
    pilot.approve(now:10)
    var siblings = jobs
    siblings[2]["dependsOn"] = [ids[0]]
    let independent:[String:Any] = ["tasks":siblings,"context":"Shared"]
    var branch = try ApprovedPlan(snapshot:independent,remaining:pending,minutes:20)
    branch.enableAutopilot(notebook:"lab",council:false)
    branch.approve(now:10)
    reject { try branch.start(id:ids[3],now:11) }
    _ = try branch.start(id:ids[2],now:12)
    var reopened = try restore(branch)
    try reopened.recover(snapshot:independent,notebook:"lab",remaining:pending,now:13)
    _ = try reopened.start(id:ids[2],now:14)
    try reopened.finish(id:ids[2],text:"Sibling result")
    reject { try reopened.start(id:ids[2],now:15) }
    reject { try reopened.start(id:ids[3],now:16) }
    _ = try reopened.start(id:ids[1],now:17)
    try reopened.finish(id:ids[1],text:"First result")
    let (_,combined,_) = try reopened.start(id:ids[3],now:18)
    precondition(combined.contains("Sibling result") && combined.contains("First result"))
    let originalToken = pilot.token
    _ = try pilot.start(id:ids[1],now:11)
    func restore(_ source:ApprovedPlan) throws -> ApprovedPlan {
      try JSONDecoder().decode(ApprovedPlan.self,from:JSONEncoder().encode(source))
    }
    var resumed = try restore(pilot)
    reject { try resumed.recover(snapshot:snapshot,notebook:"other",remaining:pending,now:12) }
    reject { try resumed.recover(snapshot:snapshot,notebook:"lab",remaining:pending,now:1210) }
    reject { try resumed.recover(snapshot:snapshot,notebook:"lab",remaining:pending,now:9) }
    var altered = jobs
    altered[1]["provider"] = "claude"
    reject { try resumed.recover(snapshot:["tasks":altered,"context":"Shared"],notebook:"lab",remaining:pending,now:20) }
    reject { try resumed.recover(snapshot:["tasks":jobs,"context":"Edited"],notebook:"lab",remaining:pending,now:20) }
    try resumed.recover(snapshot:snapshot,notebook:"lab",remaining:pending,now:20)
    precondition(resumed.token != originalToken && resumed.deadline == 1210)
    _ = try resumed.start(id:ids[1],now:25)
    var twice = try restore(resumed)
    try twice.recover(snapshot:snapshot,notebook:"lab",remaining:pending,now:30)
    reject { try twice.start(id:ids[1],now:31) }
    try resumed.finish(id:ids[1],text:"Recovered answer")
    var afterAnswer = try restore(resumed)
    try afterAnswer.recover(snapshot:snapshot,notebook:"lab",remaining:pending,now:35)
    precondition(afterAnswer.answers[ids[1]] == "Recovered answer")
    reject { try afterAnswer.expert(id:ids[0],role:"method",now:36) }
    reject { try afterAnswer.expert(id:ids[1],role:"unapproved",now:36) }
    _ = try afterAnswer.expert(id:ids[1],role:"method",now:36)
    var afterReview = try restore(afterAnswer)
    reject { try afterReview.expert(id:ids[1],role:"method",now:37) }
    let (_,answer,limit) = try afterReview.expert(id:ids[1],role:"challenge",now:1205)
    precondition(answer == "Recovered answer" && limit == 5)
    let (_,brief,left) = try afterReview.start(id:ids[2],now:1206)
    precondition(brief.contains("Recovered answer") && left == 4)
    var forged = jobs
    forged[1]["answer"] = "Edited answer"
    reject { try resumed.recover(snapshot:["tasks":forged,"context":"Shared"],notebook:"lab",remaining:Array(ids.dropFirst(2)),now:40) }
    reject { try short.recover(snapshot:snapshot,notebook:"lab",remaining:pending,now:20) }
    print("Approval, retry limits, interruption recovery, saved evidence, expiry and council caps passed.")
  }
}
