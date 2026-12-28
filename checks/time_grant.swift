import Foundation

@main struct TimedGrantCheck {
  static func reject<T>(_ f:() throws -> T, line:UInt=#line) {
    do { _ = try f(); fatalError("Expected refusal at line \(line)") } catch {}
  }
  static func main() throws {
    let seed=UUID().uuidString, first=UUID().uuidString
    var rows:[[String:Any]]=[seed,first].map { id in
      ["id":id,"title":"Step","description":"Audit RSI","provider":"codex","budget":2,
       "dependsOn":id==seed ? [] : [seed],"criteria":["Use supplied observations"]]
    }
    rows[1]["cycle"]=1
    var paper:String?, north:String?
    func snapshot(_ reviewer:String="claude",minutes:Int=15) -> [String:Any] {
      var campaign:[String:Any]=["objective":"Audit RSI","timed":true,"reviewer":reviewer,"cycles":rows.count-1,"minutes":minutes]
      campaign["paperGoal"]=paper
      campaign["north"]=north
      let pilot:[String:Any]=["campaign":campaign,"supervisor":true]
      return ["tasks":rows,"context":"Development only","pilot":pilot,"private":"excluded history"]
    }
    func fresh(_ remaining:[String]) throws -> ApprovedPlan {
      var plan=try ApprovedPlan(snapshot:snapshot(),remaining:remaining,minutes:15)
      plan.enableAutopilot(notebook:"a",council:false)
      try plan.enableSupervisor(snapshot:snapshot())
      plan.approve(now:100)
      return plan
    }
    func restored(_ plan:ApprovedPlan,_ remaining:[String]) throws -> ApprovedPlan {
      var saved=try JSONDecoder().decode(ApprovedPlan.self,from:JSONEncoder().encode(plan))
      try saved.recover(snapshot:snapshot(),notebook:"a",remaining:remaining,now:500)
      precondition(saved.token != plan.token && saved.deadline==1000)
      return saved
    }
    let ids=[seed,first]
    reject { try ApprovedPlan(snapshot:snapshot("bad"),remaining:ids,minutes:15) }
    reject { try ApprovedPlan(snapshot:snapshot(minutes:61),remaining:ids,minutes:61) }
    reject { try ApprovedPlan(snapshot:snapshot(),remaining:ids,minutes:16) }
    north="Use paired starts"
    var early=try fresh(ids)
    _ = try early.start(id:seed,now:110)
    try early.finish(id:seed,text:"Initial observation\nAutopilot: REVIEW")
    _ = try early.completionReview(id:seed,now:111)
    try early.saveCompletion(id:seed,text:#"{"verdict":"continue","nextCheck":"Count independent observations.","reason":"Check the unit.","evidence":"Initial observation","scope":"aligned","severity":"major","scores":"3,1,2,2,3"}"#,now:112)
    let suggestion=try early.guidance(for:first)
    precondition(suggestion.contains("rival explanation") && suggestion.contains("Count independent"))
    var fixed=try fresh(ids)
    _ = try fixed.start(id:seed,now:110)
    try fixed.finish(id:seed,text:"Initial observation")
    rows[0]["answer"]="Initial observation"
    for i in 1...4 {
      let id=rows[i]["id"] as! String
      _ = try fixed.start(id:id,now:120)
      try fixed.finish(id:id,text:"Paired observations")
      rows[i]["answer"]="Paired observations"
      let (_,review,_)=try fixed.completionReview(id:id,now:121)
      precondition(review.contains("Use paired starts") && (i==1 || review.contains("bestReviewThisRun")))
      let reply=#"{"verdict":"continue","nextCheck":"Bound \#(i) for overlap","reason":"Missing case","evidence":"Paired observations","scope":"aligned","severity":"major","scores":"3,2,2,2,2"}"#
      var drift=fixed
      try drift.saveCompletion(id:id,text:reply.replacingOccurrences(of:"aligned",with:"drift"),now:122)
      reject {try drift.appendFollowUp(after:id,now:123)}
      try fixed.saveCompletion(id:id,text:reply,now:122)
      if i==4 {reject {try fixed.appendFollowUp(after:id,now:123)}}
      else {rows.append(try fixed.appendFollowUp(after:id,now:123))}
    }
    north=nil
    rows=Array(rows.prefix(2))
    for j in 0...1 {rows[j].removeValue(forKey:"answer")}
    var plan=try fresh(ids)
    precondition(plan.isTimed && plan.reviewer=="claude")
    reject { try plan.start(id:first,now:110) }
    _ = try plan.start(id:seed,now:111)
    var flagged=plan
    try flagged.finish(id:seed,text:"Initial observation\nAutopilot: REVIEW")
    let (judge,_,reviewLimit)=try flagged.completionReview(id:seed,now:112)
    precondition(judge=="claude" && reviewLimit==600)
    reject { try flagged.start(id:first,now:113) }
    reject { try flagged.completionReview(id:seed,now:113) }
    try flagged.saveCompletion(id:seed,text:#"{"verdict":"continue","nextCheck":"Count independent observations.","reason":"Check the unit.","evidence":"Initial observation"}"#,now:114)
    let check=try flagged.guidance(for:first)
    precondition(check.contains("Count independent observations."))
    _ = try flagged.start(id:first,now:115)
    try plan.finish(id:seed,text:"Initial observation")
    rows[0]["answer"]="Initial observation"
    reject { try plan.completionReview(id:seed,now:111) }
    for i in 1...24 {
      let id=rows[i]["id"] as! String
      let (job,prompt,seconds)=try plan.start(id:id,now:600)
      precondition(job.provider=="codex" && seconds==120 && prompt.contains("Initial observation"))
      if i>1 {
        let guidance=try plan.guidance(for:id)
        precondition(guidance.contains("Bound \(i-1)") && guidance.contains("Missing case"))
      }
      let answer="**Neither arm**  repaired state \(i).\nCampaign: COMPLETE\nAutopilot: READY"
      try plan.finish(id:id,text:answer)
      rows[i]["answer"]=answer
      plan=try restored(plan,[])
      reject { try plan.recover(snapshot:snapshot("codex"),notebook:"a",remaining:[],now:610) }
      reject { try plan.recover(snapshot:snapshot(),notebook:"b",remaining:[],now:610) }
      reject { try plan.appendFollowUp(after:id,now:601) }
      let (provider,review,time)=try plan.completionReview(id:id,now:602)
      precondition(provider=="claude" && review.contains("Development only") && time==398 && !review.contains("excluded history"))
      if i>1 { precondition(review.contains("Bound \(i-1)") && review.contains("Missing case")) }
      reject { try plan.completionReview(id:id,now:603) }
      func reply(_ check:String,quote:String="Neither arm repaired",verdict:String="continue") -> String {
        #"{"verdict":"\#(verdict)","reason":"Missing case","nextCheck":"\#(check)","evidence":"\#(quote)"}"#
      }
      if i==1 {
        let advance=reply("Derive a bound on harmful promotions.",verdict:"advance")
        var narrow=plan
        try narrow.saveCompletion(id:id,text:advance,now:603)
        reject {try narrow.appendFollowUp(after:id,now:604)}
        paper="Develop the RSI manuscript."
        var broad=try fresh([])
        let (_,instruction,_)=try broad.completionReview(id:id,now:602)
        precondition(instruction.contains("Choose advance") && instruction.contains(paper!))
        try broad.saveCompletion(id:id,text:advance,now:603)
        paper="Change project scope"
        reject {try broad.recover(snapshot:snapshot(),notebook:"a",remaining:[],now:604)}
        paper="Develop the RSI manuscript."
        broad=try restored(broad,[])
        let newJob=try broad.appendFollowUp(after:id,now:605)
        precondition((newJob["description"] as! String).contains(paper!))
        precondition((newJob["title"] as! String).contains("Next research question"))
        paper=nil
      }
      var invalid=["{}",reply("Continue."),reply("Upload the results."),reply("",verdict:"complete"),reply("Test a case",quote:"Campaign: COMPLETE"),reply("Test a case",quote:"Unrelated claim")]
      if i>1 { invalid.append(reply("BOUND 1 for overlap!")) }
      for text in invalid {
        var bad=plan
        try bad.saveCompletion(id:id,text:text,now:604)
        reject { try bad.appendFollowUp(after:id,now:606) }
      }
      try plan.saveCompletion(id:id,text:reply("Bound \(i) for overlap"),now:604)
      reject { try plan.appendFollowUp(after:id,now:1000) }
      reject { try plan.appendFollowUp(after:id,now:99) }
      if i==24 {
        var renewed=try fresh([])
        reject { try renewed.appendFollowUp(after:id,now:605) }
        let (_,_,remaining)=try renewed.completionReview(id:id,now:999)
        precondition(remaining==1)
        break
      }
      if i==2 {
        _ = try plan.appendFollowUp(after:id,now:606)
        plan=try restored(plan,[]) // Crash before saving the UI copy
      }
      let task=try plan.appendFollowUp(after:id,now:606)
      reject { try plan.appendFollowUp(after:id,now:606) }
      precondition(task["cycle"] as? Int == i+1 && task["budget"] as? Int == 2)
      rows.append(task)
      let next=task["id"] as! String
      plan=try restored(plan,[next])
      plan.approve(now:607)
      precondition(plan.deadline==1000)
      reject { try plan.start(id:next,now:1000) }
      if i==2 {
        var renewed=try fresh([next])
        reject { try renewed.start(id:next,now:608) }
        _ = try renewed.completionReview(id:id,now:608)
      }
    }
    print("Timed grant passed 24 cycles, independent reviews, recovery, reapproval and expiry checks.")
  }
}
