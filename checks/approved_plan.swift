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
    print("Saved answer reuse, ordering, grant expiry, single use and task caps passed.")
  }
}
