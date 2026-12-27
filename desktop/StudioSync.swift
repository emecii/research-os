struct ActivationNeeded: Error {}
struct LoginExpired: LocalizedError { var errorDescription: String? { "Your lab login expired. Connect again." } }
import Foundation
import CryptoKit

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
  private(set) var magicLink = false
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
    case 401,403: unlink(); throw LoginExpired()
    case 409: throw StudioFailure("This publication was removed or conflicts with an existing result. Create a new selection.")
    default: throw StudioFailure("The dashboard could not confirm this request. Retry with the same selection.")
    }
  }

  func link(token:String, expected:LabMember?) async throws -> LabMember {
    guard token.range(of:#"\Aros_(?:studio_)?[A-Za-z0-9_-]{43}\z"#, options:.regularExpression) != nil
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

import Security

// Only an expiring, revocable Studio session is saved. Never persist the lab
// access code, email OTP or Supabase refresh token. No keychain read at startup.
struct StudioLogin {
  let account: String
  private var query: [String: Any] {
    [kSecClass as String:kSecClassGenericPassword,
     kSecAttrService as String:"org.research-os.pilot.desktop.session-v1",
     kSecAttrAccount as String:account, kSecAttrSynchronizable as String:false]
  }
  private var flag: String { "rememberLabSession." + account }
  var remembered: Bool { UserDefaults.standard.bool(forKey:flag) }
  func read() throws -> String? {
    guard remembered else { return nil }
    #if LOCAL_SIGNING
    guard account == origin + "/main" else { throw StudioFailure("Invalid login context.") }
    let (result,bytes) = StudioKeychain.perform("readLogin")
    #else
    var q = query
    q[kSecReturnData as String] = true
    q[kSecMatchLimit as String] = kSecMatchLimitOne
    var out: CFTypeRef?
    let result = SecItemCopyMatching(q as CFDictionary,&out)
    let bytes = out as? Data
    #endif
    if result == errSecItemNotFound { UserDefaults.standard.removeObject(forKey:flag); return nil }
    guard result == errSecSuccess, let bytes, let value = String(data:bytes,encoding:.utf8)
    else { throw StudioFailure("Unlock your login Keychain and try again.") }
    return value
  }
  func store(_ token:String) throws {
    guard token.range(of:#"\Aros_studio_[A-Za-z0-9_-]{43}\z"#,options:.regularExpression) != nil
    else { throw StudioFailure("Invalid Studio login.") }
    #if LOCAL_SIGNING
    guard account == origin + "/main" else { throw StudioFailure("Invalid login context.") }
    let result = StudioKeychain.perform("saveLogin",Data(token.utf8)).0
    #else
    let value = [kSecValueData as String:Data(token.utf8)]
    var q = query
    q[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
    q[kSecValueData as String] = Data(token.utf8)
    var result = SecItemAdd(q as CFDictionary,nil)
    if result == errSecDuplicateItem { result = SecItemUpdate(query as CFDictionary,value as CFDictionary) }
    #endif
    guard result == errSecSuccess else { throw StudioFailure("Could not save the login in Keychain.") }
    UserDefaults.standard.set(true,forKey:flag)
  }
  func clear() throws {
    #if LOCAL_SIGNING
    guard account == origin + "/main" else { throw StudioFailure("Invalid login context.") }
    let result = StudioKeychain.perform("clearLogin").0
    #else
    let result = SecItemDelete(query as CFDictionary)
    #endif
    guard result == errSecSuccess || result == errSecItemNotFound else {
      throw StudioFailure("Could not remove the saved login. Unlock Keychain and retry.")
    }
    UserDefaults.standard.removeObject(forKey:flag)
  }
}

extension StudioSync {
  private func json(_ url:String, _ body:[String:Any]? = nil, bearer:String? = nil, key:String? = nil) async throws -> [String:Any] {
    guard let endpoint = URL(string:url) else { throw StudioFailure("Invalid login service.") }
    var r = URLRequest(url:endpoint)
    if let bearer { r.setValue("Bearer " + bearer,forHTTPHeaderField:"Authorization") }
    if let key { r.setValue(key,forHTTPHeaderField:"apikey") }
    if let body {
      r.httpMethod = "POST"
      r.setValue("application/json",forHTTPHeaderField:"Content-Type")
      r.httpBody = try JSONSerialization.data(withJSONObject:body)
    }
    let (data,response) = try await session.data(for:r)
    guard let status = (response as? HTTPURLResponse)?.statusCode else { throw StudioFailure("No login response.") }
    if status == 428 && key == nil { throw ActivationNeeded() }
    if status == 429 { throw StudioFailure("Too many login attempts. Wait a few minutes and retry.") }
    guard (200...204).contains(status) else {
      if key != nil { throw StudioFailure("Check your invitation and use the latest sign-in email.") }
      throw StudioFailure("Sign-in failed. Check your lab membership or use a personal access code.")
    }
    if data.isEmpty { return [:] }
    return try JSONSerialization.jsonObject(with:data) as? [String:Any] ?? [:]
  }
  func service() async throws -> (String,String)? {
    let config = try await json(origin + "/api/managed")
    guard config["enabled"] as? Bool == true, let url = config["url"] as? String,
          url.range(of:#"\Ahttps://[a-z0-9-]+\.supabase\.co\z"#, options:.regularExpression) != nil,
          let key = config["publishableKey"] as? String else { return nil }
    magicLink = config["magicLink"] as? Bool == true
    return (url,key)
  }
  func sendLink(_ service:(String,String),_ email:String) async throws -> String {
    let verifier = UUID().uuidString + UUID().uuidString
    let challenge = Data(SHA256.hash(data:Data(verifier.utf8))).base64EncodedString()
      .replacingOccurrences(of:"+",with:"-").replacingOccurrences(of:"/",with:"_").replacingOccurrences(of:"=",with:"")
    var url = URLComponents(string:service.0 + "/auth/v1/otp")!
    url.queryItems = [URLQueryItem(name:"redirect_to",value:origin + "/studio-login.html")]
    _ = try await json(url.url!.absoluteString,["email":email,"create_user":false,"code_challenge":challenge,
      "code_challenge_method":"s256"],key:service.1)
    return verifier
  }
  func redeem(_ service:(String,String),_ code:String,_ verifier:String) async throws -> String {
    guard UUID(uuidString:code) != nil else { throw StudioFailure("Use the sign-in code from the Research OS page.") }
    let result = try await json(service.0 + "/auth/v1/token?grant_type=pkce",["auth_code":code,
      "code_verifier":verifier],key:service.1)
    guard let access = result["access_token"] as? String else { throw StudioFailure("Invalid sign-in link.") }
    return access
  }
  func sendCode(_ service:(String,String),_ email:String) async throws {
    _ = try await json(service.0 + "/auth/v1/otp",["email":email,"create_user":false],key:service.1)
  }
  func exchange(_ service:(String,String),_ email:String,_ code:String) async throws -> String {
    let result = try await json(service.0 + "/auth/v1/verify",["email":email,"token":code,"type":"email"],key:service.1)
    guard let access = result["access_token"] as? String else { throw StudioFailure("Invalid email code.") }
    return access
  }
  func issue(access:String? = nil, personal:String? = nil) async throws -> String {
    let data = try await json(origin + "/api/managed/" + (access == nil ? "session" : "exchange"),
                              access.map { ["access_token":$0] } ?? [:],bearer:personal)
    guard let token = data["token"] as? String else { throw StudioFailure("No Studio session returned.") }
    return token
  }
  func revoke(_ token:String) async throws {
    _ = try await json(origin + "/api/managed/logout",[:],bearer:token)
  }
  func disconnect(_ login:StudioLogin) async throws {
    let stored = try login.read()
    let token = credential ?? stored
    try login.clear()
    unlink()
    if let token {
      do { try await revoke(token) }
      catch { throw StudioFailure("Signed out on this Mac. Server revocation could not be confirmed.") }
    }
  }
}

extension StudioSync {
  func reviewAccess(_ action:String, id:String?) async throws -> [String:Any] {
    guard let token = credential else { throw LoginExpired() }
    let data:Data
    if action == "reviews" {
      data = try await request("/reviews",token)
    } else {
      guard ["review-create","review-revoke"].contains(action),let id,
            UUID(uuidString:id)?.uuidString.lowercased() == id else { throw StudioFailure("Invalid review request.") }
      data = try await request("/"+action,token,["id":id])
    }
    guard let response = try JSONSerialization.jsonObject(with:data) as? [String:Any]
      else { throw StudioFailure("Refresh review access and try again.") }
    return response
  }
}
