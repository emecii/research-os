import Foundation

@main struct SupervisorGrantCheck {
  static func reject<T>(_ f:() throws -> T) {
    do { _ = try f(); fatalError("Expected refusal") } catch {}
  }
  static func main() throws {
    let ids=(1...3).map{_ in UUID().uuidString}
    var rows=ids.enumerated().map { i,id -> [String:Any] in
      ["id":id,"title":"Step","description":"Audit RSI","provider":"codex","budget":2,
       "dependsOn":Array(ids.prefix(i)),"criteria":["Use supplied observations"]]
    }
    rows[1]["cycle"]=1;rows[2]["cycle"]=2
    let pilot:[String:Any]=["supervisor":true,"campaign":["objective":"Audit RSI","cycles":2] as [String:Any]]
    var snapshot:[String:Any]=["pilot":pilot,"context":"Development only","tasks":rows]
    var plan=try ApprovedPlan(snapshot:snapshot,remaining:ids,minutes:6)
    plan.enableAutopilot(notebook:"a",council:false)
    try plan.enableSupervisor(snapshot:snapshot)
    plan.approve(now:100)
    reject { try plan.completionReview(id:ids[1],now:101) }
    for i in 0...1 {
      _ = try plan.start(id:ids[i],now:102)
      try plan.finish(id:ids[i],text:"Neither arm repaired a state.")
      rows[i]["answer"]="Neither arm repaired a state."
    }
    snapshot["tasks"]=rows
    reject { try plan.start(id:ids[2],now:103) }
    reject { try plan.completionReview(id:ids[0],now:103) }
    reject { try plan.completionReview(id:ids[1],now:460) }
    let (_,prompt,seconds)=try plan.completionReview(id:ids[1],now:455)
    precondition(seconds==5 && prompt.contains("Development only"))
    plan=try JSONDecoder().decode(ApprovedPlan.self,from:JSONEncoder().encode(plan))
    try plan.recover(snapshot:snapshot,notebook:"a",remaining:[ids[2]],now:456)
    reject { try plan.completionReview(id:ids[1],now:456) }
    reject { try plan.start(id:ids[2],now:456) }
    for bad in ["{}","{\"verdict\":\"complete\"}","{\"verdict\":\"continue\",\"evidence\":\"Invented evidence\",\"nextCheck\":\"New test\",\"reason\":\"test\"}"] {
      var test=plan
      try test.saveCompletion(id:ids[1],text:bad,now:457)
      reject { try test.start(id:ids[2],now:458) }
    }
    let good="{\"verdict\":\"continue\",\"evidence\":\"Neither arm repaired\",\"nextCheck\":\"Check incident overlap.\",\"reason\":\"Missing units.\"}"
    try plan.saveCompletion(id:ids[1],text:good,now:457)
    reject { try plan.saveCompletion(id:ids[1],text:good,now:458) }
    let guidance=try plan.guidance(for:ids[2])
    precondition(guidance.contains("Check incident overlap."))
    _ = try plan.start(id:ids[2],now:458)
    print("Supervisor grant, isolation, recovery, evidence, deadline and single-use checks passed.")
  }
}
