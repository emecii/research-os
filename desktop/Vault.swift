// The Mac app uses the user's login Keychain. No key material,
// titles, or plaintext workspaces are written to the vault directory.
import CryptoKit
import Darwin
import Foundation
import Security

final class StudioVault {
  enum Failure: LocalizedError {
    case locked, unsafeLocation, unavailable, missingKey, integrity, tooLarge
    var errorDescription: String? {
      switch self {
      case .locked: return "This workspace is open in another copy of Research OS. Close it and retry."
      case .unsafeLocation: return "Studio needs a private, writable local folder."
      case .unavailable: return "Unlock your login Keychain and allow Research OS to use the Studio key."
      case .missingKey: return "The original Studio key is missing. Restore the login Keychain before opening this workspace."
      case .integrity: return "The workspace changed, is missing or could not be authenticated. No data was replaced."
      case .tooLarge: return "This workspace exceeds the 64 MiB local storage limit."
      }
    }
  }

  private static let service = "org.research-os.pilot.desktop.studio-v1"
  private static let maxBytes = 64 * 1024 * 1024
  private static let header = Data("Research OS Studio v1\n".utf8)
  private let directoryFD: Int32
  private let key: SymmetricKey
  private let guardLock = NSLock()
  private var authenticated: SHA256.Digest?
  private let filename = "studio.vault"

  convenience init() throws {
    let base = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                           appropriateFor: nil, create: true)
    try self.init(directory: base.appendingPathComponent("Research OS/Studio", isDirectory: true),
                  account: "workspace", injected: nil)
  }

  convenience init(directory: URL, key: SymmetricKey) throws {
    try self.init(directory: directory, account: "", injected: key)
  }

  private init(directory: URL, account: String, injected: SymmetricKey?) throws {
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true,
                                            attributes: [.posixPermissions: 0o700])
    let fd = open(directory.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
    guard fd >= 0 else { throw Failure.unsafeLocation }
    var ready = false
    defer { if !ready { close(fd) } }
    var info = stat()
    guard fstat(fd, &info) == 0, info.st_uid == geteuid(), fchmod(fd, 0o700) == 0 else {
      throw Failure.unsafeLocation
    }
    guard flock(fd, LOCK_EX | LOCK_NB) == 0 else { throw Failure.locked }
    let exists = fstatat(fd, filename, &info, AT_SYMLINK_NOFOLLOW) == 0
    guard exists || errno == ENOENT else { throw Failure.unsafeLocation }
    directoryFD = fd
    if let injected {
      guard injected.bitCount == 256 else { throw Failure.integrity }
      key = injected
    } else {
      key = try Self.keychain(account, existing: exists)
    }
    ready = true
    if !exists {
      // An authenticated empty marker distinguishes a new workspace from
      // accidental deletion. A missing vault with a preexisting key fails closed.
      try writeEncrypted(Data([0]))
    }
  }

  deinit { close(directoryFD) }

  private static func query(_ account: String) -> [String: Any] {
    [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service,
     kSecAttrAccount as String: account, kSecAttrSynchronizable as String: false]
  }

  private static func keychain(_ account: String, existing: Bool) throws -> SymmetricKey {
    #if LOCAL_SIGNING
    guard account == "workspace" else { throw Failure.unavailable }
    let (status,raw) = StudioKeychain.perform("readVault")
    #else
    var request = query(account)
    request[kSecReturnData as String] = true
    request[kSecMatchLimit as String] = kSecMatchLimitOne
    var result: CFTypeRef?
    let status = SecItemCopyMatching(request as CFDictionary, &result)
    let raw = result as? Data
    #endif
    switch status {
    case errSecSuccess:
      guard existing, let raw, raw.count == 32 else { throw Failure.integrity }
      return SymmetricKey(data: raw)
    case errSecItemNotFound:
      guard !existing else { throw Failure.missingKey }
      let fresh = SymmetricKey(size: .bits256)
      #if LOCAL_SIGNING
      let data = fresh.withUnsafeBytes { Data($0) }
      guard StudioKeychain.perform("createVault",data).0 == errSecSuccess else { throw Failure.unavailable }
      #else
      var item = query(account)
      item[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
      item[kSecValueData as String] = fresh.withUnsafeBytes { Data($0) }
      guard SecItemAdd(item as CFDictionary, nil) == errSecSuccess else { throw Failure.unavailable }
      #endif
      return fresh
    default: throw Failure.unavailable
    }
  }

  private func ciphertext() throws -> Data {
    let fd = openat(directoryFD, filename, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK)
    guard fd >= 0 else { throw Failure.integrity }
    let file = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
    defer { try? file.close() }
    var info = stat()
    guard fstat(fd, &info) == 0, info.st_mode & S_IFMT == S_IFREG,
          info.st_nlink == 1, info.st_uid == geteuid(), info.st_mode & 0o077 == 0,
          info.st_size <= Self.maxBytes + 128,
          let bytes = try file.read(upToCount: Int(info.st_size)), bytes.count == info.st_size,
          bytes.starts(with: Self.header) else { throw Failure.integrity }
    return bytes
  }

  func load() throws -> Data? {
    guardLock.lock()
    defer { guardLock.unlock() }
    authenticated = nil
    let bytes = try ciphertext()
    do {
      let box = try AES.GCM.SealedBox(combined: bytes.dropFirst(Self.header.count))
      let payload = try AES.GCM.open(box, using: key, authenticating: Self.header)
      guard payload.first == 1 || payload == Data([0]) else { throw Failure.integrity }
      authenticated = SHA256.hash(data: bytes)
      return payload.first == 0 ? nil : Data(payload.dropFirst())
    } catch { throw Failure.integrity }
  }

  func save(_ data: Data) throws {
    guardLock.lock()
    defer { guardLock.unlock() }
    guard data.count <= Self.maxBytes else { throw Failure.tooLarge }
    guard let previous = authenticated, try SHA256.hash(data: ciphertext()) == previous else {
      throw Failure.integrity
    }
    try writeEncrypted(Data([1]) + data)
  }

  private func writeEncrypted(_ payload: Data) throws {
    let box = try AES.GCM.seal(payload, using: key, authenticating: Self.header)
    guard let combined = box.combined else { throw Failure.integrity }
    let bytes = Self.header + combined
    let tmp = ".studio-" + UUID().uuidString
    let fd = openat(directoryFD, tmp, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0o600)
    guard fd >= 0 else { throw Failure.unsafeLocation }
    let handle = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
    defer {
      try? handle.close()
      unlinkat(directoryFD, tmp, 0)
    }
    try handle.write(contentsOf: bytes)
    try handle.synchronize()
    guard renameat(directoryFD, tmp, directoryFD, filename) == 0 else { throw Failure.unsafeLocation }
    authenticated = SHA256.hash(data: bytes)
  }

  #if VAULT_TEST
  convenience init(directory: URL, testAccount: UUID) throws {
    try self.init(directory: directory, account: "test-" + testAccount.uuidString, injected: nil)
  }
  static func removeTestKey(_ id: UUID) -> OSStatus {
    SecItemDelete(query("test-" + id.uuidString) as CFDictionary)
  }
  #endif
}
