import Foundation
import Security

// A short-lived, signed child. Verify both live processes before exchanging
// anything through their private pipes. No network listener or shared files.
enum StudioKeychain {
  static let app = "org.research-os.pilot.desktop"
  static let service = app + ".Keychain"
  struct Response: Codable {
    let status:Int32
    let data:Data?
  }
  static func matches(_ pid:pid_t, _ identifier:String) -> Bool {
    let rule = "identifier \"\(identifier)\" and certificate leaf = H\"\(localSigningCertificate)\""
    var code:SecCode?, requirement:SecRequirement?
    let attributes = [kSecGuestAttributePid as String:pid] as CFDictionary
    return pid > 1 &&
      SecRequirementCreateWithString(rule as CFString,[],&requirement) == errSecSuccess &&
      SecCodeCopyGuestWithAttributes(nil,attributes,[],&code) == errSecSuccess &&
      SecCodeCheckValidity(code!,[],requirement) == errSecSuccess
  }

  #if !KEYCHAIN_SERVICE
  static func perform(_ op:String, _ input:Data? = nil) -> (OSStatus,Data?) {
    let task = Process(), send = Pipe(), receive = Pipe()
    let failure:(OSStatus,Data?) = (errSecNotAvailable,nil)
    task.executableURL = Bundle.main.bundleURL.appendingPathComponent("Contents/Helpers/ResearchOSKeychain")
    task.environment = ["HOME":NSHomeDirectory(),"PATH":"/usr/bin:/bin"]
    task.standardInput = send
    task.standardOutput = receive
    task.standardError = FileHandle.nullDevice
    do {
      try task.run()
      defer {
        try? send.fileHandleForWriting.close()
        if task.isRunning { task.terminate() }
      }
      guard matches(task.processIdentifier,service), task.isRunning else { return failure }
      let message = try JSONEncoder().encode([op:input ?? Data()])
      try send.fileHandleForWriting.write(contentsOf:message)
      try send.fileHandleForWriting.close()
      let result = receive.fileHandleForReading.readDataToEndOfFile()
      task.waitUntilExit()
      guard task.terminationStatus == 0 else { return failure }
      let reply = try JSONDecoder().decode(Response.self,from:result)
      return (reply.status,reply.data)
    } catch { return failure }
  }
  #endif
}
