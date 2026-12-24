import Foundation

private final class NoRedirect: NSObject, URLSessionTaskDelegate {
  func urlSession(_ session: URLSession, task: URLSessionTask,
    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
    completionHandler: @escaping (URLRequest?) -> Void) { completionHandler(nil) }
}

struct LabMember: Codable, Equatable {
  let member: Int
  let name: String
  let project: String
}

@MainActor
final class StudioSync {
  private let session: URLSession
  private var credential: String?
  private(set) var identity: LabMember?
  var linked: Bool { credential != nil }

  init() {
    let c = URLSessionConfiguration.ephemeral
    c.httpShouldSetCookies = false
    c.httpCookieStorage = nil
    c.urlCredentialStorage = nil
    c.urlCache = nil
    c.timeoutIntervalForRequest = 15
    c.timeoutIntervalForResource = 30
    session = URLSession(configuration:c, delegate:NoRedirect(), delegateQueue:nil)
  }

  func unlink() { credential = nil; identity = nil }

  private func request(_ endpoint: String, _ token: String, _ payload: [String:String]? = nil) async throws -> Data {
    var r = URLRequest(url:URL(string:origin + "/api/publications" + endpoint)!)
    r.setValue("Bearer " + token,forHTTPHeaderField:"Authorization")
    if let payload {
      r.httpMethod = "POST"
      r.setValue("application/json",forHTTPHeaderField:"Content-Type")
      r.httpBody = try JSONEncoder().encode(payload)
    }
    let result: (Data, URLResponse)
    do { result = try await session.data(for:r) }
    catch { throw StudioFailure("Couldn’t reach the dashboard. Reconnect and retry. The request may already have arrived.") }
    switch (result.1 as? HTTPURLResponse)?.statusCode {
    case 200,201: return result.0
    case 401,403: unlink(); throw StudioFailure("Link again with a valid personal lab token for this account.")
    case 409: throw StudioFailure("This publication was removed or conflicts with an existing result. Create a new selection.")
    default: throw StudioFailure("The dashboard could not confirm this request. Retry with the same selection.")
    }
  }

  func link(token:String, expected:LabMember?) async throws -> LabMember {
    guard token.range(of:#"\Aros_[A-Za-z0-9_-]{43}\z"#, options:.regularExpression) != nil
    else { throw StudioFailure("Enter your personal lab token.") }
    let result = try await request("/identity",token)
    let who = try JSONDecoder().decode(LabMember.self,from:result)
    guard expected == nil || (expected?.member == who.member && expected?.project == who.project)
    else { throw StudioFailure("This vault is linked to a different membership. Use the original lab account.") }
    identity = who
    credential = token
    return who
  }

  func send(id:String, title:String?, text:String?) async throws {
    guard let token = credential else { throw StudioFailure("Link your dashboard before syncing.") }
    guard UUID(uuidString:id)?.uuidString.lowercased() == id else { throw StudioFailure("Invalid publication ID.") }
    var payload = ["id":id]
    if let title, let text {
      guard (1...180).contains(title.unicodeScalars.count), (1...64000).contains(text.unicodeScalars.count)
      else { throw StudioFailure("Use a title up to 180 characters and a result up to 64,000 characters.") }
      payload["title"] = title
      payload["text"] = text
    } else if title != nil || text != nil { throw StudioFailure("Incomplete selection.") }
    let data = try await request(title == nil ? "/remove" : "",token,payload)
    guard let ack = try JSONSerialization.jsonObject(with:data) as? [String:Any], ack["id"] as? String == id,
      title == nil ? ack["removed"] as? Bool == true : (ack["title"] as? String == title && ack["text"] as? String == text)
    else { throw StudioFailure("Unconfirmed response. Retry this selection.") }
  }
}

extension StudioSync {
  func tasks(_ op:String,_ id:String?,_ payload:[String:Any]?) async throws -> [String:Any] {
    guard let token = credential else { throw StudioFailure("Link your lab account first.") }
    var path = "/api/delegations"
    if !["list","post"].contains(op) {
      guard let id, UUID(uuidString:id) != nil,
        ["claim","progress","pause","resume","submit","release","changes","accept","cancel","show"].contains(op)
        else { throw StudioFailure("Invalid task action.") }
      path += "/" + id + (op == "show" ? "" : "/" + op)
    }
    var r = URLRequest(url:URL(string:origin + path)!)
    r.setValue("Bearer " + token,forHTTPHeaderField:"Authorization")
    if !["list","show"].contains(op) {
      r.httpMethod = "POST"
      r.setValue("application/json",forHTTPHeaderField:"Content-Type")
      r.httpBody = try JSONSerialization.data(withJSONObject:payload ?? [:])
    }
    let (data, response) = try await session.data(for:r)
    guard let http = response as? HTTPURLResponse, let result = try JSONSerialization.jsonObject(with:data) as? [String:Any]
    else { throw StudioFailure("The task service did not respond.") }
    if http.statusCode == 401 { unlink() }
    guard (200...201).contains(http.statusCode) else {
      throw StudioFailure(result["error"] as? String ?? "Refresh tasks and retry.")
    }
    return result
  }
}
