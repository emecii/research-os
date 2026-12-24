import Foundation
import Security

@main struct StudioKeychainService {
  static func main() throws {
    let caller = getppid()
    guard StudioKeychain.matches(caller,StudioKeychain.app) else { exit(1) }
    let message = FileHandle.standardInput.readDataToEndOfFile()
    guard message.count < 512,
          let request = try? JSONDecoder().decode([String:Data].self,from:message),
          request.count == 1, let (op,bytes) = request.first,
          caller == getppid(), StudioKeychain.matches(caller,StudioKeychain.app) else { exit(1) }
    perform(op,bytes) { status,data in
      guard caller == getppid(), StudioKeychain.matches(caller,StudioKeychain.app),
        let reply = try? JSONEncoder().encode(StudioKeychain.Response(status:status,data:data)) else { exit(1) }
      FileHandle.standardOutput.write(reply)
    }
  }

  static func perform(_ op:String,_ input:Data?,reply:@escaping (Int32,Data?) -> Void) {
    let vault = op == "readVault" || op == "createVault"
    let query:[String:Any] = [
      kSecClass as String:kSecClassGenericPassword,
      kSecAttrService as String:StudioKeychain.app + (vault ? ".studio-v1" : ".session-v1"),
      kSecAttrAccount as String:vault ? "workspace" : "https://107.170.16.15/main",
      kSecAttrSynchronizable as String:false]
    var q = query
    switch op {
    case "readVault","readLogin":
      q[kSecReturnData as String] = true
      q[kSecMatchLimit as String] = kSecMatchLimitOne
      var result:CFTypeRef?
      let status = SecItemCopyMatching(q as CFDictionary,&result)
      reply(status,result as? Data)
    case "createVault","saveLogin":
      guard let bytes = input, vault ? bytes.count == 32 :
        (bytes.count == 54 && bytes.starts(with:Data("ros_studio_".utf8))) else {
          reply(errSecParam,nil); return
      }
      q[kSecValueData as String] = bytes
      q[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
      var status = SecItemAdd(q as CFDictionary,nil)
      if !vault && status == errSecDuplicateItem {
        status = SecItemUpdate(query as CFDictionary,[kSecValueData as String:bytes] as CFDictionary)
      }
      reply(status,nil)
    case "clearLogin":
      reply(SecItemDelete(query as CFDictionary),nil)
    default: reply(errSecParam,nil)
    }
  }
}
