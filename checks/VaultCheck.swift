// Compile with -DVAULT_TEST and desktop/Vault.swift. All fixtures are isolated.
import Foundation
import CryptoKit
import Security

@main
struct VaultCheck {
  static func rejected(_ attempt: () throws -> Void) {
    do { try attempt(); fatalError("Expected a vault failure") } catch {}
  }

  static func main() throws {
    let base = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    defer { try? FileManager.default.removeItem(at: base) }
    let path = base.appendingPathComponent("test")
    let file = path.appendingPathComponent("studio.vault")
    let secret = Data("A private study title and notes".utf8)
    let key = SymmetricKey(size: .bits256)
    do {
      let vault = try StudioVault(directory: path, key: key)
      let fresh = try vault.load()
      precondition(fresh == nil)
      try vault.save(secret)
      let bytes = try Data(contentsOf: file)
      precondition(bytes.range(of: secret) == nil)
      try vault.save(secret)
      let next = try Data(contentsOf: file)
      precondition(next != bytes)
      let mode = try FileManager.default.attributesOfItem(atPath: file.path)[.posixPermissions] as? Int
      precondition(mode == 0o600)
      rejected { _ = try StudioVault(directory: path, key: key) }
      let roundtrip = try vault.load()
      precondition(roundtrip == secret)
    }
    do {
      let wrong = try StudioVault(directory: path, key: SymmetricKey(size: .bits256))
      rejected { _ = try wrong.load() }
      rejected { try wrong.save(Data()) }
    }
    do {
      let vault = try StudioVault(directory: path, key: key)
      let reopened = try vault.load()
      precondition(reopened == secret)
      var damaged = try Data(contentsOf: file)
      damaged[damaged.endIndex-1] ^= 1
      try damaged.write(to: file)
      rejected { try vault.save(Data()) }
      rejected { _ = try vault.load() }
      rejected { try vault.save(Data()) }
      let preserved = try Data(contentsOf: file)
      precondition(preserved == damaged)
      try FileManager.default.removeItem(at: file)
      try FileManager.default.createSymbolicLink(at: file, withDestinationURL: base)
      rejected { _ = try vault.load() }
    }
    print("Vault encryption, private permissions, fresh nonce, lock, tamper protection and reopen passed.")
    if CommandLine.arguments.contains("--keychain") {
      let account = UUID()
      let dir = base.appendingPathComponent("login")
      let vaultFile = dir.appendingPathComponent("studio.vault")
      defer { _ = StudioVault.removeTestKey(account) }
      do {
        let vault = try StudioVault(directory: dir, testAccount: account)
        try vault.save(secret)
      }
      do {
        let vault = try StudioVault(directory: dir, testAccount: account)
        let value = try vault.load()
        precondition(value == secret)
      }
      let held = base.appendingPathComponent("held")
      try FileManager.default.moveItem(at: vaultFile, to: held)
      rejected { _ = try StudioVault(directory: dir, testAccount: account) }
      try FileManager.default.moveItem(at: held, to: vaultFile)
      precondition(StudioVault.removeTestKey(account) == errSecSuccess)
      rejected { _ = try StudioVault(directory: dir, testAccount: account) }
      precondition(StudioVault.removeTestKey(account) == errSecItemNotFound)
      print("Temporary login Keychain create, reopen, missing vault, missing key, and cleanup passed.")
    }
  }
}
