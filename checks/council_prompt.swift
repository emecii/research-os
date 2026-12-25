import Foundation

// Test fixture for the optional read-only Codex smoke test. The answer is
// derived from public Study 03 numbers by the caller, never a local notebook.
@main struct CouncilCheck {
  static func main() throws {
    let answer = String(decoding:FileHandle.standardInput.readDataToEndOfFile(),as:UTF8.self)
    let id = UUID().uuidString
    let job: [String:Any] = ["id":id,"provider":"codex","budget":5,"dependsOn":[String](),
      "title":"Compare two forecasting methods on M4 Weekly",
      "description":"Summarize the reported trade-off on the same 192 series, 26-week horizon. Lower is better on both metrics.",
      "criteria":["Indicate the direction of both errors. Do not claim significance or assume a universal winner."]]
    var grant = try ApprovedPlan(snapshot:["context":"UNRELATED-CONTEXT","tasks":[job]],remaining:[id],minutes:5)
    grant.enableAutopilot(notebook:"test",council:true)
    grant.approve(now:1)
    _ = try grant.start(id:id,now:2)
    try grant.finish(id:id,text:answer)
    var prompts = [String:String]()
    for role in ["method","evidence","challenge"] {
      let (approved,text,seconds) = try grant.expert(id:id,role:role,now:3)
      let prompt = try Council.prompt(job:approved,answer:text,role:role)
      precondition(!prompt.contains("UNRELATED-CONTEXT") && seconds <= 120)
      prompts[role] = prompt
    }
    precondition(Set(prompts.values).count==3)
    FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject:prompts))
  }
}
